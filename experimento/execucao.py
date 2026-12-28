"""Execucao de um teste. Por enquanto, so a partida do k6 e o relogio (SPEC 6); o resto entra na fase 6."""

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from experimento import chegadas, configuracao

ARQUIVO_CHEGADAS = "chegadas.json"
ARQUIVO_K6 = "k6.csv"  # o mesmo nome esta no comando do gerador, no compose.yml


def deslocamento_ns() -> int:
    """Quanto o relogio de parede esta a frente do monotonico (REQ-A08, passo 1)."""
    return time.time_ns() - time.monotonic_ns()


def iniciar_k6(config: dict[str, Any], pasta: Path, t0_ns: int, vus: int, prefixo: str, url_pagamento: str,
               url_consulta: str, projeto: str = "experimento") -> subprocess.Popen:
    """Parte o k6, que le chegadas.json de `pasta`, grava k6.csv nela e termina sozinho (REQ-A07)."""
    variaveis = {
        "CHEGADAS": f"/dados/{ARQUIVO_CHEGADAS}",
        "T0_MS": chegadas.t0_ms(t0_ns, deslocamento_ns()),
        "DESISTENCIA_MS": config["gerador"]["desistencia_ms"],
        "VUS": vus,
        "PREFIXO": prefixo,
        "URL_PAGAMENTO": url_pagamento,
        "URL_CONSULTA": url_consulta,
    }
    comando = ["docker", "compose", "-p", projeto, "run", "--rm", "--no-deps", "-T",
               "-v", f"{pasta.resolve()}:/dados"]
    for nome, valor in variaveis.items():
        comando += ["-e", f"{nome}={valor}"]
    return subprocess.Popen([*comando, "gerador"], cwd=configuracao.RAIZ,
                            env=os.environ | configuracao.variaveis_do_compose(config))
