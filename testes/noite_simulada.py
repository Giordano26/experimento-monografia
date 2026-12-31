"""Uma noite de ./exp bateria, com tudo simulado e dois testes por bateria."""

import copy
import signal
from pathlib import Path

import pytest

import campanha_pronta
from bateria_simulada import CONFIG, PLANO, Executor
from campanha_pronta import PROJETO, REFERENCIAS
from experimento import noite, status
from experimento.maquina import Item

RODAR = lambda _: "rodar"  # noqa: E731


@pytest.fixture
def pasta(tmp_path: Path) -> Path:
    return tmp_path / "final"


@pytest.fixture
def config(tmp_path: Path) -> dict:
    return copy.deepcopy(CONFIG) | {"backup": {"destino": str(tmp_path / "windows")}}


@pytest.fixture(autouse=True)
def plano_curto(monkeypatch):
    """Dois testes por bateria: o que se prova aqui nao depende do tamanho dela."""
    curto = [t for b in (1, 2, 3, 4) for t in [t for t in PLANO if t.bateria == b][:2]]
    monkeypatch.setattr(noite.plano, "gerar", lambda config: curto)
    monkeypatch.setattr(campanha_pronta, "PLANO", curto)
    return curto


class Noite:
    def __init__(self, pasta: Path, config: dict) -> None:
        self.pasta, self.config = pasta, config
        self.projeto = PROJETO
        self.derrubadas = 0
        self.maquina = [Item("Energia", "na tomada", "na tomada", True)]
        self.medidas = REFERENCIAS | {"y": 1.0}
        self.referencias = Executor()  # os testes da conferencia, separados dos da bateria

    def rodar(self, qual=1, executar=None, limite_horas=None, ler=RODAR, painel=None):
        def derrubar() -> None:
            self.derrubadas += 1

        do_plano = executar or Executor()

        def separar(teste, pasta) -> None:
            (self.referencias if teste.n == "ref" else do_plano)(teste, pasta)
        return noite.rodar(self.config, self.pasta, qual, limite_horas, lambda: self.projeto, ler,
                           separar, derrubar, lambda: self.maquina, lambda *_: self.medidas, painel)

    def status(self) -> str:
        return status.texto(self.config, self.pasta, lambda: self.projeto)


@pytest.fixture
def pronta(pasta, config) -> Noite:
    campanha_pronta.liberada(pasta, config)
    return Noite(pasta, config)


def no_teste(ordem_na_chamada: int, fazer):
    """Executor que faz algo no meio do n-esimo teste da chamada."""
    executor = Executor()

    def executar(teste, pasta):
        if len(executor.testes) + 1 == ordem_na_chamada:
            fazer()
        executor(teste, pasta)
    executar.testes = executor.testes
    return executar


def ctrl_c() -> None:
    signal.raise_signal(signal.SIGINT)


def proximo(texto: str) -> str:
    return texto.split("Proximo passo:")[1]
