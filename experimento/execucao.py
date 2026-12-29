"""Executa um teste, do comeco ao fim (SPEC 8.2). Nao decide o que rodar nem o que fazer com um teste invalido."""

import contextlib
import csv
import gzip
import io
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from analise import metricas, reconciliacao
from experimento import chegadas, configuracao, criterios, validade
from experimento.coletor import COLUNAS as COLUNAS_RECURSOS
from experimento.coletor import GERADOR, SEMPRE_NO_AR, Coletor, cpus, deslocamento_ns, ids_dos_conteineres

PROJETO = "experimento"
ARQUIVO_CHEGADAS = "chegadas.json"
ARQUIVO_K6 = "k6.csv"  # o mesmo nome esta no comando do gerador, no compose.yml

URL_PAGAMENTO = "http://127.0.0.1:18080/pagamentos"  # portas de REQ-I02
URL_CONSULTA = f"{URL_PAGAMENTO}/consulta-fixa"
ADMIN_B, ADMIN_C = 18082, 18083
EM_ANDAMENTO_EM_B = ("emAndamento", "threadsOcupadas", "filaTomcat")
EM_ANDAMENTO_EM_C = ("emAtendimento", "naFila", "aguardandoRede")

LIMITE_TECNICO_S = 60  # para subir um servico, para o k6 sair e para cada chamada de administracao
S = 1_000_000_000


class TesteInterrompido(Exception):
    """O teste nao chegou ao fim. Nao e um teste invalido: nao conta como tentativa (REQ-E04)."""


@dataclass(frozen=True)
class Teste:
    """O que rodar. Os campos com valor de reserva so vao para o manifesto, menos `reinicia` e `tentativa`."""
    uso: str  # r1, k1, prep, ensaio... (tabela de 8.4)
    n: str    # o n das sementes (REQ-G05)
    combinacao: str
    cenario: str
    tentativa: int = 1
    reinicia: bool = True
    bateria: int = 0
    rodada: int = 0
    ordem: int = 0
    posicao_na_combinacao: int = 1
    teste_anterior: str | None = None

    @property
    def id(self) -> str:
        return configuracao.id_teste(self.uso, self.combinacao, self.cenario)


