"""A tabela de medidas da campanha, e as contas comuns a toda comparacao (SPEC 9.6)."""

import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import pandas as pd

from analise import metricas
from experimento import criterios, plano
from experimento.campanha import Tentativa
from experimento.progresso import Painel

Medir = Callable[[Tentativa, dict[str, Any]], dict[str, Any]]


def medir_do_disco(tentativa: Tentativa, config: dict[str, Any]) -> dict[str, Any]:
    return metricas.calcular(metricas.ler_teste(tentativa.pasta), tentativa.manifesto, config)


def valida(tentativas: Iterable[Tentativa]) -> Tentativa | None:
    return next((t for t in tentativas if t.valida), None)


def carregar(lidas: Mapping[str, Sequence[Tentativa]], config: dict[str, Any],
             medir: Medir = medir_do_disco, painel: Painel | None = None) -> pd.DataFrame:
    """Uma linha por teste valido, na ordem do plano. A complementar leva a rodada daquela noite (REQ-N08)."""
    linhas = []
    for t in (painel or Painel()).cada("medidas de cada teste", plano.gerar(config)):
        if feita := valida(lidas[t.id]):
            m = feita.manifesto
            linhas.append({"teste": t.id, "bateria": t.bateria, "rodada": t.rodada or t.bateria,
                           "combinacao": t.combinacao, "cenario": t.cenario, "tentativa": feita.numero,
                           "posicao": m["posicaoNaCombinacao"],
                           "anterior": "B recriado" if m["reiniciouB"] else m["testeAnterior"].rpartition(".")[2]}
                          | medir(feita, config))
    return pd.DataFrame(linhas)


def dif(a: float, b: float) -> float:
    """a - b em 6 casas: o ponto flutuante nao decide empate (REQ-N02)."""
    return round(a - b, 6)


class PoucasRodadas(Exception):
    """Sobraram menos de 3 rodadas em uma comparacao (REQ-N06)."""


class Medidas:
    """Os valores por cenario, combinacao e rodada. Toda comparacao usa as mesmas rodadas dos dois lados."""

    def __init__(self, tabela: pd.DataFrame) -> None:
        self._linhas: dict[tuple[str, str], dict[int, dict[str, Any]]] = {}
        for linha in tabela.to_dict("records"):
            self._linhas.setdefault((linha["cenario"], linha["combinacao"]), {})[linha["rodada"]] = linha
        self._so = frozenset(tabela["rodada"])
        self._sem: int | None = None
        self.menor_n = len(self._so)  # da comparacao com menos rodadas ja feita com este objeto

    @property
    def todas_as_rodadas(self) -> list[int]:
        return sorted(self._so)

    def so(self, rodadas: Iterable[int]) -> "Medidas":
        return self._copia(self._so & frozenset(rodadas), self._sem)

    def sem(self, rodada: int) -> "Medidas":
        """Para ver se a conclusao depende de uma rodada (REQ-N05). O minimo de 3 conta antes de retirar."""
        return self._copia(self._so, rodada)

    def _copia(self, so: frozenset[int], sem: int | None) -> "Medidas":
        nova = object.__new__(Medidas)
        nova._linhas, nova._so, nova._sem, nova.menor_n = self._linhas, so, sem, len(so)
        return nova

    def comuns(self, cenario: str, combinacoes: Sequence[str]) -> list[int]:
        """As rodadas em que todas as combinacoes tem teste valido."""
        presentes = [self._linhas.get((cenario, c), {}).keys() for c in combinacoes]
        return sorted(self._so.intersection(*presentes))

    def valores(self, metrica: str, cenario: str, combinacoes: Sequence[str]) -> dict[str, list[float]]:
        """Os valores de cada combinacao, rodada a rodada, na mesma ordem para todas."""
        comuns = self.comuns(cenario, combinacoes)
        self.menor_n = min(self.menor_n, len(comuns))
        if len(comuns) < criterios.RODADAS_MIN:
            raise PoucasRodadas(f"{cenario}: {', '.join(combinacoes)}")
        return {c: [self._linhas[cenario, c][r][metrica] for r in comuns if r != self._sem] for c in combinacoes}

    def medias(self, metrica: str, cenario: str, combinacoes: Sequence[str]) -> dict[str, float]:
        return {c: statistics.fmean(v) for c, v in self.valores(metrica, cenario, combinacoes).items()}

    def resumo(self, metrica: str, cenario: str, combinacoes: Sequence[str]) -> list[dict[str, Any]]:
        """Media, minimo e maximo de cada combinacao, nas rodadas comuns. Vazio se forem menos de 3."""
        rodadas = self.comuns(cenario, combinacoes)
        if len(rodadas) < criterios.RODADAS_MIN:
            return []
        valores = self.valores(metrica, cenario, combinacoes)
        return [{"cenario": cenario, "combinacao": c, "n": len(rodadas), "rodadas": " ".join(map(str, rodadas)),
                 "media": statistics.fmean(v), "min": min(v), "max": max(v)} for c, v in valores.items()]

    def recuperacoes(self, cenario: str, combinacoes: Sequence[str]) -> dict[str, list[float]]:
        """"Nao voltou" vira infinito so para comparar. Nunca entra em media (SPEC 9.2)."""
        valores = self.valores("tempo_de_recuperacao_s", cenario, combinacoes)
        return {c: [float("inf") if pd.isna(v) else v for v in vs] for c, vs in valores.items()}


@dataclass(frozen=True)
class Avaliacao:
    com_todas: Any                 # None: menos de 3 rodadas
    alternativas: dict[int, Any]   # rodada retirada -> resultado, so onde ele muda

    @property
    def estavel(self) -> bool:
        return not self.alternativas

    def texto(self, escrever: Callable[[Any], str] = str) -> str:
        """Exemplo: "sem a rodada 2: neutras"."""
        dividida = {plano.RODADA_DIVIDIDA: " (dividida entre noites)"}
        return "; ".join(f"sem a rodada {r}{dividida.get(r, '')}: {escrever(valor)}"
                         for r, valor in self.alternativas.items())


def avaliar(medidas: Medidas, conta: Callable[[Medidas], Any]) -> Avaliacao:
    """O resultado com todas as rodadas, e o que muda ao retirar cada uma (REQ-N05)."""
    try:
        com_todas = conta(medidas)
    except PoucasRodadas:
        return Avaliacao(None, {})
    sem = {r: conta(medidas.sem(r)) for r in medidas.todas_as_rodadas}
    return Avaliacao(com_todas, {r: valor for r, valor in sem.items() if valor != com_todas})
