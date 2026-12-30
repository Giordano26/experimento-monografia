"""Que combinacao serve em cada cenario, e qual se recomenda por situacao e por origem (SPEC 9.8)."""

import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

from analise.medidas import Avaliacao, Medidas, avaliar, dif
from experimento import configuracao, criterios

COMBINACOES = ["base", *("+".join(c) for n in range(1, 5) for c in combinations(configuracao.TECNICAS, n))]
CENARIOS = configuracao.CENARIOS_DA_MATRIZ
ORIGENS = {"entrada": ("SA1", "SA2"), "saída": ("SC1", "SC2", "SC3", "SC4"), "desconhecida": tuple(CENARIOS)}
COM_RECUPERACAO = ("SA2", "SC1")
NAO_CLASSIFICADA = "não classificada"


@dataclass(frozen=True)
class NoCenario:
    """Uma combinacao em um cenario, nas rodadas em que as 16 tem teste valido."""
    y: float
    arrependimento: float
    serve: bool
    r: float
    consultas: float
    recuperacao_s: float | None  # mediana; infinito: nao voltou; None: o cenario nao tem volta


Comparacao = Mapping[str, NoCenario]


def comparar(medidas: Medidas, cenario: str, delta: float) -> Comparacao:
    y = medidas.medias("y", cenario, COMBINACOES)
    r = medidas.medias("r", cenario, COMBINACOES)
    consultas = medidas.medias("consultas_no_prazo", cenario, COMBINACOES)
    voltas = medidas.recuperacoes(cenario, COMBINACOES) if cenario in COM_RECUPERACAO else {}
    melhor = max(y.values())
    return {c: NoCenario(y[c], dif(melhor, y[c]), dif(melhor, y[c]) <= delta, r[c], consultas[c],
                         statistics.median(voltas[c]) if voltas else None) for c in COMBINACOES}


def servem(medidas: Medidas, cenario: str, delta: float) -> frozenset[str]:
    return frozenset(c for c, valor in comparar(medidas, cenario, delta).items() if valor.serve)


# --- a escolha ---

def escolher(comparacoes: Mapping[str, Comparacao], cenarios: Sequence[str], exige_s0: bool) -> tuple[str, ...]:
    """Mais cenarios em que serve; menos tecnicas; desempates. Mais de uma: empataram em tudo."""
    onde = {c: frozenset(s for s in cenarios if comparacoes[s][c].serve)
            for c in COMBINACOES if not exige_s0 or comparacoes["S0"][c].serve}
    cobertura = max(map(len, onde.values()))
    if cobertura == 0:
        return ()
    restam = _menores([c for c in onde if len(onde[c]) == cobertura], _quantas_tecnicas, 0)
    if len({onde[c] for c in restam}) > 1:
        return tuple(restam)  # os piores valores viriam de cenarios diferentes: nao ha comparacao justa
    em = [comparacoes[s] for s in cenarios if s in onde[restam[0]]]
    restam = _menores(restam, lambda c: max(v[c].r for v in em), criterios.RECOMENDACAO_EMPATE)
    restam = _menores(restam, lambda c: -min(v[c].consultas for v in em), criterios.RECOMENDACAO_EMPATE)
    com_volta = [v for v in em if v["base"].recuperacao_s is not None]
    if com_volta:
        restam = _menores(restam, lambda c: max(v[c].recuperacao_s for v in com_volta),
                          criterios.RECOMENDACAO_EMPATE_S)
    return tuple(restam)


def _quantas_tecnicas(combinacao: str) -> int:
    return 0 if combinacao == "base" else combinacao.count("+") + 1


def _menores(candidatas: list[str], medida: Callable[[str], float], empate: float) -> list[str]:
    """As que ficam a no maximo `empate` da menor."""
    melhor = min(map(medida, candidatas))
    return [c for c in candidatas if medida(c) == melhor or dif(medida(c), melhor) <= empate]


# --- o que vai para os CSVs ---

