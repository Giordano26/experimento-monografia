"""Confirma, refuta ou deixa inconclusiva cada hipotese (SPEC 9.7). O texto delas vem de docs/hipoteses.md."""

import statistics
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from analise import classificacao, recomendacao
from analise.classificacao import SC4_COM_50, Classe, Linha
from analise.medidas import Medidas, PoucasRodadas, dif
from analise.medidas import avaliar as avaliar_rodadas
from experimento import configuracao, criterios
from experimento.plano import BATERIAS

ARQUIVO = configuracao.RAIZ / "docs" / "hipoteses.md"
CONFIRMADA, REFUTADA = "confirmada", "refutada"
EM_PARTE = "confirmada em parte"  # so H12
INCONCLUSIVA, NAO_AVALIADA = "inconclusiva", "não avaliada"


@dataclass(frozen=True)
class Condicao:
    texto: str  # o que se mediu e o que se esperava
    vale: bool


@dataclass(frozen=True)
class Contexto:
    m: Medidas
    delta: float
    x: float
    config: dict[str, Any]

    def media(self, metrica: str, combinacao: str, cenario: str) -> float:
        return self.m.medias(metrica, cenario, [combinacao])[combinacao]

    def diferenca(self, a: str, b: str, cenario: str, metrica: str = "y") -> float:
        """a - b, nas rodadas que as duas tem (REQ-N06)."""
        medias = self.m.medias(metrica, cenario, [a, b])
        return dif(medias[a], medias[b])


def _acima(nome: str, valor: float, limite: float) -> Condicao:
    return Condicao(f"{nome} = {_n(valor)} (esperado > {_n(limite)})", dif(valor, limite) > 0)


def _abaixo(nome: str, valor: float, limite: float) -> Condicao:
    return Condicao(f"{nome} = {_n(valor)} (esperado < {_n(limite)})", dif(valor, limite) < 0)


def _no_minimo(nome: str, valor: float, limite: float) -> Condicao:
    return Condicao(f"{nome} = {_n(valor)} (esperado >= {_n(limite)})", dif(valor, limite) >= 0)


def _no_maximo(nome: str, valor: float, limite: float) -> Condicao:
    return Condicao(f"{nome} = {_n(valor)} (esperado <= {_n(limite)})", valor <= limite or dif(valor, limite) <= 0)


def _n(valor: float) -> str:
    return "não voltou" if valor == float("inf") else f"{valor:.3f}".replace(".", ",")


# --- as condicoes, uma funcao por hipotese ---

def _h0(c: Contexto) -> list[Condicao]:
    def cheio(s: str) -> tuple[str, float]:
        return f"pool cheio, base em {s}", c.media("pool_cheio", "base", s)
    return [*(_no_minimo(*cheio(s), criterios.H0_POOL_CHEIO_MIN) for s in ("SA1", "SC1")),
            *(_no_maximo(*cheio(s), criterios.H0_POOL_CHEIO_MAX_SEM_FALHA) for s in ("S0", "SC2"))]


def _h1(c: Contexto) -> list[Condicao]:
    cenarios, em_c = c.config["cenarios"], c.config["adquirente"]
    teto_sa1 = 1 / cenarios["SA1"]["fases"][0][2]
    capacidade_sc1 = em_c["vagas"] / (cenarios["SC1"]["c"]["media_ms"] / 1000)
    teto_sc1 = capacidade_sc1 / (cenarios["SC1"]["fases"][0][2] * c.x)
    return [_abaixo(f"y, base em {s}", c.media("y", "base", s), teto - c.delta)
            for s, teto in (("SA1", teto_sa1), ("SC1", teto_sc1))]


def _h2(c: Contexto) -> list[Condicao]:
    return [_classe(c, Linha(s), "adm", "blk", Classe.REDUNDANTES) for s in ("SA1", "SA2", "SC1")]