def executar(teste: Teste, config: dict[str, Any], x: float, pasta: Path, projeto: str = PROJETO,
             janela_val03_s: float = criterios.VAL03_JANELA_S, hash_configuracao: str = "") -> dict[str, Any]:
    """Roda o teste, grava os 8 arquivos, julga, grava o manifesto em `pasta` e o devolve."""
    profiles, config = configuracao.combinacao(config, teste.combinacao)
    esperada = configuracao.config_esperada_de_b(config, profiles)
    tempos = config["tempos_s"]
    with _nas_cpus_do_orquestrador(config):
        # 1. B com a combinacao pedida, e a JVM dele aquecida
        inicio = time.monotonic()
        if teste.reinicia:
            _recriar_b(config, profiles, projeto)
            conferir_config(_ler(ADMIN_B, "/config"), esperada)
            _aquecer_jvm(config, pasta, projeto)
        reinicio_s = time.monotonic() - inicio

        # 2. Tudo zerado e conferido
        inicio = time.monotonic()
        _zerar(tempos["drenagem_max"])
        config_b = _ler(ADMIN_B, "/config")
        conferir_config(config_b, esperada)
        estado_inicial = {"b": _ler(ADMIN_B, "/estado"), "c": _ler(ADMIN_C, "/estado")}
        imagens = _imagens(config, projeto)
        partidas = _partidas_dos_conteineres(projeto)

        # 3. Agenda de C e partida do k6
        trechos = chegadas.trechos_do_cenario(config, teste.cenario, x)
        lista = chegadas.lista_do_teste(config, teste.cenario, teste.n, x)
        prefixo = chegadas.prefixo(teste.id, teste.tentativa)
        with Coletor(config, projeto) as coletor:
            with _k6(config, pasta, lista, chegadas.usuarios_virtuais(config, trechos), prefixo,
                     tempos["preparo_partida"], projeto) as k6:
                agenda = agenda_de_c(config, teste.cenario, teste.n, k6.t0_ns)
                _admin(ADMIN_C, "POST", "/agenda", agenda)
                deslocamento_na_partida = deslocamento_ns()

                # 4. Fim da carga, mais o tempo de A desistir de tudo
                fim_da_carga_ns = k6.t0_ns + round((trechos[-1][1] + tempos["espera_desistencia"]) * S)
                linhas = _esperar_fim_da_carga(k6, fim_da_carga_ns)

            # 5. Drenagem
            inicio_drenagem_ns = time.monotonic_ns()
            _acelerar_c()
            _esperar_parados(tempos["drenagem_max"])
            fim_drenagem_ns = time.monotonic_ns()
        coletor.conferir()
        partidas_no_fim = _partidas_dos_conteineres(projeto)

        # 6. Exportacao
        relogio = chegadas.resumir_relogio(coletor.deslocamentos)
        pagamentos, consultas = chegadas.converter_saida(
            linhas, lista, trechos, prefixo, config["gerador"]["desistencia_ms"], relogio["deslocamentoNs"])
        chegadas.gravar_csv(pasta / "a_pagamentos.csv.gz", chegadas.COLUNAS_PAGAMENTOS, pagamentos)
        chegadas.gravar_csv(pasta / "a_consultas.csv.gz", chegadas.COLUNAS_CONSULTAS, consultas)
        requisicoes = _exportar(ADMIN_B, "requisicoes", pasta / "b_requisicoes.csv.gz")
        _exportar(ADMIN_B, "amostras", pasta / "b_amostras.csv.gz")
        _exportar(ADMIN_B, "banco", pasta / "b_banco.csv.gz")
        _exportar(ADMIN_C, "chamadas", pasta / "c_chamadas.csv.gz")
        _exportar(ADMIN_C, "amostras", pasta / "c_amostras.csv.gz")
        chegadas.gravar_csv(pasta / "recursos.csv.gz", COLUNAS_RECURSOS, coletor.linhas)
        relogio["desalinhamentoMs"] = chegadas.desalinhamento_ms(
            pagamentos, list(csv.DictReader(io.StringIO(requisicoes))))

    inicio_da_carga_ns = k6.t0_ns - tempos["aquecimento"] * S
    manifesto = {
        "idTeste": teste.id, "tentativa": teste.tentativa, "bateria": teste.bateria, "rodada": teste.rodada,
        "ordem": teste.ordem, "combinacao": teste.combinacao, "cenario": teste.cenario, "profiles": profiles,
        "xReqS": x,
        "sementes": {
            "pagamentos": chegadas.semente(config["semente"], "pagamentos", teste.n, teste.cenario),
            "consultas": chegadas.semente(config["semente"], "consultas", teste.n, teste.cenario),
            "tempoC": agenda["sementeTempo"], "falhaC": agenda["sementeFalha"]},
        "configB": config_b, "agendaC": agenda, "fases": config["cenarios"][teste.cenario]["fases"],
        "t0Ns": k6.t0_ns,
        "relogioParede": datetime.fromtimestamp((k6.t0_ns + deslocamento_na_partida) / S).astimezone()
                                 .isoformat(timespec="seconds"),
        "commit": saida(["git", "rev-parse", "HEAD"]).strip(),
        "hashConfiguracao": hash_configuracao,  # REQ-F03. Vazio no ensaio
        "imagens": imagens,
        "reiniciouB": teste.reinicia, "posicaoNaCombinacao": teste.posicao_na_combinacao,
        "testeAnterior": teste.teste_anterior,
        "estadoInicial": estado_inicial,
        "conteineres": {
            "reiniciaram": [parte for parte in SEMPRE_NO_AR if partidas[parte] != partidas_no_fim[parte]],
            "semMemoria": sorted(coletor.sem_memoria)},
        "relogio": relogio,
        "duracaoS": {
            "zeragem": round(inicio_da_carga_ns / S - inicio, 3),
            "reinicio": round(reinicio_s, 3),
            "carga": round((inicio_drenagem_ns - inicio_da_carga_ns) / S, 3),
            "drenagem": round((fim_drenagem_ns - inicio_drenagem_ns) / S, 3)},
    }
    dados = metricas.ler_teste(pasta)  # do disco: julga o que ficou gravado
    manifesto["validade"] = validade.julgar(dados, manifesto, config, janela_val03_s)
    manifesto["invariantes"] = reconciliacao.invariantes(dados["a_pagamentos"], dados["c_chamadas"])
    manifesto["duracaoS"]["exportacao"] = round((time.monotonic_ns() - fim_drenagem_ns) / S, 3)
    (pasta / "manifesto.json").write_text(json.dumps(manifesto, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifesto


def conferir_config(efetiva: dict[str, Any], esperada: dict[str, Any]) -> None:
    """B tem de estar com os parametros pedidos (REQ-F01)."""
    diferentes = [f"{nome}: pedido {esperada.get(nome)}, em uso {efetiva.get(nome)}"
                  for nome in sorted(esperada.keys() | efetiva.keys()) if esperada.get(nome) != efetiva.get(nome)]
    if diferentes:
        raise TesteInterrompido("B nao esta com a configuracao pedida. O teste nao comecou.\n" + "\n".join(diferentes))


def agenda_de_c(config: dict[str, Any], cenario: str, n: str, t0_ns: int) -> dict[str, Any]:
    """O corpo de POST /agenda (SPEC 4.2). Sem `c` no cenario, C fica saudavel o tempo todo."""
    c = config["cenarios"][cenario].get("c")
    trechos = [] if c is None else [{
        "inicioNs": t0_ns + round(c["de"] * S), "fimNs": t0_ns + round(c["ate"] * S),
        "mediaMs": c["media_ms"], "redeMs": c["rede_ms"], "erro": c["erro"]}]
    return {"sementeTempo": chegadas.semente(config["semente"], "tempoC", n, cenario),
            "sementeFalha": chegadas.semente(config["semente"], "falhaC", n, cenario), "trechos": trechos}


# --- k6 ---

@dataclass
class _K6:
    t0_ns: int
    processo: subprocess.Popen
    saida: Path


@contextlib.contextmanager
def _k6(config: dict[str, Any], pasta: Path, lista: chegadas.Lista, vus: int, prefixo: str, preparo_s: float,
        projeto: str) -> Iterator[_K6]:
    """Escolhe o instante 0 e parte o k6. Na saida, apaga a lista e o arquivo bruto (SPEC 7.4)."""
    with tempfile.TemporaryDirectory(dir=pasta, prefix="k6-") as temporaria:
        chegadas.gravar_lista(lista, Path(temporaria) / ARQUIVO_CHEGADAS)
        t0_ns = time.monotonic_ns() + round(preparo_s * S)
        processo = iniciar_k6(config, Path(temporaria), t0_ns, vus, prefixo, URL_PAGAMENTO, URL_CONSULTA, projeto)
        try:
            yield _K6(t0_ns, processo, Path(temporaria) / ARQUIVO_K6)
        finally:
            if processo.poll() is None:  # so em erro: o k6 nao pode seguir enviando
                for id_ in ids_dos_conteineres(projeto, GERADOR):
                    subprocess.run(["docker", "rm", "-f", id_], capture_output=True, start_new_session=True)
                processo.kill()
                processo.wait()


def iniciar_k6(config: dict[str, Any], pasta: Path, t0_ns: int, vus: int, prefixo: str, url_pagamento: str,
               url_consulta: str, projeto: str = PROJETO) -> subprocess.Popen:
    """Parte o k6, que le chegadas.json de `pasta`, grava k6.csv nela e termina sozinho (REQ-A07)."""
    variaveis = {
        "CHEGADAS": f"/dados/{ARQUIVO_CHEGADAS}",
        "T0_MS": chegadas.t0_ms(t0_ns, deslocamento_ns()),
        "DESISTENCIA_MS": config["gerador"]["desistencia_ms"],
        "VUS": vus,
        "PREFIXO": prefixo,
        "URL_PAGAMENTO": url_pagamento,
        "URL_CONSULTA": url_consulta,
    }
    comando = ["docker", "compose", "-p", projeto, "run", "--rm", "--no-deps", "-T",
               "-v", f"{pasta.resolve()}:/dados"]
    for nome, valor in variaveis.items():
        comando += ["-e", f"{nome}={valor}"]
    # O resumo do k6 sai em stdout e mostraria falhas e latencia na tela (SPEC 11.4).
    # Sessao propria, aqui e em toda chamada: o Ctrl+C do terminal vai para o grupo inteiro, e o primeiro
    # nao pode derrubar o teste (REQ-E10).
    return subprocess.Popen([*comando, GERADOR], cwd=configuracao.RAIZ, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, start_new_session=True,
                            env=os.environ | configuracao.variaveis_do_compose(config))


def _esperar_fim_da_carga(k6: _K6, fim_ns: int) -> list[str]:
    """Espera ate `fim_ns` e ate o k6 sair. Devolve as linhas que ele anotou."""
    while time.monotonic_ns() < fim_ns:
        if k6.processo.poll() not in (None, 0):  # nao espera minutos por um k6 que ja caiu
            break
        time.sleep(min(1, max(0, (fim_ns - time.monotonic_ns()) / S)))
    try:
        codigo = k6.processo.wait(LIMITE_TECNICO_S)
    except subprocess.TimeoutExpired:
        raise TesteInterrompido(f"O k6 nao terminou {LIMITE_TECNICO_S} s depois do fim da carga.") from None
    if codigo != 0:
        raise TesteInterrompido(f"O k6 saiu com o codigo {codigo}. Ele nao diz o motivo, porque REQ-A07 desliga "
                               "o log. Para ver, rode o k6 a mao com --log-output=stderr.")
    return k6.saida.read_text(encoding="utf-8").splitlines()


# --- B e C ---

def _recriar_b(config: dict[str, Any], profiles: Sequence[str], projeto: str) -> None:
    """Sobe banco e C, se faltarem, e cria um conteiner novo de B com estes profiles."""
    subir = ["up", "-d", "--no-build", "--pull", "never"]
    _compose(config, projeto, [*subir, "postgres", "adquirente"])
    _esperar(lambda: _banco_no_ar(projeto), "o PostgreSQL subir")
    _esperar(lambda: _no_ar(ADMIN_C), "C subir")
    _compose(config, projeto, [*subir, "--force-recreate", "gateway"], profiles)
    _esperar(lambda: _no_ar(ADMIN_B), "B subir")


def _aquecer_jvm(config: dict[str, Any], pasta: Path, projeto: str) -> None:
    """Pagamentos com C em drenagem (REQ-C09). A zeragem seguinte descarta os registros."""
    tempos = config["tempos_s"]
    _zerar(tempos["drenagem_max"])  # o banco guarda os ids do aquecimento anterior, que sao os mesmos
    _acelerar_c()
    lista = chegadas.gerar_lista([(0, tempos["jvm_aquecimento"], tempos["jvm_taxa"])], 0,
                                 chegadas.semente(config["semente"], "pagamentos", "jvm"), 0)
    preparo_s = tempos["preparo_partida"] - tempos["aquecimento"]  # o tempo que o k6 tem para subir (8.2, passo 3)
    with _k6(config, pasta, lista, config["gerador"]["jvm_vus"], "jvm-t1", preparo_s, projeto) as k6:
        _esperar_fim_da_carga(k6, k6.t0_ns + tempos["jvm_aquecimento"] * S)


def _zerar(espera_s: float) -> None:
    """Zera B e C (REQ-B08). Antes, espera o que ainda estiver em andamento."""
    _esperar_parados(espera_s)
    _admin(ADMIN_B, "POST", "/zerar")
    _admin(ADMIN_C, "POST", "/zerar")


def _acelerar_c() -> None:
    """Liga a drenagem de C. Fora do aquecimento da JVM, so com todo resultado de A ja decidido (REQ-E01)."""
    _admin(ADMIN_C, "POST", "/drenar")


def _esperar_parados(limite_s: float) -> None:
    """Espera B e C ficarem sem nada em andamento. Passado o limite, volta assim mesmo: VAL07 julga."""
    fim = time.monotonic() + limite_s
    seguidas = 0
    while seguidas < 2 and time.monotonic() < fim:  # duas: B pode chamar C de novo entre uma leitura e outra
        b, c = _ler(ADMIN_B, "/estado"), _ler(ADMIN_C, "/estado")
        parados = not any(b[campo] for campo in EM_ANDAMENTO_EM_B) and not any(c[campo] for campo in EM_ANDAMENTO_EM_C)
        seguidas = seguidas + 1 if parados else 0
        time.sleep(0.2)


def _esperar(condicao: Callable[[], bool], o_que: str) -> None:
    fim = time.monotonic() + LIMITE_TECNICO_S
    while not condicao():
        if time.monotonic() > fim:
            raise TesteInterrompido(f"Esperei {LIMITE_TECNICO_S} s por {o_que}. Veja o motivo com docker logs.")
        time.sleep(0.2)


def _banco_no_ar(projeto: str) -> bool:
    ids = ids_dos_conteineres(projeto, "postgres")
    return bool(ids) and subprocess.run(["docker", "exec", ids[0], "pg_isready", "-h", "127.0.0.1", "-p", "15432"],
                                        capture_output=True, start_new_session=True).returncode == 0


def _no_ar(porta: int) -> bool:
    try:
        return _ler(porta, "/saude") == {"pronto": True}
    except TesteInterrompido:
        return False


def _admin(porta: int, metodo: str, caminho: str, corpo: Any = None) -> bytes:
    dados = None if metodo == "GET" else b"" if corpo is None else json.dumps(corpo).encode()
    pedido = urllib.request.Request(f"http://127.0.0.1:{porta}{caminho}", method=metodo, data=dados)
    quem = "B" if porta == ADMIN_B else "C"
    try:
        with urllib.request.urlopen(pedido, timeout=LIMITE_TECNICO_S) as resposta:
            return resposta.read()
    except urllib.error.HTTPError as erro:
        raise TesteInterrompido(f"{quem} recusou {metodo} {caminho}: {erro.code} {erro.read().decode()}") from erro
    except OSError as erro:
        raise TesteInterrompido(f"{quem} nao respondeu a {metodo} {caminho}: {erro}") from erro


def _ler(porta: int, caminho: str) -> dict[str, Any]:
    return json.loads(_admin(porta, "GET", caminho))


def _exportar(porta: int, nome: str, arquivo: Path) -> str:
    conteudo = _admin(porta, "GET", f"/exportar/{nome}")
    arquivo.write_bytes(gzip.compress(conteudo))
    return conteudo.decode()


# --- Docker e sistema ---

def _compose(config: dict[str, Any], projeto: str, argumentos: Sequence[str], profiles: Sequence[str] = ()) -> str:
    return saida(["docker", "compose", "-p", projeto, *argumentos],
                 os.environ | configuracao.variaveis_do_compose(config, profiles))


def saida(comando: Sequence[str], ambiente: dict[str, str] | None = None) -> str:
    """O que o comando escreveu, rodando na raiz do projeto."""
    r = subprocess.run(comando, cwd=configuracao.RAIZ, env=ambiente, capture_output=True, text=True,
                       start_new_session=True)
    if r.returncode != 0:
        raise TesteInterrompido(f"Falhou: {' '.join(comando)}\n{r.stderr.strip()}\n"
                                "Se faltar imagem, rode ./exp construir.")
    return r.stdout


def _partidas_dos_conteineres(projeto: str) -> dict[str, str]:
    """Quem e e desde quando roda cada conteiner. Se mudar durante o teste, ele reiniciou (VAL12)."""
    return {parte: saida(["docker", "inspect", "-f", "{{.Id}} {{.State.StartedAt}}",
                          *ids_dos_conteineres(projeto, parte)]) for parte in SEMPRE_NO_AR}


def derrubar(config: dict[str, Any], projeto: str = PROJETO) -> None:
    """Remove os conteineres e libera as portas. Os dados do banco, em memoria, se perdem."""
    # O k6 de um programa que morreu continua vivo, e o `down` nao remove conteiner criado por `run`.
    k6 = saida(["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={projeto}",
                "--filter", f"label=com.docker.compose.service={GERADOR}"]).split()
    if k6:
        saida(["docker", "rm", "-f", *k6])
    _compose(config, projeto, ["down"])


def imagens_construidas(config: dict[str, Any]) -> dict[str, str]:
    """O ID das quatro imagens que o compose.yml pede. Nao precisa de conteiner (REQ-F03)."""
    servicos = json.loads(_compose(config, PROJETO, ["--profile", GERADOR, "config", "--format", "json"]))["services"]
    return {parte: saida(["docker", "image", "inspect", "-f", "{{.Id}}", servicos[parte]["image"]]).strip()
            for parte in ("gateway", "adquirente", GERADOR, "postgres")}


def _imagens(config: dict[str, Any], projeto: str) -> dict[str, str]:
    """O ID de cada imagem em uso. B, C e banco: a do conteiner. k6: a do compose.yml, porque ele ainda nao subiu."""
    em_uso = {parte: saida(["docker", "inspect", "-f", "{{.Image}}", *ids_dos_conteineres(projeto, parte)]).strip()
              for parte in SEMPRE_NO_AR}
    return imagens_construidas(config) | em_uso


@contextlib.contextmanager
def _nas_cpus_do_orquestrador(config: dict[str, Any]) -> Iterator[None]:
    """O programa e o que ele abre (docker, coletor) ficam fora das CPUs de A, B e C (SPEC 3.4)."""
    antes = os.sched_getaffinity(0)
    os.sched_setaffinity(0, cpus(config["recursos"]["orquestrador"]["cpus"]))
    try:
        yield
    finally:
        os.sched_setaffinity(0, antes)
