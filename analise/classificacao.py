"""Efeito de cada tecnica, classe dos pares e contribuicao no conjunto (SPEC 9.4 a 9.6)."""

import statistics
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations
from typing import Any

from analise.medidas import Avaliacao, Medidas, avaliar, dif
from experimento import configuracao
from experimento.plano import BATERIAS

TECNICAS = tuple(configuracao.TECNICAS)
PARES = tuple(combinations(TECNICAS, 2))
INCONCLUSIVO = "inconclusivo"
NAO_CLASSIFICADO = "não classificado"


class Efeito(StrEnum):
    AJUDA = "ajuda"
    PREJUDICA = "prejudica"
    INDIFERENTE = "indiferente"


class Classe(StrEnum):
    COMPLEMENTARES = "complementares"
    CONFLITO = "conflito"
    PREJUIZO = "prejuízo"
    COMPENSACAO = "compensação"
    REDUNDANTES = "redundantes"
    DOMINANCIA = "dominância"
    NEUTRAS = "neutras"


class Contribuicao(StrEnum):
    ACRESCENTA = "acrescenta"
    RETIRA = "retira"
    INDIFERENTE = "indiferente"


# --- as regras ---

def efeito(y0: float, y: float, delta: float) -> Efeito:
    d = dif(y, y0)
    return Efeito.AJUDA if d > delta else Efeito.PREJUDICA if d < -delta else Efeito.INDIFERENTE


def classe(y0: float, yi: float, yj: float, yij: float, delta: float) -> Classe:
    """A primeira regra verdadeira da tabela 9.5. y0 e a base; yij, o par."""
    maior, menor = max(yi, yj), min(yi, yj)
    efeitos = {efeito(y0, yi, delta), efeito(y0, yj, delta)}
    if dif(yij, max(maior, y0)) > delta:
        return Classe.COMPLEMENTARES
    if (Efeito.AJUDA in efeitos and dif(yij, maior) < -delta) or dif(yij, menor) < -delta:
        return Classe.CONFLITO
    if dif(yij, y0) < -delta:
        return Classe.PREJUIZO
    if Efeito.PREJUDICA in efeitos:
        return Classe.COMPENSACAO
    if efeitos == {Efeito.AJUDA} and dif(maior, menor) <= delta:
        return Classe.REDUNDANTES
    if Efeito.AJUDA in efeitos:
        return Classe.DOMINANCIA
    return Classe.NEUTRAS


def contribuicao(y_conjunto: float, y_sem: float, delta: float) -> Contribuicao:
    c = dif(y_conjunto, y_sem)
    return Contribuicao.ACRESCENTA if c > delta else Contribuicao.RETIRA if c < -delta else Contribuicao.INDIFERENTE


# --- as linhas do mapa: os 7 cenarios, e SC4 outra vez com o limiar de 50% ---

@dataclass(frozen=True)
class Linha:
    cenario: str
    cb: str = "cb"  # "cb@50": o circuit breaker com o outro limiar

    def nome(self, *tecnicas: str) -> str:
        return "+".join(self.cb if t == "cb" else t for t in TECNICAS if t in tecnicas) or "base"

    def rodadas(self, medidas: Medidas) -> Medidas:
        """As complementares so existem nas rodadas 1 a 4: a linha inteira usa so elas (REQ-N08)."""
        return medidas if self.cb == "cb" else medidas.so(BATERIAS)

    def limiar_pct(self, config: dict[str, Any]) -> int:
        return configuracao.combinacao(config, self.cb)[1]["gateway"]["circuit_breaker"]["limiar_pct"]

    def limiar_e_erro(self, config: dict[str, Any]) -> str:
        """Vai junto de todo texto sobre o circuit breaker (REQ-N14)."""
        erro_pct = 100 * config["cenarios"][self.cenario].get("c", {}).get("erro", 0)
        if not erro_pct:
            return "sem erro injetado em C"
        return f"com limiar {'abaixo' if self.limiar_pct(config) < erro_pct else 'acima'} da taxa de erro"


SC4_COM_50 = Linha("SC4", "cb@50")
LINHAS = (*(Linha(c) for c in configuracao.CENARIOS_DA_MATRIZ), SC4_COM_50)


def classe_do_par(medidas: Medidas, linha: Linha, i: str, j: str, delta: float) -> Classe:
    nomes = [linha.nome(), linha.nome(i), linha.nome(j), linha.nome(i, j)]
    y = linha.rodadas(medidas).medias("y", linha.cenario, nomes)
    return classe(*(y[n] for n in nomes), delta)


# --- o que vai para os CSVs ---

