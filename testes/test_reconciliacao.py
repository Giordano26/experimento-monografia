"""A, B e C contam a mesma historia? (SPEC 9.2, REQ-M04, VAL10). Linhas escritas a mao."""

import pandas as pd
import pytest

from analise import reconciliacao

COBRADO = {"http": 200, "codigo": "", "cobrado": ""}
NAO_COBRADO = {"http": 502, "codigo": "FALHA_EXTERNA", "cobrado": "false"}
DESCONHECIDO = {"http": 202, "codigo": "", "cobrado": ""}
DESISTIU = {"http": 0, "codigo": "", "cobrado": ""}


def tabelas(respostas: dict[str, dict], cobrancas: list[tuple[str, int]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """O que A recebeu em cada pagamento, e as chamadas a C, como (id, cobrou)."""
    return (pd.DataFrame([{"id_pagamento": i, **r} for i, r in respostas.items()]),
            pd.DataFrame(cobrancas, columns=["id_pagamento", "cobrou"]))


def test_req_m04_val10_violacoes_plantadas_1_1_e_2():
    a, c = tabelas(
        {"certo": COBRADO, "duplicado": COBRADO, "falso": NAO_COBRADO, "sem-saber": DESCONHECIDO, "falhou": NAO_COBRADO},
        [("certo", 1), ("duplicado", 1), ("duplicado", 1), ("falso", 1), ("sem-saber", 1), ("falhou", 0)])
    assert reconciliacao.invariantes(a, c) == {"duplicidade": 1, "falsoNaoCobrado": 1}
    assert reconciliacao.sem_confirmacao(a, c).sum() == 2


def test_req_m04_sem_violacao_da_zero():
    a, c = tabelas({"certo": COBRADO, "falhou": NAO_COBRADO, "recusado": NAO_COBRADO}, [("certo", 1), ("falhou", 0)])
    assert reconciliacao.invariantes(a, c) == {"duplicidade": 0, "falsoNaoCobrado": 0}
    assert reconciliacao.sem_confirmacao(a, c).sum() == 0


def test_req_m04_falha_seguida_de_cobranca_nao_e_duplicidade():
    a, c = tabelas({"repetido": COBRADO}, [("repetido", 0), ("repetido", 1)])
    assert reconciliacao.invariantes(a, c)["duplicidade"] == 0


def test_spec_9_2_r_conta_desistencia_e_nao_conta_200_tardio():
    # Um 200 fora do prazo ainda avisa A. So quem ficou sem 200 entra em r, uma vez por pagamento.
    a, c = tabelas({"tardio": COBRADO, "desistiu": DESISTIU, "nem-chegou": DESISTIU},
                   [("tardio", 1), ("desistiu", 1), ("desistiu", 1)])
    assert list(reconciliacao.sem_confirmacao(a, c)) == [False, True, False]


# --- VAL10: os registros batem? ---

def registros() -> dict[str, pd.DataFrame]:
    b = pd.DataFrame([
        ("p1", "PAGAMENTO", 200, "", 1), ("p2", "PAGAMENTO", 502, "FALHA_EXTERNA", 3), ("p3", "PAGAMENTO", 202, "", 1),
        ("p4", "PAGAMENTO", 503, "BULKHEAD_CHEIO", 0), ("p5", "PAGAMENTO", 429, "SOBRECARGA", 0),
        ("", "CONSULTA", 200, "", 0)], columns=["id_pagamento", "tipo", "http", "codigo", "tentativas"])
    banco = pd.DataFrame([
        ("consulta-fixa", "AUTORIZADO", "", 0), ("p1", "AUTORIZADO", "", 1), ("p2", "NAO_COBRADO", "FALHA_EXTERNA", 3),
        ("p3", "DESCONHECIDO", "", 1), ("p4", "NAO_COBRADO", "BULKHEAD_CHEIO", 0)],
        columns=["id_pagamento", "estado", "codigo", "tentativas"])
    return {"a_pagamentos": pd.DataFrame({"id_pagamento": ["p1", "p2", "p3", "p4", "p5", "p6"]}),
            "b_requisicoes": b, "b_banco": banco,
            "c_chamadas": pd.DataFrame({"id_pagamento": ["p1", "p2", "p2", "p2", "p3"]})}


SEM_DIVERGENCIA = {"emCSemB": 0, "emBSemA": 0, "bancoDiferenteDeB": 0, "recebidoSobrando": 0}


def test_val10_registros_que_batem():
    # p6 nunca chegou a B (A desistiu antes); p5 foi recusado pela admissao e por isso nao esta no banco.
    assert reconciliacao.divergencias(registros()) == SEM_DIVERGENCIA


def _mudar(tabela: str, id_: str, coluna: str, valor: object):
    def mudar(d: dict[str, pd.DataFrame]) -> None:
        d[tabela].loc[d[tabela]["id_pagamento"] == id_, coluna] = valor
    return mudar


def _tirar(tabela: str, id_: str):
    def tirar(d: dict[str, pd.DataFrame]) -> None:
        d[tabela] = d[tabela][d[tabela]["id_pagamento"] != id_]
    return tirar


@pytest.mark.parametrize("estragar, esperado", [
    (_mudar("c_chamadas", "p3", "id_pagamento", "intruso"), {"emCSemB": 1}),
    (_tirar("a_pagamentos", "p5"), {"emBSemA": 1}),
    (_tirar("b_banco", "p1"), {"bancoDiferenteDeB": 1}),
    (_mudar("b_banco", "p1", "estado", "DESCONHECIDO"), {"bancoDiferenteDeB": 1}),
    (_mudar("b_banco", "p4", "codigo", "CIRCUITO_ABERTO"), {"bancoDiferenteDeB": 1}),
    (_mudar("b_banco", "p2", "tentativas", 2), {"bancoDiferenteDeB": 1}),
    (_mudar("b_requisicoes", "p1", "http", 500), {"bancoDiferenteDeB": 1}),
    (_mudar("b_banco", "p1", "estado", "RECEBIDO"), {"bancoDiferenteDeB": 1, "recebidoSobrando": 1}),
    (_mudar("b_banco", "p1", "id_pagamento", "fantasma"), {"bancoDiferenteDeB": 2}),
])
def test_val10_cada_divergencia_e_achada(estragar, esperado):
    dados = registros()
    estragar(dados)
    assert reconciliacao.divergencias(dados) == SEM_DIVERGENCIA | esperado