def _h3(c: Contexto) -> list[Condicao]:
    condicoes = []
    for s in ("SA1", "SC1"):
        condicoes += [
            _no_minimo(f"consultas no prazo, blk em {s}", c.media("consultas_no_prazo", "blk", s),
                       criterios.H3_CONSULTAS_MIN),
            _abaixo(f"consultas no prazo, adm - blk em {s}", c.diferenca("adm", "blk", s, "consultas_no_prazo"),
                    -criterios.H3_DIFERENCA)]
        if len(c.m.comuns(s, ["cb"])) >= criterios.RODADAS_MIN:  # acompanha, sem entrar na regra
            cb = c.media("consultas_no_prazo", "cb", s)
            condicoes.append(Condicao(f"consultas no prazo, cb em {s} = {_n(cb)} (fora da regra)", True))
    return condicoes


def _h4(c: Contexto) -> list[Condicao]:
    return [_abaixo(f"efeito de {t} em SC2", c.diferenca(t, "base", "SC2"), -c.delta) for t in ("adm", "blk")]


def _h5(c: Contexto) -> list[Condicao]:
    return [_acima("efeito de rt em SC3", c.diferenca("rt", "base", "SC3"), c.delta),
            _no_maximo("|efeito de cb| em SC3", abs(c.diferenca("cb", "base", "SC3")), c.delta)]


def _h6(c: Contexto) -> list[Condicao]:
    return [_abaixo("efeito de rt em SC4", c.diferenca("rt", "base", "SC4"), -c.delta),
            *(_classe(c, Linha("SC4"), t, "rt", Classe.COMPLEMENTARES) for t in ("adm", "blk"))]


def _h7(c: Contexto) -> list[Condicao]:
    conjunto, sem_cb = Linha("SC4").nome(*classificacao.TECNICAS), "adm+blk+rt"
    com_50 = SC4_COM_50.nome(*classificacao.TECNICAS)
    limiares = [linha.limiar_pct(c.config) for linha in (Linha("SC4"), SC4_COM_50)]
    return [_abaixo(f"contribuição de cb em SC4, limiar {limiares[0]}%",
                    c.diferenca(conjunto, sem_cb, "SC4"), -c.delta),
            _no_maximo(f"|contribuição de cb| em SC4, limiar {limiares[1]}%",
                       abs(c.diferenca(com_50, sem_cb, "SC4")), c.delta)]


def _h8(c: Contexto) -> list[Condicao]:
    return [_acima(f"r, base - {t} em {s}", c.diferenca("base", t, s, "r"), criterios.H8_REDUCAO_DE_R)
            for s in ("SA1", "SC1") for t in ("adm", "blk")]


def _h9(c: Contexto) -> list[Condicao]:
    def tempos(combinacao: str) -> list[float]:
        return c.m.recuperacoes("SC1", [combinacao])[combinacao]
    voltas = sum(t != float("inf") for t in tempos("base"))
    limites = {"adm": criterios.H9_LIMITADOR_S, "blk": criterios.H9_LIMITADOR_S, "cb": criterios.H9_CIRCUITO_S}
    return [Condicao(f"rodadas em que a base volta em SC1 = {voltas} (esperado <= {criterios.H9_VOLTAS_DA_BASE_MAX})",
                     voltas <= criterios.H9_VOLTAS_DA_BASE_MAX),
            *(_no_maximo(f"volta de {t} em SC1, mediana em s", statistics.median(tempos(t)), limite)
              for t, limite in limites.items())]


def _h10(c: Contexto) -> list[Condicao]:
    condicoes = []
    for adm in ("adm@60", "adm@80"):
        condicoes += [_acima(f"y, adm - {adm} em SC1", c.diferenca("adm", adm, "SC1"), c.delta),
                      _no_maximo(f"|y, {adm}+blk - blk| em SC1", abs(c.diferenca(f"{adm}+blk", "blk", "SC1")), c.delta)]
    return condicoes