def efeitos(medidas: Medidas, delta: float, config: dict[str, Any]) -> list[dict[str, Any]]:
    saida = []
    for linha in LINHAS:
        for tecnica in TECNICAS:
            nomes = [linha.nome(), linha.nome(tecnica)]

            def conta(m: Medidas) -> Efeito:
                y = m.medias("y", linha.cenario, nomes)
                return efeito(y[nomes[0]], y[nomes[1]], delta)

            comum, valores, avaliacao = _comparar(medidas, linha, nomes, conta, delta, config)
            saida.append(comum | {"tecnica": tecnica, "combinacao": nomes[1]}
                         | _resumo("y_base", valores and valores[nomes[0]])
                         | _resumo("y", valores and valores[nomes[1]], com_faixa=True)
                         | {"delta_y": valores and dif(*(statistics.fmean(valores[n]) for n in reversed(nomes)))}
                         | _veredito("efeito", avaliacao))
    return saida


def pares(medidas: Medidas, delta: float, config: dict[str, Any]) -> list[dict[str, Any]]:
    saida = []
    for linha in LINHAS:
        for i, j in PARES:
            nomes = [linha.nome(), linha.nome(i), linha.nome(j), linha.nome(i, j)]
            comum, valores, avaliacao = _comparar(
                medidas, linha, nomes, lambda m: classe_do_par(m, linha, i, j, delta), delta, config)
            medias = {coluna: _resumo(coluna, valores and valores[n])[coluna]
                      for coluna, n in zip(("y_base", "y_i", "y_j", "y_ij"), nomes)}
            contraste = valores and [yij - yi - yj + y0 for y0, yi, yj, yij in zip(*(valores[n] for n in nomes))]
            saida.append(comum | {"par": f"{i}+{j}", "combinacao": nomes[3]} | medias
                         | _resumo("contraste", contraste, com_faixa=True) | _veredito("classe", avaliacao))
    return saida


def contribuicoes(medidas: Medidas, delta: float, config: dict[str, Any]) -> list[dict[str, Any]]:
    """Com 50%, so a do circuit breaker: as outras pediriam conjuntos que nao foram medidos (SPEC 7.2)."""
    saida = []
    for linha in LINHAS:
        for tecnica in TECNICAS if linha != SC4_COM_50 else ("cb",):
            nomes = [linha.nome(*TECNICAS), linha.nome(*(t for t in TECNICAS if t != tecnica))]

            def conta(m: Medidas) -> Contribuicao:
                y = m.medias("y", linha.cenario, nomes)
                return contribuicao(y[nomes[0]], y[nomes[1]], delta)

            comum, valores, avaliacao = _comparar(medidas, linha, nomes, conta, delta, config)
            por_rodada = valores and [com - sem for com, sem in zip(*(valores[n] for n in nomes))]
            saida.append(comum | {"tecnica": tecnica, "combinacao_sem": nomes[1]}
                         | _resumo("y_conjunto", valores and valores[nomes[0]])
                         | _resumo("y_sem", valores and valores[nomes[1]])
                         | _resumo("c", por_rodada, com_faixa=True) | _veredito("contribuicao", avaliacao))
    return saida


def _comparar(medidas: Medidas, linha: Linha, nomes: list[str], conta: Any, delta: float,
              config: dict[str, Any]) -> tuple[dict[str, Any], dict[str, list[float]] | None, Avaliacao]:
    da_linha = linha.rodadas(medidas)
    avaliacao = avaliar(da_linha, conta)
    comuns = da_linha.comuns(linha.cenario, nomes)
    comum = {"cenario": linha.cenario, "limiar_cb_pct": linha.limiar_pct(config),
             "limiar_e_erro": linha.limiar_e_erro(config), "delta": delta,
             "n": len(comuns), "rodadas": " ".join(map(str, comuns))}
    valores = da_linha.valores("y", linha.cenario, nomes) if avaliacao.com_todas is not None else None
    return comum, valores, avaliacao


def _resumo(nome: str, valores: list[float] | None, com_faixa: bool = False) -> dict[str, float | None]:
    """A media e, se pedido, o minimo e o maximo (REQ-N04). Os pontos estao em medidas.csv."""
    contas = {"media": statistics.fmean, "min": min, "max": max}
    if not com_faixa:
        return {nome: valores and statistics.fmean(valores)}
    return {f"{nome}_{sufixo}": valores and conta(valores) for sufixo, conta in contas.items()}


def _veredito(nome: str, avaliacao: Avaliacao) -> dict[str, Any]:
    if avaliacao.com_todas is None:
        return {nome: NAO_CLASSIFICADO, f"{nome}_com_todas": None, "alternativas": ""}
    return {nome: str(avaliacao.com_todas) if avaliacao.estavel else INCONCLUSIVO,
            f"{nome}_com_todas": str(avaliacao.com_todas), "alternativas": avaliacao.texto()}
