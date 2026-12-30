"""Efeito, classe dos pares, contribuicao e estabilidade (SPEC 9.4 a 9.6)."""

import random

import pytest

from analise import classificacao
from analise.classificacao import Classe, Contribuicao, Efeito
from analise.medidas import Medidas, PoucasRodadas
from campanha_sintetica import CONFIG, DELTA, retirar, tabela, trocar


@pytest.mark.parametrize("y0, yi, yj, yij, esperada", [
    (0.60, 0.60, 0.03, 0.76, Classe.COMPLEMENTARES),
    (0.10, 0.90, 0.50, 0.70, Classe.CONFLITO),
    (0.60, 0.60, 0.60, 0.50, Classe.CONFLITO),
    (0.60, 0.03, 0.05, 0.04, Classe.PREJUIZO),
    (1.00, 0.25, 0.25, 0.25, Classe.PREJUIZO),
    (0.60, 0.20, 0.90, 0.88, Classe.COMPENSACAO),
    (0.02, 0.67, 0.67, 0.67, Classe.REDUNDANTES),
    (0.10, 0.20, 0.90, 0.90, Classe.DOMINANCIA),
    (0.00, 0.01, 0.27, 0.27, Classe.DOMINANCIA),
    (1.00, 1.00, 1.00, 1.00, Classe.NEUTRAS),
    (0.60, 0.65, 0.60, 0.65, Classe.NEUTRAS)])
def test_req_n02_os_11_casos_obrigatorios(y0, yi, yj, yij, esperada):
    assert classificacao.classe(y0, yi, yj, yij, DELTA) is esperada


def test_req_n02_trocar_i_por_j_nunca_muda_a_classe():
    sorteio = random.Random(1)
    vistas = set()
    for _ in range(10_000):
        # Duas casas: assim aparecem diferencas iguais a delta.
        y0, yi, yj, yij = (round(sorteio.random(), 2) for _ in range(4))
        classe = classificacao.classe(y0, yi, yj, yij, DELTA)
        assert classe is classificacao.classe(y0, yj, yi, yij, DELTA)
        vistas.add(classe)
    assert vistas >= {Classe.COMPLEMENTARES, Classe.CONFLITO, Classe.PREJUIZO, Classe.COMPENSACAO}


@pytest.mark.parametrize("y, esperado", [(0.66, Efeito.AJUDA), (0.65, Efeito.INDIFERENTE), (0.55, Efeito.INDIFERENTE),
                                         (0.54, Efeito.PREJUDICA)])
def test_req_n02_efeito_individual_igual_a_delta_e_indiferente(y, esperado):
    assert classificacao.efeito(0.60, y, DELTA) is esperado


@pytest.mark.parametrize("y_sem, esperada", [(0.54, Contribuicao.ACRESCENTA), (0.55, Contribuicao.INDIFERENTE),
                                             (0.65, Contribuicao.INDIFERENTE), (0.66, Contribuicao.RETIRA)])
def test_contribuicao_no_conjunto(y_sem, esperada):
    assert classificacao.contribuicao(0.60, y_sem, DELTA) is esperada


def pares(dados) -> dict[tuple, dict]:
    return {(p["cenario"], p["limiar_cb_pct"], p["par"]): p for p in classificacao.pares(Medidas(dados), DELTA, CONFIG)}


def test_mapa_previsto_da_spec_9_5():
    n, d, p, c, r = "neutras", "dominância", "prejuízo", "complementares", "redundantes"
    esperado = {("S0", 30): [n] * 6, ("SA1", 30): [r, d, d, d, d, n], ("SA2", 30): [r, d, d, d, d, n],
                ("SC1", 30): [r, d, d, d, d, n], ("SC2", 30): [p, p, p, p, p, n], ("SC3", 30): [n, n, d, n, d, d],
                ("SC4", 30): [n, p, c, p, c, p], ("SC4", 50): [n, n, c, n, c, p]}
    ordem = ["adm+blk", "adm+cb", "adm+rt", "blk+cb", "blk+rt", "cb+rt"]
    medido = pares(tabela())
    assert {linha: [medido[*linha, par]["classe"] for par in ordem] for linha in esperado} == esperado
    assert len(medido) == 48


def test_req_n08_a_linha_de_50_usa_so_as_rodadas_1_a_4():
    # Um valor absurdo na rodada 5 muda a linha de 30% e nao a de 50%, mesmo no par sem cb.
    medido = pares(trocar(tabela(), "y", "blk+rt", "SC4", {5: 0.0}))
    assert medido["SC4", 50, "blk+rt"]["rodadas"] == "1 2 3 4"
    assert medido["SC4", 50, "blk+rt"]["y_ij"] == 0.76
    assert medido["SC4", 30, "blk+rt"]["rodadas"] == "1 2 3 4 5"
    assert medido["SC4", 30, "blk+rt"]["y_ij"] == pytest.approx(0.608)


