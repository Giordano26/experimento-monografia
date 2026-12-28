"""Le o config.yml e o entrega a quem precisa. Nenhum outro modulo repete valores."""

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

RAIZ = Path(__file__).resolve().parent.parent


def carregar() -> dict[str, Any]:
    return yaml.safe_load((RAIZ / "config.yml").read_text(encoding="utf-8"))


def variaveis_do_compose(config: dict[str, Any], profiles: Sequence[str] = ()) -> dict[str, str]:
    """Variaveis que o compose.yml usa. Exemplo: RECURSOS_GATEWAY_CPUS=0-3. profiles: as tecnicas ligadas em B."""
    variaveis = {"VERSAO_SPEC": config["versao_spec"], "USUARIO": f"{os.getuid()}:{os.getgid()}"}
    for parte, limites in config["recursos"].items():
        for nome, valor in limites.items():
            variaveis[f"RECURSOS_{parte}_{nome}".upper()] = str(valor)
    for nome, valor in config["adquirente"].items():
        variaveis[f"ADQUIRENTE_{nome}".upper()] = str(valor)
    for nome, valor in config["gateway"].items():
        if isinstance(valor, dict):  # uma tecnica. Exemplo: GATEWAY_RETRY_TENTATIVAS=3
            for chave, v in valor.items():
                variaveis[f"GATEWAY_{nome}_{chave}".upper()] = str(v)
        else:
            variaveis[f"GATEWAY_{nome}".upper()] = str(valor)
    variaveis["GATEWAY_PROFILES"] = ",".join(profiles)
    return variaveis