def combinacoes(medidas: Medidas, delta: float) -> list[dict[str, Any]]:
    """As 16 em cada cenario. Cenario com menos de 3 rodadas comuns fica de fora."""
    saida = []
    for cenario in CENARIOS:
        rodadas = medidas.comuns(cenario, COMBINACOES)
        if len(rodadas) < criterios.RODADAS_MIN:
            continue
        ys = medidas.valores("y", cenario, COMBINACOES)
        voltas = medidas.recuperacoes(cenario, COMBINACOES) if cenario in COM_RECUPERACAO else {}
        comparacao = comparar(medidas, cenario, delta)
        for c, v in comparacao.items():
            saida.append({
                "cenario": cenario, "combinacao": c, "n": len(rodadas), "rodadas": " ".join(map(str, rodadas)),
                "y_media": v.y, "y_min": min(ys[c]), "y_max": max(ys[c]), "arrependimento": v.arrependimento,
                "serve": _sim(v.serve), "abaixo_da_base": _sim(dif(v.y, comparacao["base"].y) < -delta),
                "r": v.r, "consultas_no_prazo": v.consultas,
                "recuperacao_s": "não voltou" if v.recuperacao_s == math.inf else v.recuperacao_s,
                "voltou": f"{sum(map(math.isfinite, voltas[c]))} de {len(voltas[c])}" if voltas else ""})
    return saida


def recomendacoes(medidas: Medidas, delta: float) -> list[dict[str, Any]]:
    """Os passos 1 a 5 de REQ-N13. Uma linha por combinacao recomendada."""
    origem_de = {s: origem for origem in ("entrada", "saída") for s in ORIGENS[origem]}
    saida = []
    for s in CENARIOS:
        saida += _recomendar(medidas, delta, origem_de.get(s, "nenhuma"), s, (s,), exige_s0=False)
    for origem, cenarios in ORIGENS.items():
        saida += _recomendar(medidas, delta, origem, origem, cenarios, exige_s0=True)
    return saida


def _recomendar(medidas: Medidas, delta: float, origem: str, situacao: str, cenarios: Sequence[str],
                exige_s0: bool) -> list[dict[str, Any]]:
    usados = [s for s in CENARIOS if s in cenarios or (exige_s0 and s == "S0")]

    def conta(m: Medidas) -> tuple[str, ...]:
        return escolher({s: comparar(m, s, delta) for s in usados}, cenarios, exige_s0)

    avaliacao = avaliar(medidas, conta)
    comum = {"origem": origem, "situacao": situacao,
             "n": min(len(medidas.comuns(s, COMBINACOES)) for s in usados), "delta": delta}
    if not avaliacao.com_todas:
        motivo = NAO_CLASSIFICADA if avaliacao.com_todas is None else "nenhuma"
        return [_linha(comum, motivo, avaliacao)]
    comparacoes = {s: comparar(medidas, s, delta) for s in cenarios}
    base = _maior_arrependimento(comparacoes, "base")
    saida = []
    for c in avaliacao.com_todas:
        excecoes = [s for s in cenarios if not comparacoes[s][c].serve]
        cobertura = f"{len(cenarios) - len(excecoes)} de {len(cenarios)}"
        maior = _maior_arrependimento(comparacoes, c)
        saida.append(_linha(comum, c, avaliacao, serve_em=cobertura,
                            texto=_texto(c, situacao in ORIGENS, cobertura, excecoes, comparacoes),
                            maior_arrependimento=maior[0], cenario_do_maior=maior[1],
                            maior_arrependimento_base=base[0], cenario_do_maior_base=base[1]))
    return saida


def _linha(comum: dict[str, Any], recomendada: str, avaliacao: Avaliacao, **medido: Any) -> dict[str, Any]:
    colunas = ("serve_em", "texto", "maior_arrependimento", "cenario_do_maior", "maior_arrependimento_base",
               "cenario_do_maior_base")
    confianca = "" if avaliacao.com_todas is None else "alta" if avaliacao.estavel else "inconclusiva"
    return comum | {"recomendada": recomendada} | {c: medido.get(c) for c in colunas} | {
        "confianca": confianca, "alternativas": avaliacao.texto(lambda nomes: " ou ".join(nomes) or "nenhuma")}


def _texto(combinacao: str, e_origem: bool, cobertura: str, excecoes: Iterable[str],
           comparacoes: Mapping[str, Comparacao]) -> str:
    """A excecao vai sempre na mesma linha."""
    perdas = [f"em {s}, onde perde {comparacoes[s][combinacao].arrependimento:.2f}".replace(".", ",")
              for s in excecoes]
    if perdas:
        return f"{combinacao}: serve em {cobertura}; exceto {', e '.join(perdas)}"
    return f"{combinacao}: recomendada para a {'origem' if e_origem else 'situação'}"


def _maior_arrependimento(comparacoes: Mapping[str, Comparacao], combinacao: str) -> tuple[float, str]:
    cenario = max(comparacoes, key=lambda s: comparacoes[s][combinacao].arrependimento)
    return comparacoes[cenario][combinacao].arrependimento, cenario


def _sim(valor: bool) -> str:
    return "sim" if valor else "não"