def test_req_n03_contraste_por_rodada():
    par = pares(trocar(tabela(), "y", "blk+rt", "SC4", {1: 0.70, 2: 0.80}))["SC4", 30, "blk+rt"]
    # I = yij - yi - yj + y0, com y0 = yi = 0,60 e yj = 0,03
    assert (par["contraste_min"], par["contraste_max"]) == (pytest.approx(0.67), pytest.approx(0.77))
    assert par["contraste_media"] == pytest.approx((0.67 + 0.77 + 3 * 0.73) / 5)


def test_req_n04_efeito_mostra_media_minimo_e_maximo():
    dados = trocar(tabela(), "y", "blk", "SA1", {1: 0.60, 2: 0.74})
    efeito = next(e for e in classificacao.efeitos(Medidas(dados), DELTA, CONFIG)
                  if (e["cenario"], e["tecnica"]) == ("SA1", "blk"))
    assert (efeito["y_media"], efeito["y_min"], efeito["y_max"]) == (pytest.approx(0.67), 0.60, 0.74)
    assert efeito["delta_y"] == pytest.approx(0.65)
    assert efeito["efeito"] == "ajuda"


def test_req_n05_inconclusivo_se_uma_rodada_retirada_muda_a_classe():
    # yij medio = 0,648: rt prejudica, e blk so corrige. Sem a rodada 2: 0,76.
    par = pares(trocar(tabela(), "y", "blk+rt", "SC4", {2: 0.20}))["SC4", 30, "blk+rt"]
    assert par["classe"] == "inconclusivo"
    assert par["classe_com_todas"] == "compensação"
    assert par["alternativas"] == "sem a rodada 2: complementares"


def test_req_n05_diz_quando_e_a_rodada_dividida_entre_noites():
    par = pares(trocar(tabela(), "y", "blk+rt", "SC4", {5: 0.20}))["SC4", 30, "blk+rt"]
    assert par["alternativas"] == "sem a rodada 5 (dividida entre noites): complementares"


def test_req_n06_rodada_faltante_sai_dos_dois_lados():
    dados = trocar(retirar(tabela(), "blk", "SA1", 3), "y", "base", "SA1", {3: 0.9})
    par = pares(dados)["SA1", 30, "adm+blk"]
    assert (par["n"], par["rodadas"]) == (4, "1 2 4 5")
    assert par["y_base"] == pytest.approx(0.02)       # o 0,9 da rodada 3 nao entra
    assert pares(dados)["SA1", 30, "adm+rt"]["n"] == 5  # so sai da comparacao que usa blk


def test_req_n06_com_menos_de_3_rodadas_nao_classifica():
    dados = retirar(tabela(), "blk", "SA1", 1, 2, 3)
    par = pares(dados)["SA1", 30, "adm+blk"]
    assert (par["n"], par["classe"], par["y_ij"]) == (2, "não classificado", None)
    assert pares(retirar(tabela(), "blk", "SA1", 1, 2))["SA1", 30, "adm+blk"]["classe"] == "redundantes"
    with pytest.raises(PoucasRodadas):
        Medidas(dados).medias("y", "SA1", ["base", "blk"])


def test_contribuicoes_com_os_dois_limiares():
    linhas = {(c["cenario"], c["limiar_cb_pct"], c["tecnica"]): c
              for c in classificacao.contribuicoes(Medidas(tabela()), DELTA, CONFIG)}
    assert len(linhas) == 29  # 4 tecnicas x 7 cenarios, e cb com 50%
    assert linhas["SC4", 30, "cb"]["contribuicao"] == "retira"
    assert linhas["SC4", 50, "cb"]["contribuicao"] == "indiferente"
    assert linhas["SC4", 50, "cb"]["rodadas"] == "1 2 3 4"
    assert linhas["SC3", 30, "rt"]["contribuicao"] == "acrescenta"


@pytest.mark.parametrize("y0, yi, yj, yij, esperada", [
    (.6, .6, .6, .65, Classe.NEUTRAS), (.6, .6, .6, .55, Classe.NEUTRAS),
    (.1, .9, .5, .85, Classe.DOMINANCIA), (.6, .6, .3, .55, Classe.COMPENSACAO)])
def test_req_n02_diferenca_igual_a_delta_nao_conta(y0, yi, yj, yij, esperada):
    assert classificacao.classe(y0, yi, yj, yij, DELTA) == esperada
