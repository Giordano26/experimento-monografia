"""O numero certo na linha e na coluna certas: Fig. 2 e Tab. 2, 3 e 5 (SPEC 9.9)."""

import pandas as pd
import pytest

from analise import classificacao, figuras, recomendacao, tabelas
from analise.calculos import Resultados
from analise.medidas import Medidas
from campanha_sintetica import CONFIG, DELTA, X, tabela, trocar


def resultados(dados: pd.DataFrame) -> Resultados:
    m = Medidas(dados)
    return Resultados(CONFIG, X, DELTA, dados, m, classificacao.efeitos(m, DELTA, CONFIG),
                      classificacao.pares(m, DELTA, CONFIG), classificacao.contribuicoes(m, DELTA, CONFIG), [],
                      recomendacao.combinacoes(m, DELTA), recomendacao.recomendacoes(m, DELTA))


def test_req_n10_fig2_cada_barra_na_linha_da_sua_combinacao():
    entrada, *_ = figuras.fig2(resultados(tabela()), None)
    eixos = entrada.axes
    assert eixos[0].get_yticklabels()[0].get_text() == "base"
    assert eixos[1].patches[0].get_width() == pytest.approx(0.02), "SUCESSO da base em SA1"


def test_req_n10_tab2_a_pressao_fica_na_coluna_do_seu_cenario():
    texto = tabelas.tab2(resultados(trocar(tabela(), "pressao", "rt", "SC4", 2.0)))[1]
    linha = next(li for li in texto.splitlines() if li.startswith("| rt |")).split("|")
    assert "2,00" in linha[4] and "2,00" not in linha[2]


def test_req_n08_tab3_nao_usa_a_rodada_5():
    linhas = tabelas.tab3(resultados(trocar(tabela(), "y", "adm+blk", "SC1", {5: 0.9})))[0]
    assert linhas.set_index("combinacao").loc["adm+blk", "classe_do_par"] == "redundantes"


def test_req_n13_tab5_mostra_o_y_da_base_daquele_cenario():
    linhas = tabelas.tab5(resultados(tabela()))[0].set_index("Situação")
    assert linhas.loc["SA1", "y da base"] == "0,02"
