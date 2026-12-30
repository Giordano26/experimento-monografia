"""Uma campanha inventada: os valores da previsao da SPEC (1.1, 9.5 e 11.2), iguais em todas as rodadas.

Nao e dado. Quem usa troca alguns valores e confere o que muda.
"""

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from bateria_simulada import CONFIG, PLANO, SEM_VIOLACAO
from experimento import configuracao
from experimento.campanha import Campanha, Tentativa
from experimento.execucao import Teste

DELTA = 0.05
X = 283
NAO_VOLTOU = None


def y_previsto(combinacao: str, cenario: str) -> float:
    """Combinacoes que a SPEC nao cita recebem o valor que da a classe do mapa 9.5."""
    if combinacao.endswith("@curva"):
        return 1.0 if cenario in ("L050", "L090") else 0.5
    tecnicas = set(combinacao.split("+"))
    if tecnicas & {"adm@60", "adm@80"}:
        return 0.27 if "blk" in tecnicas else 0.01
    limitador, cb, rt = bool(tecnicas & {"adm", "blk"}), "cb" in tecnicas, "rt" in tecnicas
    if cenario == "SC4":
        if cb:
            return 0.05
        if rt:
            return {"rt": 0.03, "cb@50+rt": 0.03, "blk+rt": 0.76}.get(combinacao, 0.69)
        return 0.60
    if cenario == "SC1" and not limitador:
        return 0.04 if cb else 0.0
    com, sem = {"S0": (1.0, 1.0), "SA1": (0.67, 0.02), "SA2": (0.90, 0.33), "SC1": (0.27, 0.0), "SC2": (0.25, 1.0),
                "SC3": (0.90, 0.90)}[cenario]
    return 1.0 if cenario == "SC3" and rt else com if limitador else sem


def medidas_previstas(combinacao: str, cenario: str) -> dict[str, Any]:
    tecnicas = {t.partition("@")[0] for t in combinacao.split("+")}
    limitador, cb = bool(tecnicas & {"adm", "blk"}), "cb" in tecnicas
    colapso = cenario in ("SA1", "SC1") and not limitador
    medidas = {
        "y": y_previsto(combinacao, cenario),
        "r": (0.15 if cb else {"SA1": 0.74, "SC1": 1.0}[cenario]) if colapso else 0.0,
        "consultas_no_prazo": 0.27 if "adm" in tecnicas and cenario in ("SA1", "SC1", "SC2")
        else 0.90 if "adm" in tecnicas and cenario == "SA2" else 0.0 if colapso and not cb else 1.0,
        "pool_cheio": 0.99 if colapso and not cb else 0.0}
    if cenario in ("SA2", "SC1"):
        medidas["tempo_de_recuperacao_s"] = 0.0 if limitador else 5.0 if cb else NAO_VOLTOU
    return medidas


def tabela() -> pd.DataFrame:
    """Uma linha por teste da campanha, como a que `medidas.carregar` tira do disco."""
    return pd.DataFrame([{"teste": t.id, "bateria": t.bateria, "rodada": t.rodada or t.bateria,
                          "combinacao": t.combinacao, "cenario": t.cenario}
                         | medidas_previstas(t.combinacao, t.cenario) for t in PLANO])


def trocar(dados: pd.DataFrame, metrica: str, combinacao: str, cenario: str,
           valor: float | None | Mapping[int, float | None]) -> pd.DataFrame:
    """Uma copia com outro valor em todas as rodadas, ou so nas rodadas dadas."""
    dados = dados.copy()
    celula = (dados["combinacao"] == combinacao) & (dados["cenario"] == cenario)
    assert celula.any(), f"{combinacao} em {cenario} nao esta no plano"
    for rodada, v in (valor.items() if isinstance(valor, Mapping) else [(None, valor)]):
        onde = celula & (dados["rodada"] == rodada) if rodada else celula
        dados.loc[onde, metrica] = float("nan") if v is None else v
    return dados


def retirar(dados: pd.DataFrame, combinacao: str, cenario: str, *rodadas: int) -> pd.DataFrame:
    """Uma copia em que esses testes ficaram FALHOU."""
    return dados[~((dados["combinacao"] == combinacao) & (dados["cenario"] == cenario)
                   & dados["rodada"].isin(rodadas))]


def gravar(pasta: Path, falhou: Callable[[Teste], bool] = lambda t: False) -> Campanha:
    """A campanha em disco, com hashes. As medidas vao em um arquivo so, que `medir` le."""
    campanha = Campanha(pasta, CONFIG["limites"]["max_refacoes"])
    for t in PLANO:
        valido = not falhou(t)
        for _ in range(1 if valido else CONFIG["limites"]["max_refacoes"] + 1):
            numero, destino = campanha.abrir(t.id)
            (destino / "medidas.json").write_text(json.dumps(medidas_previstas(t.combinacao, t.cenario)))
            (destino / "manifesto.json").write_text(json.dumps({
                "idTeste": t.id, "tentativa": numero, "combinacao": t.combinacao, "cenario": t.cenario,
                "validade": {"valido": valido}, "invariantes": SEM_VIOLACAO}))
            campanha.concluir(t.id, numero)
    return campanha


def medir(tentativa: Tentativa, _: dict[str, Any]) -> dict[str, Any]:
    return json.loads((tentativa.pasta / "medidas.json").read_text())


assert {t.cenario for t in PLANO} == set(configuracao.CENARIOS)
