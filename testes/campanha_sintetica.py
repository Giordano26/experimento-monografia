"""Uma campanha inventada: os valores da previsao da SPEC (1.1, 9.5 e 11.2), iguais em todas as rodadas.

Nao e dado. Quem usa troca alguns valores e confere o que muda.
"""

import hashlib
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from bateria_simulada import CONFIG, PLANO, SEM_VIOLACAO
from experimento import configuracao, liberacao
from experimento.campanha import Campanha, Tentativa
from experimento.execucao import Teste
from experimento.plano import BATERIAS, para_csv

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
        "pool_cheio": 0.99 if colapso and not cb else 0.0,
        "latencia_p50_ms": 110.0, "vazao_util": 200.0,
        "vazao_de_c": 60.0 if cenario == "SC1" else 226.0, "w_c_ms": 1000.0 if cenario == "SC1" else 105.0,
        "pressao": 1.25 if tecnicas == {"rt"} else 0.8, "amplificacao": 1.56 if "rt" in tecnicas else 1.0}
    resto = ("DESCONHECIDO" if colapso else "RECUSA_CIRCUITO" if cb else "RECUSA_ADMISSAO" if "adm" in tecnicas
             else "RECUSA_BULKHEAD" if limitador else "FALHA_INFORMADA")
    medidas["categorias"] = {"SUCESSO": medidas["y"], resto: 1 - medidas["y"]}
    if cenario in ("SA2", "SC1"):
        medidas["tempo_de_recuperacao_s"] = 0.0 if limitador else 5.0 if cb else NAO_VOLTOU
    return medidas


def no_tempo_previsto(tentativa: Tentativa, _: dict[str, Any]) -> pd.DataFrame:
    """A fila cresce na base; o sucesso volta no fim da falha, se o previsto e que volte."""
    m = tentativa.manifesto
    previsto = medidas_previstas(m["combinacao"], m["cenario"])
    cenario = CONFIG["cenarios"][m["cenario"]]
    t_s = range(0, cenario["fases"][-1][1], 5)
    colapso = previsto["pool_cheio"] > 0
    volta = cenario.get("recuperacao_de", 0) + (previsto.get("tempo_de_recuperacao_s") or 0)
    voltou = previsto.get("tempo_de_recuperacao_s") is not None
    return pd.DataFrame({"t_s": t_s, "threads": 200.0 if colapso else 24.0,
                         "fila": [min(8192.0, 30.0 * t) if colapso else 0.0 for t in t_s],
                         "sucesso": [1.0 if voltou and t >= volta else previsto["y"] for t in t_s]})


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


def gravar(pasta: Path, falhou: Callable[[Teste], bool] = lambda t: False,
           baterias: tuple[int, ...] = BATERIAS) -> Campanha:
    """A campanha em disco, com hashes. As medidas vao em um arquivo so, que `medir` le."""
    campanha = Campanha(pasta, CONFIG["limites"]["max_refacoes"])
    pasta.mkdir(parents=True, exist_ok=True)
    calibracao = json.dumps({"completa": True, "x": X, "delta": DELTA, "sha256": liberacao.sha256_da_analise()})
    (pasta / "calibracao.json").write_text(calibracao)
    (pasta / "liberacao.json").write_text(json.dumps({
        "hash": "h" * 64, "commit": "c" * 40,
        "sha256Calibracao": hashlib.sha256(calibracao.encode()).hexdigest()}))
    (pasta / "plano.csv").write_text(para_csv(PLANO))
    for b in baterias:
        for momento, combinacao, cenario in (("ini", "base", "S0"), ("ini", "blk", "SA1"), ("fim", "blk", "SA1")):
            gravar_referencia(campanha, b, momento, combinacao, cenario)
    anterior = None
    for t in (t for t in PLANO if t.bateria in baterias):
        posicao = 1 if t.reinicia else posicao + 1
        valido = not falhou(t)
        for _ in range(1 if valido else CONFIG["limites"]["max_refacoes"] + 1):
            numero, destino = campanha.abrir(t.id)
            (destino / "medidas.json").write_text(json.dumps(medidas_previstas(t.combinacao, t.cenario)))
            (destino / "manifesto.json").write_text(json.dumps({
                "idTeste": t.id, "tentativa": numero, "combinacao": t.combinacao, "cenario": t.cenario,
                "posicaoNaCombinacao": posicao, "reiniciouB": t.reinicia, "testeAnterior": anterior,
                "validade": {"valido": valido, "criterios": {"VAL03": {"ok": valido, "valor": 0.5}}},
                "invariantes": SEM_VIOLACAO}))
            campanha.concluir(t.id, numero)
        anterior = t.id
    return campanha


def gravar_referencia(campanha: Campanha, bateria: int, momento: str, combinacao: str, cenario: str,
                      **trocas: float) -> None:
    id_ = configuracao.id_teste(f"ref-b{bateria}-{momento}", combinacao, cenario)
    numero, destino = campanha.abrir_conferencia(id_)
    (destino / "medidas.json").write_text(json.dumps(medidas_previstas(combinacao, cenario) | trocas))
    (destino / "manifesto.json").write_text(json.dumps({
        "idTeste": id_, "tentativa": numero, "bateria": bateria, "combinacao": combinacao, "cenario": cenario,
        "validade": {"valido": True, "criterios": {}}, "invariantes": SEM_VIOLACAO}))
    campanha.concluir_conferencia(id_, numero)


def ler(campanha: Campanha) -> dict[str, list[Tentativa]]:
    return {t.id: campanha.tentativas(t.id) for t in PLANO}


def medir(tentativa: Tentativa, _: dict[str, Any]) -> dict[str, Any]:
    return json.loads((tentativa.pasta / "medidas.json").read_text())


assert {t.cenario for t in PLANO} == set(configuracao.CENARIOS)
