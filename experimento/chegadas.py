"""Lista de chegadas que o k6 recebe e conversao do que ele devolve (SPEC 6).

O k6 so espera, envia e anota. Todo sorteio e toda conta ficam aqui.
"""

import csv
import gzip
import hashlib
import json
import math
import random
import statistics
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path
from typing import Any

from experimento import criterios

PAGAMENTO, CONSULTA = 0, 1
COLUNAS_PAGAMENTOS = ["id_pagamento", "fase", "planejado_ns", "enviado_ns", "recebido_ns",
                      "http", "codigo", "cobrado", "resultado"]
COLUNAS_CONSULTAS = ["seq", "fase", "planejado_ns", "enviado_ns", "recebido_ns", "http", "resultado"]
K6_PRAZO_ESGOTADO = 1050  # error_code do k6 (REQ-A06)

Trecho = tuple[float, float, float]  # inicio_s, fim_s, pagamentos por segundo
Lista = list[list[float]]            # [ms desde o instante 0, tipo]


def semente(base: int, fluxo: str, n: str, cenario: str = "-") -> int:
    """Semente de um teste (REQ-G05). Nao depende da combinacao nem da tentativa."""
    if fluxo not in ("pagamentos", "consultas", "tempoC", "falhaC"):
        raise ValueError(f"fluxo desconhecido: {fluxo}")
    resumo = hashlib.sha256(f"{base}|{fluxo}|{n}|{cenario}".encode()).digest()
    # Java le com sinal; o random.Random do Python ignora o sinal, e por isso recebe sem.
    return int.from_bytes(resumo[:8], "big", signed=fluxo in ("tempoC", "falhaC"))


def trechos_do_cenario(config: dict[str, Any], cenario: str, x: float) -> list[Trecho]:
    """O aquecimento e as fases do cenario, com a taxa em pagamentos por segundo."""
    aquecimento = (-config["tempos_s"]["aquecimento"], 0, criterios.AQUECIMENTO_MULTIPLO * x)
    return [aquecimento] + [(inicio, fim, multiplo * x) for inicio, fim, multiplo in config["cenarios"][cenario]["fases"]]


def _poisson(trechos: list[Trecho], semente_: int) -> list[float]:
    """Chegadas em ms. Uma so sequencia de sorteios; o relogio recomeca no inicio de cada trecho (REQ-A01)."""
    sorteio = random.Random(semente_)
    chegadas = []
    for inicio_s, fim_s, taxa in trechos:
        t = inicio_s
        while True:
            t += -math.log(1 - sorteio.random()) / taxa
            ms = round(t * 1000, 3)
            if ms >= fim_s * 1000:
                break
            chegadas.append(ms)
    return chegadas


def gerar_lista(trechos: list[Trecho], consultas_por_s: float,
                semente_pagamentos: int, semente_consultas: int) -> Lista:
    """Junta os dois fluxos, em ordem de chegada. Com consultas_por_s = 0, so ha pagamentos."""
    lista = [[ms, PAGAMENTO] for ms in _poisson(trechos, semente_pagamentos)]
    if consultas_por_s > 0:
        constantes = [(inicio, fim, consultas_por_s) for inicio, fim, _ in trechos]
        lista += [[ms, CONSULTA] for ms in _poisson(constantes, semente_consultas)]
    return sorted(lista)


def lista_do_teste(config: dict[str, Any], cenario: str, n: str, x: float) -> Lista:
    """A lista de um cenario na rodada (ou uso) n. A combinacao nao entra na conta."""
    return gerar_lista(trechos_do_cenario(config, cenario, x), config["gerador"]["consultas_por_s"],
                       semente(config["semente"], "pagamentos", n, cenario),
                       semente(config["semente"], "consultas", n, cenario))


def gravar_lista(lista: Lista, arquivo: Path) -> None:
    arquivo.write_text(json.dumps(lista, separators=(",", ":")), encoding="utf-8")


def usuarios_virtuais(config: dict[str, Any], trechos: list[Trecho]) -> int:
    """Quantos usuarios o k6 precisa para nunca faltar um livre (REQ-A02)."""
    g = config["gerador"]
    maior_taxa = max(taxa for _, _, taxa in trechos) + g["consultas_por_s"]
    return math.ceil(g["vus_por_envio_s"] * maior_taxa) + g["vus_folga"]


