"""Ajuda dos testes que usam conteineres. Nunca gera nem toca nas imagens do experimento (REQ-X05)."""

import os
import subprocess

from experimento import configuracao

PROJETO = "experimento-teste"


def compose(*argumentos: str, **variaveis: str) -> str:
    """Roda o docker compose em um projeto separado, para nao tocar no do experimento."""
    ambiente = os.environ | configuracao.variaveis_do_compose(configuracao.carregar()) | variaveis
    comando = ["docker", "compose", "-p", PROJETO, *argumentos]
    r = subprocess.run(comando, cwd=configuracao.RAIZ, env=ambiente, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout
