"""Preparo comum dos testes que usam conteineres."""

import subprocess
from collections.abc import Iterator

import pytest

from apoio import ETIQUETA, compose
from experimento import configuracao


def _conferir_portas(*portas: int) -> None:
    filtro = " or ".join(f"sport = :{porta}" for porta in portas)
    em_uso = subprocess.run(["ss", "-ltnH", filtro], capture_output=True, text=True, check=True).stdout
    assert not em_uso, "Portas do experimento em uso. Pare os conteineres dele antes dos testes."


def _gerar_imagem(modulo: str) -> None:
    # -am: os testes de B dependem de C, e o Maven precisa conhecer os dois
    subprocess.run(["mvn", "-q", "-DskipTests", "-pl", modulo, "-am", "package"], cwd=configuracao.RAIZ, check=True)
    compose("build", modulo, VERSAO_SPEC=ETIQUETA)


@pytest.fixture(scope="session")
def imagem_c() -> Iterator[None]:
    _conferir_portas(18081, 18083)
    _gerar_imagem("adquirente")
    yield
    compose("down", VERSAO_SPEC=ETIQUETA)


@pytest.fixture(scope="session")
def imagem_b(imagem_c: None) -> None:
    """B, com o banco; C e a limpeza vem de imagem_c."""
    _conferir_portas(15432, 18080, 18082)
    _gerar_imagem("gateway")
