"""Um teste do experimento, do comeco ao fim (SPEC 8.2 e 7.4). C, B, banco e k6 em conteineres."""

import copy
import csv
import gzip
import json
import multiprocessing
import os
import re
import signal
import subprocess
import time
from collections import Counter
from pathlib import Path

import pytest

from apoio import ETIQUETA, MS, PROJETO, compose
from experimento import chegadas, coletor, configuracao, criterios, execucao, preparacao
from experimento.execucao import TesteInterrompido

SPEC = (configuracao.RAIZ / "SPEC.md").read_text(encoding="utf-8")
CONFIG = configuracao.carregar()
X = CONFIG["capacidade"]["x_nominal"]
S = 1_000_000_000
TUDO = "adm+blk+cb+rt"


def curta(carga_s: int, lento_s: int) -> dict:
    """O config.yml com SA1, SC1 e aquecimentos curtos. So os tempos mudam. A etiqueta e a das imagens de teste."""
    c = copy.deepcopy(CONFIG)
    c["versao_spec"] = ETIQUETA
    c["tempos_s"] |= {"aquecimento": 10, "preparo_partida": 15, "jvm_aquecimento": 10}
    c["cenarios"]["SC1"] |= {"fases": [[0, carga_s, 0.8]], "coorte": [0, lento_s], "recuperacao_de": lento_s}
    c["cenarios"]["SC1"]["c"]["ate"] = lento_s
    c["cenarios"]["SA1"] = {"fases": [[0, carga_s, 1.5]], "coorte": [0, carga_s]}
    return c


def ler(pasta: Path, nome: str) -> list[dict[str, str]]:
    with gzip.open(pasta / f"{nome}.csv.gz", "rt", encoding="utf-8", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


# --- sem conteiner ---

def test_req_f01_config_de_b_diferente_do_pedido_interrompe():
    esperada = configuracao.config_esperada_de_b(CONFIG, ["bulkhead"])
    execucao.conferir_config(esperada, esperada)
    efetiva = esperada | {"pool_http": 25, "bulkhead": {"limite": 60, "espera_ms": 0}}
    with pytest.raises(TesteInterrompido) as erro:
        execucao.conferir_config(efetiva, esperada)
    assert "pool_http: pedido 400, em uso 25" in str(erro.value)
    assert "bulkhead" in str(erro.value) and "threads_max" not in str(erro.value)


def test_req_c06_agenda_em_instantes_absolutos():
    agenda = execucao.agenda_de_c(CONFIG, "SC2", "1", t0_ns=1000 * S)
    assert agenda == {
        "sementeTempo": chegadas.semente(CONFIG["semente"], "tempoC", "1", "SC2"),
        "sementeFalha": chegadas.semente(CONFIG["semente"], "falhaC", "1", "SC2"),
        "trechos": [{"inicioNs": 1000 * S, "fimNs": 1120 * S, "mediaMs": 105, "redeMs": 600, "erro": 0.0}]}
    assert execucao.agenda_de_c(CONFIG, "SA1", "1", t0_ns=0)["trechos"] == []


def test_cpus_do_config():
    assert execucao.cpus("0-3") == {0, 1, 2, 3} and execucao.cpus("8") == {8}


def test_val12_mortes_por_memoria_do_cgroup():
    eventos = "low 0\nhigh 0\nmax 12\noom 3\noom_kill {}\noom_group_kill 0\n"
    assert [coletor.mortes_por_memoria(eventos.format(n)) for n in (0, 2)] == [0, 2]


SOQUETES = """  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 0100007F:46A0 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 1
   1: 0100007F:9C40 0100007F:46A0 {} 00000000:00000000 00:00000000 00000000  1000        0 2
   2: 0100007F:46A0 0100007F:9C40 04 00000000:00000000 00:00000000 00000000  1000        0 3
   3: 0100007F:9C41 0100007F:46A1 04 00000000:00000000 00:00000000 00000000  1000        0 4
"""


@pytest.mark.parametrize("estado, presos", [("02", 1), ("04", 1), ("01", 0), ("05", 0), ("06", 0)])
def test_req_e01_conta_as_conexoes_que_o_linux_ainda_nao_entregou_a_b(estado, presos):
    """02 e SYN-SENT, 04 e FIN-WAIT-1. So conta o lado de A, e so para a porta de pagamentos (18080 = 46A0)."""
    assert execucao.contar_presas(SOQUETES.format(estado)) == presos


def test_req_e01_a_drenagem_espera_as_conexoes_presas_no_linux(monkeypatch):
    """B e C dizem que pararam, mas ainda ha pagamento para entrar."""
    relogio, presas = [0.0], [3, 2, 0, 1, 0, 0]
    vazio = dict.fromkeys(execucao.EM_ANDAMENTO_EM_B + execucao.EM_ANDAMENTO_EM_C, 0)
    monkeypatch.setattr(execucao, "_ler", lambda porta, caminho: vazio)
    monkeypatch.setattr(execucao, "_presas_no_linux", lambda: presas.pop(0))
    monkeypatch.setattr(execucao.time, "monotonic", lambda: relogio[0])
    monkeypatch.setattr(execucao.time, "sleep", lambda s: relogio.__setitem__(0, relogio[0] + s))
    execucao._esperar_parados(120)
    assert presas == [], "so para depois de duas leituras seguidas sem nada"

    monkeypatch.setattr(execucao, "_presas_no_linux", lambda: 1)
    relogio[0] = 0.0
    execucao._esperar_parados(120)
    assert relogio[0] == pytest.approx(120, abs=1), "passado o limite, segue: VAL07 julga"


def test_req_e01_sem_b_nao_olha_as_conexoes_dele(monkeypatch):
    monkeypatch.setattr(execucao, "_ler", lambda porta, caminho: dict.fromkeys(execucao.EM_ANDAMENTO_EM_C, 0))
    monkeypatch.setattr(execucao, "_presas_no_linux", lambda: pytest.fail("olhou"))
    execucao._esperar_parados(120, com_b=False)


# --- de ponta a ponta ---

@pytest.fixture(scope="module")
def conteineres(imagem_b: None):
    yield
    compose("rm", "-sf", "gateway", "postgres", VERSAO_SPEC=ETIQUETA)


@pytest.fixture(scope="module")
def dois_testes(conteineres, tmp_path_factory) -> dict[str, tuple[Path, dict]]:
    """SC1 curto: 10 s de aquecimento, 10 s com C lento e 10 s de volta, na `base` e no conjunto."""
    feitos = {}
    for combinacao in ("base", TUDO):
        pasta = tmp_path_factory.mktemp("teste")
        teste = execucao.Teste(uso="r1", n="1", combinacao=combinacao, cenario="SC1", rodada=1, bateria=1, ordem=1)
        feitos[combinacao] = pasta, execucao.executar(teste, curta(20, 10), X, pasta, projeto=PROJETO)
    return feitos


def test_spec_7_4_grava_os_oito_arquivos_e_o_manifesto_do_autor(dois_testes, capsys):
    tabela = re.findall(r"^\| `(\w+)` \| (.*) \|$", SPEC[SPEC.index("### 7.4"):SPEC.index("`manifesto.json`:")], re.M)
    assert len(tabela) == 8
    for combinacao, (pasta, _) in dois_testes.items():
        assert {a.name for a in pasta.iterdir()} == {f"{nome}.csv.gz" for nome, _ in tabela} | {"manifesto.json"}
        assert {(a.stat().st_uid, a.stat().st_gid) for a in pasta.iterdir()} == {(os.getuid(), os.getgid())}
        with capsys.disabled():
            print(f"\n  {combinacao}:")
            for a in sorted(pasta.iterdir()):
                print(f"    {a.name:24} {a.stat().st_size:>8} bytes  dono {a.owner()}")
        for nome, descricao in tabela:
            colunas = list(ler(pasta, nome)[0])
            if nome == "b_amostras":
                estado = json.loads(re.search(r"^\| `GET /estado` \| `(\{\"emAndamento.*\})` \|", SPEC, re.M).group(1))
                assert colunas == ["t_ns", *estado]
            elif nome == "b_banco":
                assert colunas == ["id_pagamento", "valor_centavos", "estado", "codigo", "tentativas",
                                   "recebido_ns", "finalizado_ns"]
            else:
                assert colunas == re.match(r"`([\w,]+)`", descricao).group(1).split(",")


def test_spec_7_4_manifesto_tem_as_chaves_da_spec(dois_testes):
    molde = json.loads(re.search(r"`manifesto\.json`:\n```json\n(.*?)```", SPEC, re.S).group(1))
    for combinacao, (pasta, devolvido) in dois_testes.items():
        m = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
        assert m == devolvido
        assert set(m) == set(molde) | {"estadoInicial", "conteineres", "invariantes"}
        for grupo in ("sementes", "imagens", "relogio", "duracaoS"):
            assert set(m[grupo]) == set(molde[grupo])
        assert m["idTeste"] == configuracao.id_teste("r1", combinacao, "SC1")
        assert m["validade"]["valido"], m["validade"]
        assert set(m["validade"]["criterios"]) == {f"VAL{i:02d}" for i in range(1, 15)}
        assert m["conteineres"] == {"reiniciaram": [], "semMemoria": []}
        assert m["configB"]["profiles"] == m["profiles"]
        assert m["agendaC"]["trechos"][0]["inicioNs"] == m["t0Ns"]
        assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", i) for i in m["imagens"].values())
        assert re.fullmatch(r"[0-9a-f]{40}", m["commit"])
        assert m["imagens"] == execucao.imagens_construidas(curta(20, 10)), "REQ-F03: o hash usa outros IDs"


def test_req_e01_os_passos_do_teste_aconteceram(dois_testes, capsys):
    for combinacao, (pasta, m) in dois_testes.items():
        a, consultas = ler(pasta, "a_pagamentos"), ler(pasta, "a_consultas")
        b, banco, c = ler(pasta, "b_requisicoes"), ler(pasta, "b_banco"), ler(pasta, "c_chamadas")
        with capsys.disabled():
            print(f"\n  {combinacao}: {len(a)} pagamentos {dict(Counter(p['http'] for p in a))}; "
                  f"{len(c)} chamadas a C, {sum(l['drenagem'] == '1' for l in c)} na drenagem\n"
                  f"    duracaoS {m['duracaoS']}\n    relogio {m['relogio']}")

        # Zerado antes da carga, e sem residuo do aquecimento da JVM
        inicial = m["estadoInicial"]
        assert inicial["b"].pop("circuito") == "FECHADO" and inicial["b"].pop("linhasNoBanco") == 1
        assert set(inicial["b"].values()) == {0} and set(inicial["c"].values()) == {0, False}
        ids = {p["id_pagamento"] for p in a}
        assert all(i.startswith(f"{m['idTeste']}-t1-") for i in ids)
        assert {l["id_pagamento"] for l in b if l["tipo"] == "PAGAMENTO"} <= ids
        assert {l["id_pagamento"] for l in c} <= {l["id_pagamento"] for l in banco}
        assert {l["id_pagamento"] for l in banco} <= ids | {"consulta-fixa"}

        # A drenagem acabou, e nada ficou pela metade
        assert "RECEBIDO" not in {l["estado"] for l in banco}

        # O aquecimento foi saudavel, e C ficou lento so no trecho pedido
        aquecimento = [p for p in a if p["fase"] == "aquecimento"]
        assert sum(p["http"] == "200" for p in aquecimento) >= 0.98 * len(aquecimento)
        for inicio, fim, media in ((-10, 0, 105), (0, 10, 500), (10, 20, 105)):
            tempos = [int(l["fim_ns"]) - int(l["inicio_ns"]) for l in c if l["drenagem"] == "0"
                      and inicio * S <= int(l["inicio_ns"]) - m["t0Ns"] < fim * S]
            assert sum(tempos) / len(tempos) / MS == pytest.approx(media, rel=0.05)

        # As consultas vao do aquecimento ao fim da carga
        assert {l["fase"] for l in consultas} == {"aquecimento", "fase1"}


def test_req_g05_as_duas_combinacoes_receberam_as_mesmas_chegadas(dois_testes):
    listas = [[(int(p["planejado_ns"]) - m["t0Ns"]) / MS for p in ler(pasta, "a_pagamentos")]
              for pasta, m in dois_testes.values()]
    assert len(listas[0]) == len(listas[1])
    assert max(abs(i - j) for i, j in zip(*listas)) < 5


def test_req_a08_val11_relogios_alinhados_e_recursos_uma_vez_por_segundo(dois_testes, capsys):
    for combinacao, (pasta, m) in dois_testes.items():
        linhas = ler(pasta, "recursos")
        assert {l["processo"] for l in linhas} == {"gateway", "adquirente", "gerador", "postgres"}
        instantes = sorted({int(l["t_ns"]) for l in linhas})
        lacunas = [(j - i) / S for i, j in zip(instantes, instantes[1:])]
        assert max(lacunas) < 1.5 and min(lacunas) > 0.5
        # Do antes do aquecimento ate a carga acabar
        assert instantes[0] < m["t0Ns"] - 10 * S and instantes[-1] > m["t0Ns"] + 20 * S
        with capsys.disabled():
            print(f"\n  {combinacao}: maior lacuna {max(lacunas):.2f} s")
            for parte in ("gateway", "adquirente", "gerador", "postgres"):
                da_parte = [l for l in linhas if l["processo"] == parte]
                cpu = [float(l["cpu_pct_da_cota"]) for l in da_parte if l["cpu_pct_da_cota"]]
                memoria = max(float(l["memoria_mb"]) for l in da_parte)
                print(f"    {parte:10} {len(da_parte)} amostras; CPU maxima {max(cpu):.0f}% da cota; "
                      f"memoria maxima {memoria:.0f} MB")
                assert 0 <= min(cpu) and max(cpu) <= 110 and memoria > 5
        assert m["validade"]["criterios"]["VAL11"]["ok"]
        assert m["relogio"]["amplitudeMs"] <= 50 and abs(m["relogio"]["desalinhamentoMs"]) <= 50


def test_req_f01_b_com_outra_combinacao_interrompe_antes_da_carga(dois_testes, tmp_path):
    # B ficou com o conjunto; pede-se `blk` sem recriar.
    teste = execucao.Teste(uso="r1", n="1", combinacao="blk", cenario="SC1", reinicia=False)
    with pytest.raises(TesteInterrompido, match="profiles"):
        execucao.executar(teste, curta(20, 10), X, tmp_path, projeto=PROJETO)
    assert list(tmp_path.iterdir()) == []


def test_erro_no_meio_da_carga_nao_deixa_o_k6_rodando(dois_testes, tmp_path, monkeypatch):
    def falhar(*_) -> None:
        raise TesteInterrompido("de proposito")

    monkeypatch.setattr(execucao, "_esperar_fim_da_carga", falhar)
    teste = execucao.Teste(uso="r1", n="1", combinacao=TUDO, cenario="SC1", reinicia=False)
    with pytest.raises(TesteInterrompido, match="de proposito"):
        execucao.executar(teste, curta(20, 10), X, tmp_path, projeto=PROJETO)
    vivos = subprocess.run(["docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={PROJETO}",
                            "--filter", "label=com.docker.compose.service=gerador"],
                           capture_output=True, text=True, check=True).stdout
    assert vivos == ""


def test_req_e01_drenagem_acelerada_nao_muda_a_contagem(conteineres, tmp_path, monkeypatch, capsys):
    """SC1 curto na `base`, lento ate o fim da carga, para sobrar fila. Com e sem POST /drenar no fim.

    A segunda execucao usa o mesmo B, so zerado, como entre dois cenarios da mesma combinacao (SPEC 8.3).
    """
    cobrados = {}
    for acelerada in (True, False):
        pasta = tmp_path / str(acelerada)
        pasta.mkdir()
        if not acelerada:
            monkeypatch.setattr(execucao, "_acelerar_c", lambda: None)
        teste = execucao.Teste(uso="r1", n="1", combinacao="base", cenario="SC1", reinicia=acelerada)
        m = execucao.executar(teste, curta(20, 20), X, pasta, projeto=PROJETO)
        chamadas = ler(pasta, "c_chamadas")
        na_drenagem = sum(l["drenagem"] == "1" for l in chamadas)
        cobrados[acelerada] = Counter(l["id_pagamento"] for l in chamadas if l["cobrou"] == "1")
        with capsys.disabled():
            print(f"\n  acelerada={acelerada}: {len(cobrados[acelerada])} pagamentos cobrados, {na_drenagem} na "
                  f"drenagem, que durou {m['duracaoS']['drenagem']} s")
        assert (na_drenagem > 0) == acelerada, "nao sobrou fila: o teste nao provou nada"
        assert set(cobrados[acelerada].values()) == {1}
        with capsys.disabled():
            conferir_colapso(m, pasta)
    assert cobrados[True] == cobrados[False]


def conferir_colapso(m: dict, pasta: Path) -> None:
    """O pool de B encheu, sobrou trabalho no fim da carga, e o teste vale assim mesmo (SPEC 8.6)."""
    fim_da_carga = m["t0Ns"] + 20 * S
    pendentes = sum(int(l["entrada_thread_ns"]) < fim_da_carga < int(l["saida_ns"]) for l in ler(pasta, "b_requisicoes"))
    na_fila = max(int(l["filaTomcat"]) for l in ler(pasta, "b_amostras") if int(l["t_ns"]) >= fim_da_carga)
    print(f"    {m['cenario']}: {pendentes} em B e {na_fila} na fila do Tomcat no fim da carga")
    for nome, c in m["validade"]["criterios"].items():
        print(f"      {nome} {'ok   ' if c['ok'] else 'FALHA'} {c['valor']}")
    assert pendentes >= 190, "B nao saturou: o teste nao provou nada"
    assert m["validade"]["valido"]
    assert m["invariantes"] == {"duplicidade": 0, "falsoNaoCobrado": 0}


def test_spec_8_6_o_colapso_em_sa1_e_valido(conteineres, tmp_path, capsys):
    """SC1 em colapso e conferido no teste da drenagem, que ja deixa fila em C."""
    teste = execucao.Teste(uso="r1", n="1", combinacao="base", cenario="SA1")
    m = execucao.executar(teste, curta(20, 10), X, tmp_path, projeto=PROJETO)
    with capsys.disabled():
        print()
        conferir_colapso(m, tmp_path)


def test_req_e04_derrubar_remove_o_k6_de_um_programa_morto(tmp_path):
    """Com SIGKILL no programa, o conteiner do k6 segue vivo e mandaria carga para o teste seguinte."""
    chegadas.gravar_lista(chegadas.gerar_lista([(0, 60, 5)], 0, 1, 0), tmp_path / execucao.ARQUIVO_CHEGADAS)
    k6 = execucao.iniciar_k6(CONFIG, tmp_path, time.monotonic_ns() + 60 * S, 10, "x", "http://127.0.0.1:9/",
                             "http://127.0.0.1:9/", PROJETO)
    fim = time.monotonic() + 30
    while not coletor.ids_dos_conteineres(PROJETO, coletor.GERADOR):
        assert time.monotonic() < fim, "o k6 nao subiu"
        time.sleep(0.2)
    k6.kill()
    k6.wait()
    assert coletor.ids_dos_conteineres(PROJETO, coletor.GERADOR)
    execucao.derrubar(CONFIG | {"versao_spec": ETIQUETA}, PROJETO)
    assert not coletor.ids_dos_conteineres(PROJETO, coletor.GERADOR)


# --- preparacao (SPEC 11.1): k6 direto em C, e a queda de proposito ---

def test_req_p05_k6_direto_em_c_mede_a_capacidade_e_o_gerador(imagem_c, tmp_path, capsys):
    """Passos 3 e 2, com 5 s de aquecimento e 15 s de janela. So C esta no ar."""
    execucao.derrubar(curta(20, 10), PROJETO)
    testes = [execucao.TesteEmC("prep-x1", "prep1", ((-5, 0, 1.4 * X), (0, 15, 1.4 * X)), 0, drenando=False),
              execucao.TesteEmC("gerador", "gerador", ((0, 15, 2.0 * X),), 20, drenando=True)]
    feitos = {}
    for teste in testes:
        pasta = tmp_path / teste.id
        pasta.mkdir()
        m = feitos[teste.id] = execucao.executar_em_c(teste, curta(20, 10), pasta, PROJETO)
        with capsys.disabled():
            print(f"\n  {teste.id}: {m['medidas']}\n    {m['validade']}")
        assert m == json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
        assert set(m["validade"]["criterios"]) == {"VAL01", "VAL02", "VAL11", "VAL12", "VAL13"}
        assert m["validade"]["valido"] and m["invariantes"] == {"duplicidade": 0, "falsoNaoCobrado": 0}
        assert set(m["medidas"]["cpu_pct"]) == {"adquirente", "gerador"}
    assert 262 <= feitos["prep-x1"]["medidas"]["conclusoes_por_s"] <= 290
    assert feitos["gerador"]["medidas"]["conclusoes_por_s"] == pytest.approx(2 * X, rel=0.05)
    assert {a.name for a in (tmp_path / "gerador").iterdir()} == {"manifesto.json"}, "registros descartados (SPEC 8.4)"
    assert (tmp_path / "prep-x1" / "c_chamadas.csv.gz").exists()
    assert not coletor.ids_dos_conteineres(PROJETO, "gateway")


def test_req_p04_queda_de_verdade_no_meio_da_carga_e_retomada(conteineres, tmp_path):
    """SIGKILL no programa e em todos os conteineres, com o k6 enviando. Depois, o mesmo teste roda do zero."""
    config, teste = curta(20, 10), execucao.Teste(uso="prep-queda", n="prep1", combinacao="base", cenario="SA1")
    partida, meio, inteiro = tmp_path / "partida", tmp_path / "meio", tmp_path / "inteiro"
    meio.mkdir(), inteiro.mkdir()

    def executar() -> None:
        execucao.executar(teste, config, X, meio, projeto=PROJETO)

    def anotar() -> None:
        ligados = [p for p in (*coletor.SEMPRE_NO_AR, coletor.GERADOR) if coletor.ids_dos_conteineres(PROJETO, p)]
        partida.write_text(" ".join(ligados))

    filho = multiprocessing.get_context("fork").Process(
        target=lambda: preparacao.cair_no_meio(executar, 45, anotar, PROJETO))
    filho.start()
    filho.join(120)
    assert filho.exitcode == -signal.SIGKILL and not (meio / "manifesto.json").exists()
    assert partida.read_text() == "gateway adquirente postgres gerador", "a queda nao foi no meio da carga"

    time.sleep(criterios.PREPARACAO_VIGIA_ESPERA_S)
    vivos = ["docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={PROJETO}"]
    assert subprocess.run(vivos, capture_output=True, text=True, check=True).stdout == ""
    execucao.derrubar(config, PROJETO)
    m = execucao.executar(teste, config, X, inteiro, projeto=PROJETO)
    assert m["validade"]["valido"], m["validade"]
