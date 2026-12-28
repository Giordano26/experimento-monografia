"""Cruza os registros de A, B e C, pagamento por pagamento (SPEC 9.2, REQ-M04 e VAL10)."""

import pandas as pd

ESTADO_POR_HTTP = {200: "AUTORIZADO", 202: "DESCONHECIDO", 502: "NAO_COBRADO", 503: "NAO_COBRADO"}  # SPEC 5.3
RECUSA_DA_ADMISSAO = 429  # nao grava nada no banco
LINHA_DAS_CONSULTAS = "consulta-fixa"


def _cobrados(chamadas: pd.DataFrame) -> pd.Series:
    return chamadas.loc[chamadas["cobrou"] == 1, "id_pagamento"]


def sem_confirmacao(pagamentos: pd.DataFrame, chamadas: pd.DataFrame) -> pd.Series:
    """Para cada pagamento de A: houve cobranca em C, e A nao recebeu 200. E o numerador de r."""
    return pagamentos["id_pagamento"].isin(_cobrados(chamadas)) & (pagamentos["http"] != 200)


def invariantes(pagamentos: pd.DataFrame, chamadas: pd.DataFrame) -> dict[str, int]:
    """Tem de ser zero no teste inteiro. Violacao e defeito de codigo, e nao teste invalido (REQ-M04)."""
    cobrados = _cobrados(chamadas)
    falsos = (pagamentos["cobrado"] == "false") & pagamentos["id_pagamento"].isin(cobrados)
    return {"duplicidade": int((cobrados.value_counts() > 1).sum()), "falsoNaoCobrado": int(falsos.sum())}


def divergencias(dados: dict[str, pd.DataFrame]) -> dict[str, int]:
    """Pagamentos que um lado tem e o outro nao, ou que B e o banco contam de modo diferente (VAL10)."""
    b = dados["b_requisicoes"]
    b = b[b["tipo"] == "PAGAMENTO"]
    banco = dados["b_banco"]
    banco = banco[banco["id_pagamento"] != LINHA_DAS_CONSULTAS]

    # Sem estado previsto (400 ou 500), a linha fica com "" e nunca bate com o banco.
    de_b = b[b["http"] != RECUSA_DA_ADMISSAO].assign(estado=lambda t: t["http"].map(ESTADO_POR_HTTP).fillna(""))
    colunas = ["id_pagamento", "estado", "codigo", "tentativas"]
    juntos = de_b[colunas].merge(banco[colunas], on=colunas, how="outer", indicator=True)
    diferentes = juntos.loc[juntos["_merge"] != "both", "id_pagamento"]
    return {
        "emCSemB": len(set(dados["c_chamadas"]["id_pagamento"]) - set(b["id_pagamento"])),
        "emBSemA": len(set(b["id_pagamento"]) - set(dados["a_pagamentos"]["id_pagamento"])),
        "bancoDiferenteDeB": int(diferentes.nunique()),
        "recebidoSobrando": int((banco["estado"] == "RECEBIDO").sum())}
