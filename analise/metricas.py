"""Metricas de um teste (SPEC 9.2). Por enquanto, so a das consultas; as outras entram na fase 7."""

import pandas as pd

MS = 1_000_000


def consultas_no_prazo(consultas: pd.DataFrame, janela_ns: tuple[int, int], slo_ms: float) -> float:
    """Consultas com 200 em ate slo_ms, contado do instante planejado, sobre as ofertadas na janela (REQ-M02).

    janela_ns: inicio e fim da coorte, no relogio monotonico. Vale o instante planejado (REQ-M01).
    """
    inicio_ns, fim_ns = janela_ns
    ofertadas = consultas[(consultas["planejado_ns"] >= inicio_ns) & (consultas["planejado_ns"] < fim_ns)]
    latencia_ns = ofertadas["recebido_ns"] - ofertadas["planejado_ns"]
    return float(((ofertadas["http"] == 200) & (latencia_ns <= slo_ms * MS)).mean())
