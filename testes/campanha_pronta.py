"""Uma campanha preparada, e liberada se pedido, em pasta temporaria. Nada aqui le o git nem o Docker."""

import hashlib
import json
from pathlib import Path

from bateria_simulada import CONFIG, PLANO, REINICIO_S
from experimento import liberacao, plano
from experimento.campanha import Campanha
from experimento.liberacao import Projeto

PROJETO = Projeto(
    commit="a" * 40, sem_registro=(),
    sha256={nome: hashlib.sha256(nome.encode()).hexdigest() for nome in liberacao.ARQUIVOS_DA_MEDICAO},
    imagens={parte: f"sha256:{parte}" for parte in ("gateway", "adquirente", "gerador", "postgres")})

REFERENCIAS = {"latencia_p50_ms": 110.0, "vazao_util": 280.0}


def preparar(pasta: Path, completa: bool = True) -> Campanha:
    """Grava o que `./exp preparar` deixa e as travas leem."""
    campanha = Campanha(pasta, CONFIG["limites"]["max_refacoes"])
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "plano.csv").write_text(plano.para_csv(PLANO), encoding="utf-8")
    (pasta / "calibracao.json").write_text(json.dumps({
        "completa": completa, "x": 280, "commit": PROJETO.commit, "sha256": PROJETO.sha256,
        "referencias": REFERENCIAS, "imagens": PROJETO.imagens, "duracaoS": {"S0": 180.0, "reinicio": REINICIO_S}}), encoding="utf-8")
    return campanha


def liberada(pasta: Path, config: dict = CONFIG) -> Campanha:
    campanha = preparar(pasta)
    hash_ = liberacao.hash_atual(pasta, config, PROJETO)
    liberacao.liberar(campanha, config, PROJETO, hash_, None, ler=lambda _: "revisado")
    return campanha
