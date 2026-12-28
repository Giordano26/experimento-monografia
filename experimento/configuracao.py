"""Le o config.yml e o entrega a quem precisa. Nenhum outro modulo repete valores."""

import os
from pathlib import Path
from typing import Any

import yaml

RAIZ = Path(__file__).resolve().parent.parent


def carregar() -> dict[str, Any]:
    return yaml.safe_load((RAIZ / "config.yml").read_text(encoding="utf-8"))


def variaveis_do_compose(config: dict[str, Any]) -> dict[str, str]:
    """Variaveis que o compose.yml usa. Exemplo: RECURSOS_GATEWAY_CPUS=0-3."""
    variaveis = {"VERSAO_SPEC": config["versao_spec"], "USUARIO": f"{os.getuid()}:{os.getgid()}"}
    for parte, limites in config["recursos"].items():
        for nome, valor in limites.items():
            variaveis[f"RECURSOS_{parte}_{nome}".upper()] = str(valor)
    for nome, valor in config["adquirente"].items():
        variaveis[f"ADQUIRENTE_{nome}".upper()] = str(valor)
    for nome, valor in config["gateway"].items():
        if not isinstance(valor, dict):  # os grupos sao as tecnicas, que entram na fase 4
            variaveis[f"GATEWAY_{nome}".upper()] = str(valor)
    return variaveis
