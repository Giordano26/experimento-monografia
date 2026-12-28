"""Ajuda dos testes que usam conteineres. Nunca gera nem toca nas imagens do experimento (REQ-X05)."""

import csv
import io
import json
import math
import os
import subprocess
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from experimento import chegadas, configuracao, execucao

PROJETO = "experimento-teste"
ETIQUETA = "1.0-teste"
SEMPRE_NS = 2**63 - 1
MS = 1_000_000


def compose(*argumentos: str, **variaveis: str) -> str:
    """Roda o docker compose em um projeto separado, para nao tocar no do experimento."""
    ambiente = os.environ | configuracao.variaveis_do_compose(configuracao.carregar()) | variaveis
    comando = ["docker", "compose", "-p", PROJETO, *argumentos]
    r = subprocess.run(comando, cwd=configuracao.RAIZ, env=ambiente, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def admin(metodo: str, caminho: str, corpo: object = None, porta: int = 18083) -> str:
    """Rota de administracao de C (18083) ou de B (18082)."""
    dados = json.dumps(corpo).encode() if corpo is not None else b""
    pedido = urllib.request.Request(f"http://127.0.0.1:{porta}{caminho}", method=metodo,
                                    data=dados if metodo == "POST" else None)
    with urllib.request.urlopen(pedido, timeout=30) as resposta:
        return resposta.read().decode()


def estado() -> dict:
    return json.loads(admin("GET", "/estado"))


def exportar(nome: str) -> list[dict[str, int]]:
    linhas = csv.DictReader(io.StringIO(admin("GET", f"/exportar/{nome}")))
    return [{k: v if k == "id_pagamento" else int(v) for k, v in linha.items()} for linha in linhas]


def agenda(media_ms: float, rede_ms: float = 0, erro: float = 0.0) -> None:
    admin("POST", "/agenda", {"sementeTempo": 1, "sementeFalha": 2, "trechos": [
        {"inicioNs": 0, "fimNs": SEMPRE_NS, "mediaMs": media_ms, "redeMs": rede_ms, "erro": erro}]})


def esperar(condicao: Callable[[], bool], limite_s: float) -> None:
    fim = time.monotonic() + limite_s
    while not condicao():
        assert time.monotonic() < fim, f"C nao chegou ao estado esperado: {estado()}"
        time.sleep(0.1)


def parado() -> bool:
    e = estado()
    return e["emAtendimento"] == e["naFila"] == e["aguardandoRede"] == 0


def ligar_c(cv: str) -> None:
    compose("up", "-d", "--no-build", "--force-recreate", "adquirente",
            VERSAO_SPEC=ETIQUETA, ADQUIRENTE_CV=cv)
    esperar_saude("C", 18083)


def ligar_b(*profiles: str) -> None:
    """Sobe o banco, espera por ele e sobe B com estas tecnicas. C fica por conta de quem chama."""
    compose("up", "-d", "--no-build", "--force-recreate", "postgres", VERSAO_SPEC=ETIQUETA)
    fim = time.monotonic() + 30
    while subprocess.run(["docker", "exec", f"{PROJETO}-postgres-1", "pg_isready", "-h", "127.0.0.1", "-p", "15432"],
                         capture_output=True).returncode != 0:
        assert time.monotonic() < fim, "o PostgreSQL nao subiu"
        time.sleep(0.2)
    compose("up", "-d", "--no-build", "--force-recreate", "gateway",
            VERSAO_SPEC=ETIQUETA, GATEWAY_PROFILES=",".join(profiles))
    esperar_saude("B", 18082)


def esperar_saude(quem: str, porta: int) -> None:
    def no_ar() -> bool:
        try:
            return json.loads(admin("GET", "/saude", porta=porta)) == {"pronto": True}
        except OSError:
            return False

    fim = time.monotonic() + 30
    while not no_ar():
        assert time.monotonic() < fim, f"{quem} nao subiu"
        time.sleep(0.2)


@dataclass
class ExecucaoK6:
    """O que sobra de uma execucao do k6: as linhas dele e as leituras feitas uma vez por segundo."""
    t0_ns: int
    linhas: list[str]
    deslocamentos: list[int]
    cpu: list[tuple[int, int]]  # t_ns, uso acumulado em us
    memoria_max_mb: float
    dono: int

    def converter(self, lista: chegadas.Lista, trechos: list[chegadas.Trecho], prefixo: str,
                  desistencia_ms: float) -> tuple[list[dict], list[dict]]:
        mediana = chegadas.resumir_relogio(self.deslocamentos)["deslocamentoNs"]
        return chegadas.converter_saida(self.linhas, lista, trechos, prefixo, desistencia_ms, mediana)


def rodar_k6(pasta: Path, lista: chegadas.Lista, vus: int, prefixo: str, url_pagamento: str,
             url_consulta: str, preparo_s: float, ao_iniciar: Callable[[int], None] = lambda t0_ns: None,
             ) -> ExecucaoK6:
    """Roda o k6 no conteiner do compose.yml. preparo_s: quanto falta para o instante 0."""
    chegadas.gravar_lista(lista, pasta / execucao.ARQUIVO_CHEGADAS)
    t0_ns = time.monotonic_ns() + round(preparo_s * 1000) * MS
    ao_iniciar(t0_ns)
    processo = execucao.iniciar_k6(configuracao.carregar(), pasta, t0_ns, vus, prefixo,
                                   url_pagamento, url_consulta, projeto=PROJETO)
    deslocamentos, cpu, memoria, cgroup = [], [], 0, None
    while processo.poll() is None:
        deslocamentos.append(execucao.deslocamento_ns())
        if cgroup is None:
            ids = subprocess.run(["docker", "ps", "-q", "--no-trunc", "--filter",
                                  f"label=com.docker.compose.project={PROJETO}", "--filter",
                                  "label=com.docker.compose.service=gerador"],
                                 capture_output=True, text=True, check=True).stdout.split()
            cgroup = Path(f"/sys/fs/cgroup/system.slice/docker-{ids[0]}.scope") if ids else None
        if cgroup is not None:
            try:
                uso = int((cgroup / "cpu.stat").read_text().split()[1])
                memoria = max(memoria, int((cgroup / "memory.peak").read_text()))
                cpu.append((time.monotonic_ns(), uso))
            except OSError:  # o conteiner acabou entre uma leitura e outra
                pass
        time.sleep(1)
    assert processo.returncode == 0, f"k6 saiu com {processo.returncode}"
    saida = pasta / execucao.ARQUIVO_K6
    return ExecucaoK6(t0_ns, saida.read_text().splitlines(), deslocamentos, cpu, memoria / 1024**2,
                      saida.stat().st_uid)


def percentil(valores: list[float], p: float) -> float:
    """O menor valor que deixa ao menos p% dos outros abaixo ou igual a ele."""
    return sorted(valores)[math.ceil(len(valores) * p / 100) - 1]