def _h11(c: Contexto) -> list[Condicao]:
    em_todos = frozenset.intersection(*(recomendacao.servem(c.m, s, c.delta) for s in recomendacao.CENARIOS))
    return [Condicao(f"servem nos 7 cenários: {_lista(em_todos)} (esperado: nenhuma)", not em_todos)]


def _h12(c: Contexto) -> list[Condicao]:
    sa1, sc1, sc2 = (recomendacao.servem(c.m, s, c.delta) for s in ("SA1", "SC1", "SC2"))
    return [Condicao(f"(a) servem só em SA1 ou só em SC1: {_lista(sa1 ^ sc1)} (esperado: nenhuma)", sa1 == sc1),
            Condicao(f"(b) servem em SC1 e em SC2: {_lista(sc1 & sc2)} (esperado: nenhuma)", not sc1 & sc2)]


def _classe(c: Contexto, linha: Linha, i: str, j: str, esperada: Classe) -> Condicao:
    medida = classificacao.classe_do_par(c.m, linha, i, j, c.delta)
    return Condicao(f"{i}+{j} em {linha.cenario} = {medida} (esperado: {esperada})", medida is esperada)


def _lista(combinacoes: frozenset[str]) -> str:
    return ", ".join(c for c in recomendacao.COMBINACOES if c in combinacoes) or "nenhuma"


REGRAS: dict[str, Callable[[Contexto], list[Condicao]]] = {
    "H0": _h0, "H1": _h1, "H2": _h2, "H3": _h3, "H4": _h4, "H5": _h5, "H6": _h6, "H7": _h7, "H8": _h8, "H9": _h9,
    "H10": _h10, "H11": _h11, "H12": _h12}
SO_RODADAS_1_A_4 = ("H7",)


# --- o veredito ---

def _veredito(id_: str, condicoes: list[Condicao]) -> str:
    if all(c.vale for c in condicoes):
        return CONFIRMADA
    if id_ == "H12" and condicoes[1].vale:
        return EM_PARTE
    return REFUTADA


def avaliar(medidas: Medidas, delta: float, x: float, config: dict[str, Any]) -> list[dict[str, Any]]:
    """A linha de cada hipotese: o que se previu, o que se mediu e o veredito."""
    saida = []
    for texto in ler(ARQUIVO):
        id_ = texto["id"]
        usadas = medidas.so(BATERIAS if id_ in SO_RODADAS_1_A_4 else medidas.todas_as_rodadas)

        def condicoes(m: Medidas) -> list[Condicao]:
            return REGRAS[id_](Contexto(m, delta, x, config))

        try:
            medido = "; ".join(c.texto for c in condicoes(usadas))
        except PoucasRodadas as erro:
            medido = f"menos de {criterios.RODADAS_MIN} rodadas em {erro}"
        avaliacao = avaliar_rodadas(usadas, lambda m: _veredito(id_, condicoes(m)))
        veredito = NAO_AVALIADA if avaliacao.com_todas is None else (
            avaliacao.com_todas if avaliacao.estavel else INCONCLUSIVA)
        saida.append(texto | {"medido": medido, "n": usadas.menor_n, "veredito": veredito,
                              "veredito_com_todas": avaliacao.com_todas, "alternativas": avaliacao.texto()})
    return saida


def ler(arquivo: Path) -> list[dict[str, str]]:
    """ID, hipotese e previsao, da tabela registrada antes dos dados (REQ-H01)."""
    linhas = [[celula.strip() for celula in linha.strip().strip("|").split("|")]
              for linha in arquivo.read_text(encoding="utf-8").splitlines() if linha.startswith("| H")]
    lidas = [{"id": celulas[0], "hipotese": celulas[1], "previsao": celulas[2]} for celulas in linhas]
    diferentes = {h["id"] for h in lidas} ^ REGRAS.keys()
    if diferentes:
        raise ValueError(f"{arquivo.name} e as regras da analise nao tem as mesmas hipoteses: "
                         f"{', '.join(sorted(diferentes))}")
    return lidas
