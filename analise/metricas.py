"""Metricas de um teste (SPEC 9.1 e 9.2), a partir dos arquivos dele. Nao decide nada."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from analise import reconciliacao
from experimento import criterios

MS = 1_000_000
S = 1_000_000_000
ARQUIVOS = ("a_pagamentos", "a_consultas", "b_requisicoes", "b_amostras", "b_banco", "c_chamadas", "c_amostras",
            "recursos")
ARQUIVOS_EM_C = ("a_pagamentos", "a_consultas", "c_chamadas", "c_amostras", "recursos")  # sem B
TEXTOS = ("id_pagamento", "codigo", "cobrado")  # vazio e "", e nao "faltando"

Janela = tuple[int, int]  # inicio e fim, em ns, no relogio monotonico; o fim fica de fora


def ler_teste(pasta: Path, arquivos: Sequence[str] = ARQUIVOS) -> dict[str, pd.DataFrame]:
    """Os arquivos da SPEC 7.4, pelo nome."""
    dados = {}
    for nome in arquivos:
        tabela = pd.read_csv(pasta / f"{nome}.csv.gz", dtype=dict.fromkeys(TEXTOS, str))
        dados[nome] = tabela.fillna({coluna: "" for coluna in TEXTOS if coluna in tabela})
    return dados


def janela_ns(t0_ns: int, inicio_s: float, fim_s: float) -> Janela:
    return t0_ns + round(inicio_s * S), t0_ns + round(fim_s * S)


def na_janela(tabela: pd.DataFrame, janela: Janela, coluna: str = "planejado_ns") -> pd.DataFrame:
    """Em pagamentos e consultas, vale o instante planejado (REQ-M01)."""
    return tabela[(tabela[coluna] >= janela[0]) & (tabela[coluna] < janela[1])]


def categorias(pagamentos: pd.DataFrame, slo_ms: float) -> pd.Series:
    """A categoria de cada pagamento (SPEC 9.1). A latencia conta do instante planejado."""
    http, codigo = pagamentos["http"], pagamentos["codigo"]
    no_prazo = pagamentos["recebido_ns"] - pagamentos["planejado_ns"] <= slo_ms * MS
    regras = {
        "SUCESSO": (http == 200) & no_prazo,
        "SUCESSO_TARDIO": (http == 200) & ~no_prazo,
        "RECUSA_ADMISSAO": http == 429,
        "RECUSA_BULKHEAD": (http == 503) & (codigo == "BULKHEAD_CHEIO"),
        "RECUSA_CIRCUITO": (http == 503) & (codigo == "CIRCUITO_ABERTO"),
        "FALHA_INFORMADA": http == 502,
        "DESCONHECIDO": http == 202}
    return pd.Series(np.select(list(regras.values()), list(regras), default="SEM_RESPOSTA"), index=pagamentos.index)


def consultas_no_prazo(consultas: pd.DataFrame, janela: Janela, slo_ms: float) -> float:
    """Consultas com 200 em ate slo_ms, contado do instante planejado, sobre as ofertadas na janela (REQ-M02)."""
    ofertadas = na_janela(consultas, janela)
    latencia_ns = ofertadas["recebido_ns"] - ofertadas["planejado_ns"]
    return float(((ofertadas["http"] == 200) & (latencia_ns <= slo_ms * MS)).mean())


def tempo_de_recuperacao_s(pagamentos: pd.DataFrame, janela: Janela, slo_ms: float) -> float | None:
    """Do fim da falha ao primeiro de 3 grupos seguidos de 5 s com 95% de sucesso no prazo. None: nao voltou.

    janela: do fim da falha ao fim da carga.
    """
    depois = na_janela(pagamentos, janela)
    grupo = (depois["planejado_ns"] - janela[0]) // (criterios.RECUPERACAO_GRUPO_S * S)
    sucesso = (categorias(depois, slo_ms) == "SUCESSO").groupby(grupo).mean()
    seguidos = 0
    for i in range((janela[1] - janela[0]) // (criterios.RECUPERACAO_GRUPO_S * S)):
        seguidos = seguidos + 1 if sucesso.get(i, 0) >= criterios.RECUPERACAO_SUCESSO_MIN else 0
        if seguidos == criterios.RECUPERACAO_GRUPOS_SEGUIDOS:
            return float((i + 1 - seguidos) * criterios.RECUPERACAO_GRUPO_S)
    return None


def no_tempo(dados: dict[str, pd.DataFrame], manifesto: dict[str, Any], config: dict[str, Any]) -> pd.DataFrame:
    """Threads, fila e fracao de sucesso no prazo em grupos de 5 s, do instante 0 ao fim da carga (Fig. 0 e Fig. 4)."""
    janela = janela_ns(manifesto["t0Ns"], 0, config["cenarios"][manifesto["cenario"]]["fases"][-1][1])

    def grupo_s(instantes: pd.Series) -> pd.Series:
        passo = criterios.RECUPERACAO_GRUPO_S
        return ((instantes - janela[0]) // (passo * S) * passo).rename("t_s")

    amostras = na_janela(dados["b_amostras"], janela, "t_ns")
    pagamentos = na_janela(dados["a_pagamentos"], janela)
    sucesso = categorias(pagamentos, config["metrica"]["slo_ms"]) == "SUCESSO"
    de_b = amostras.groupby(grupo_s(amostras["t_ns"]))[["threadsOcupadas", "filaTomcat"]].mean()
    return de_b.rename(columns={"threadsOcupadas": "threads", "filaTomcat": "fila"}).join(
        sucesso.groupby(grupo_s(pagamentos["planejado_ns"])).mean().rename("sucesso"), how="outer").reset_index()


def calcular(dados: dict[str, pd.DataFrame], manifesto: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """As metricas da SPEC 9.2, na coorte do cenario. As duas invariantes ficam em `reconciliacao`."""
    cenario = config["cenarios"][manifesto["cenario"]]
    slo_ms = config["metrica"]["slo_ms"]
    t0_ns = manifesto["t0Ns"]
    coorte = janela_ns(t0_ns, *cenario["coorte"])
    duracao_s = (coorte[1] - coorte[0]) / S
    inicio_da_drenagem_ns = t0_ns + round((manifesto["duracaoS"]["carga"] - config["tempos_s"]["aquecimento"]) * S)

    pagamentos = na_janela(dados["a_pagamentos"], coorte)
    categoria = categorias(pagamentos, slo_ms)
    com_200 = pagamentos[pagamentos["http"] == 200]
    latencia_ms = (com_200["recebido_ns"] - com_200["planejado_ns"]) / MS

    chamadas = dados["c_chamadas"]
    antes_da_drenagem = chamadas[chamadas["drenagem"] == 0]
    chamadas_na_janela = na_janela(antes_da_drenagem, coorte, "chegada_ns")

    b = dados["b_requisicoes"]
    # Quem saiu de B depois do inicio da drenagem teve C a 1 ms, e nao no tempo do cenario.
    chamaram_c = b[b["id_pagamento"].isin(pagamentos["id_pagamento"]) & (b["tentativas"] > 0)
                   & (b["saida_ns"] <= inicio_da_drenagem_ns)]
    threads = na_janela(dados["b_amostras"], coorte, "t_ns")["threadsOcupadas"]

    metricas = {
        "ofertadas": len(pagamentos),
        "categorias": categoria.value_counts(normalize=True).to_dict(),
        "y": float((categoria == "SUCESSO").mean()),
        "vazao_util": float((categoria == "SUCESSO").sum() / duracao_s),
        "vazao_de_c": len(na_janela(antes_da_drenagem, coorte, "fim_ns")) / duracao_s,
        "r": float(reconciliacao.sem_confirmacao(pagamentos, chamadas).mean()),
        "latencia_p50_ms": float(latencia_ms.quantile(0.50)),
        "latencia_p95_ms": float(latencia_ms.quantile(0.95)),
        "latencia_p99_ms": float(latencia_ms.quantile(0.99)),
        "pressao": len(chamadas_na_janela) / (manifesto["xReqS"] * duracao_s),
        "amplificacao": len(chamadas_na_janela) / max(1, chamadas_na_janela["id_pagamento"].nunique()),
        "consultas_no_prazo": consultas_no_prazo(dados["a_consultas"], coorte, slo_ms),
        "pool_cheio": float((threads >= criterios.POOL_CHEIO_THREADS).mean()),
        "w_c_ms": float(chamaram_c["tempo_c_us"].mean() / 1000)}
    if "recuperacao_de" in cenario:
        volta = janela_ns(t0_ns, cenario["recuperacao_de"], cenario["fases"][-1][1])
        metricas["tempo_de_recuperacao_s"] = tempo_de_recuperacao_s(dados["a_pagamentos"], volta, slo_ms)
    return metricas


def calcular_em_c(dados: dict[str, pd.DataFrame], janela: Janela) -> dict[str, Any]:
    """O que se tira do k6 direto em C, sem B (SPEC 11.1, passos 2 e 3)."""
    a, chamadas, recursos = dados["a_pagamentos"], dados["c_chamadas"], dados["recursos"]
    da_janela = na_janela(a, janela)
    atraso_ms = (da_janela["enviado_ns"] - da_janela["planejado_ns"]) / MS
    concluidas = na_janela(chamadas, janela, "fim_ns")
    return {
        "envios": len(a) + len(dados["a_consultas"]),
        "atraso_p50_ms": float(atraso_ms.quantile(0.50)),
        "atraso_p99_ms": float(atraso_ms.quantile(0.99)),
        "atraso_max_ms": float(atraso_ms.max()),
        "conclusoes_por_s": len(concluidas) / ((janela[1] - janela[0]) / S),
        "cpu_pct": na_janela(recursos, janela, "t_ns").groupby("processo")["cpu_pct_da_cota"].mean().to_dict(),
        "memoria_max_mb": recursos.groupby("processo")["memoria_mb"].max().to_dict()}