def prefixo(id_teste: str, tentativa: int) -> str:
    """Comeco do idPagamento; o k6 completa com a posicao na lista (REQ-A05)."""
    return f"{id_teste}-t{tentativa}"


def id_pagamento(prefixo_: str, seq: int) -> str:
    """O mesmo que gerador.js monta."""
    return f"{prefixo_}-{seq:06d}"


def t0_ms(t0_ns: int, deslocamento_ns: int) -> str:
    """O instante 0 no relogio de parede, em ms, para o k6 (REQ-A08, passo 2)."""
    return f"{Decimal(t0_ns + deslocamento_ns) / 10**6:.3f}"


def resumir_relogio(deslocamentos_ns: list[int]) -> dict[str, float]:
    """Mediana, usada na conversao, e amplitude, que denuncia um salto (REQ-A08, passos 3 e 4)."""
    return {"deslocamentoNs": statistics.median_low(deslocamentos_ns),
            "amplitudeMs": (max(deslocamentos_ns) - min(deslocamentos_ns)) / 10**6}


def desalinhamento_ms(pagamentos: list[dict], requisicoes: list[dict]) -> float | None:
    """Diferenca entre os relogios de A e de B, pelas ida e volta mais rapidas do aquecimento (REQ-A08, passo 4).

    Recebe linhas de a_pagamentos e de b_requisicoes. None se nenhum pagamento do aquecimento teve resposta.
    """
    em_b = {r["id_pagamento"]: r for r in requisicoes if r["tipo"] == "PAGAMENTO"}
    pares = [(p, em_b[p["id_pagamento"]]) for p in pagamentos
             if p["fase"] == "aquecimento" and p["http"] > 0 and p["id_pagamento"] in em_b]
    if not pares:
        return None
    ida = min(int(b["entrada_thread_ns"]) - a["enviado_ns"] for a, b in pares)
    volta = min(a["recebido_ns"] - int(b["saida_ns"]) for a, b in pares)
    return (ida - volta) / 2 / 10**6


def resultado(http: int, error_code: int, espera_ms: float, desistencia_ms: float) -> str:
    """espera_ms = recebido - planejado (REQ-A06)."""
    if http > 0:
        return "RESPOSTA"
    if error_code == K6_PRAZO_ESGOTADO or espera_ms >= desistencia_ms:
        return "DESISTIU"
    return "ERRO_CONEXAO"


def _fase(ms: float, trechos: list[Trecho]) -> str:
    """O primeiro trecho e o aquecimento; os outros sao fase1, fase2..."""
    i = next(i for i, (inicio, fim, _) in enumerate(trechos) if inicio * 1000 <= ms < fim * 1000)
    return f"fase{i}" if i else "aquecimento"


def converter_saida(linhas: Iterable[str], lista: Lista, trechos: list[Trecho], prefixo_: str,
                    desistencia_ms: float, deslocamento_ns: int) -> tuple[list[dict], list[dict]]:
    """Linhas do k6 -> linhas de a_pagamentos e de a_consultas (SPEC 7.4), na ordem da lista."""
    pagamentos, consultas = [], []
    for linha in sorted(linhas, key=lambda l: int(l.split(",", 1)[0])):
        seq, tipo, planejado, enviado, recebido, http, erro, codigo, cobrado = linha.rstrip("\n").split(",")
        # Decimal: 1,8e18 ns nao cabe com exatidao em ponto flutuante.
        planejado_ns, enviado_ns, recebido_ns = (
            int(Decimal(ms) * 10**6) - deslocamento_ns for ms in (planejado, enviado, recebido))
        comuns = {
            "fase": _fase(lista[int(seq)][0], trechos),
            "planejado_ns": planejado_ns, "enviado_ns": enviado_ns, "recebido_ns": recebido_ns,
            "http": int(http)}
        r = resultado(int(http), int(erro), (recebido_ns - planejado_ns) / 10**6, desistencia_ms)
        if int(tipo) == PAGAMENTO:
            pagamentos.append({"id_pagamento": id_pagamento(prefixo_, int(seq)), **comuns,
                               "codigo": codigo, "cobrado": cobrado, "resultado": r})
        else:
            consultas.append({"seq": int(seq), **comuns, "resultado": r})
    return pagamentos, consultas


def gravar_csv(arquivo: Path, colunas: list[str], linhas: list[dict]) -> None:
    with gzip.open(arquivo, "wt", encoding="utf-8", newline="") as saida:
        escritor = csv.DictWriter(saida, colunas, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(linhas)
