"""Decide a ordem dos 636 testes da campanha (SPEC 8.4). So calcula: nao roda nem grava nada."""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import product
from typing import Any

from experimento import configuracao

COLUNAS = "ordem,bateria,rodada,combinacao,cenario,reinicia"
BATERIAS = (1, 2, 3, 4)
RODADA_DIVIDIDA = 5  # um quarto por noite
COMPLEMENTAR = 0     # valor de `rodada` nas complementares (REQ-G02)

# Cada linha e a ordem dos grupos em uma noite. Cada grupo passa uma vez por quarto e segue cada outro uma vez.
QUADRADO = [[0, 1, 3, 2], [1, 2, 0, 3], [2, 3, 1, 0], [3, 0, 2, 1]]


@dataclass(frozen=True)
class Planejado:
    ordem: int
    bateria: int
    rodada: int
    combinacao: str
    cenario: str
    reinicia: bool

    @property
    def n(self) -> str:
        """O n das sementes (REQ-G05)."""
        return str(self.bateria if self.rodada == COMPLEMENTAR else self.rodada)

    @property
    def uso(self) -> str:
        return ("k" if self.rodada == COMPLEMENTAR else "r") + self.n

    @property
    def id(self) -> str:
        return configuracao.id_teste(self.uso, self.combinacao, self.cenario)


def gerar(config: dict[str, Any]) -> list[Planejado]:
    """O plano inteiro, na ordem em que roda. A mesma semente da sempre o mesmo plano (REQ-G01)."""
    semente, complementares = config["semente"], config["complementares"]
    grupos = _grupos()
    linhas = _ordenar(semente, "linhas", range(4))
    grupos_da_rodada_5 = _ordenar(semente, "r5", range(4))
    testes: list[Planejado] = []

    def acrescentar(bateria: int, rodada: int, uso: str, combinacao: str, cenarios: Iterable[str]) -> None:
        for posicao, cenario in enumerate(_ordenar(semente, f"{uso}|{combinacao}", cenarios)):
            testes.append(Planejado(len(testes) + 1, bateria, rodada, combinacao, cenario, reinicia=posicao == 0))

    for b in BATERIAS:
        for g in QUADRADO[linhas[b - 1]]:
            for c in _ordenar(semente, f"r{b}|g{g}", grupos[g]):
                acrescentar(b, b, f"r{b}", c, configuracao.CENARIOS_DA_MATRIZ)
        for c in _ordenar(semente, "r5", grupos[grupos_da_rodada_5[b - 1]]):
            acrescentar(b, RODADA_DIVIDIDA, "r5", c, configuracao.CENARIOS_DA_MATRIZ)
        for c in _ordenar(semente, f"k{b}", complementares):
            acrescentar(b, COMPLEMENTAR, f"k{b}", c, complementares[c]["cenarios"])
    return testes


def para_csv(testes: Iterable[Planejado]) -> str:
    """O conteudo de plano.csv (REQ-G02)."""
    linhas = [f"{t.ordem},{t.bateria},{t.rodada},{t.combinacao},{t.cenario},{int(t.reinicia)}" for t in testes]
    return "\n".join([COLUNAS, *linhas]) + "\n"


def _ordenar(semente: int, rotulo: str, itens: Iterable[Any]) -> list[Any]:
    """Embaralha pela ordem do SHA-256, que nao muda entre versoes do Python."""
    return sorted(itens, key=lambda item: hashlib.sha256(f"{semente}|{rotulo}|{item}".encode()).hexdigest())


def _grupos() -> list[list[str]]:
    """As 16 combinacoes em 4 grupos. Em cada um, cada tecnica esta ligada em 2 das 4."""
    grupos: list[list[str]] = [[], [], [], []]
    for a, b, c, r in product((0, 1), repeat=4):
        nome = "+".join(sigla for sigla, ligada in zip(configuracao.TECNICAS, (a, b, c, r)) if ligada)
        grupos[2 * (a ^ b ^ r) + (b ^ c ^ r)].append(nome or "base")
    return grupos
