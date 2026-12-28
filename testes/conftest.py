"""Preparo comum dos testes que usam conteineres."""

import subprocess
from collections.abc import Iterator

import pytest

from apoio import ETIQUETA, compose
from experimento import configuracao


@pytest.fixture(scope="session")
def imagem_c() -> Iterator[None]:
    em_uso = subprocess.run(["ss", "-ltnH", "sport = :18081 or sport = :18083"],
                            capture_output=True, text=True, check=True).stdout
    assert not em_uso, "Portas de C em uso. Pare os conteineres do experimento antes dos testes."
    subprocess.run(["mvn", "-q", "-DskipTests", "-pl", "adquirente", "package"], cwd=configuracao.RAIZ, check=True)
    compose("build", "adquirente", VERSAO_SPEC=ETIQUETA)
    yield
    compose("down", VERSAO_SPEC=ETIQUETA)
