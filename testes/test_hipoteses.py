"""Cada hipotese com um caso confirmado, um refutado e um inconclusivo (SPEC 9.7)."""

import pytest

from analise import hipoteses
from analise.medidas import Medidas
from campanha_sintetica import CONFIG, DELTA, NAO_VOLTOU, X, retirar, tabela, trocar

IDS = [f"H{i}" for i in range(13)]


def vereditos(dados) -> dict[str, dict]:
    return {h["id"]: h for h in hipoteses.avaliar(Medidas(dados), DELTA, X, CONFIG)}


def test_req_h01_le_os_ids_do_arquivo_e_a_previsao_confirma_todas():
    medido = vereditos(tabela())
    assert list(medido) == IDS
    assert {h["veredito"] for h in medido.values()} == {"confirmada"}
    assert medido["H4"]["previsao"] == "`base` 1,00; com limite 0,25"


def test_req_h01_arquivo_com_outra_hipotese_e_erro(tmp_path):
    arquivo = tmp_path / "hipoteses.md"
    arquivo.write_text("| ID | Hipótese |\n|---|---|\n| H0 | a | b | T | c |\n| H13 | a | b | T | c |\n")
    with pytest.raises(ValueError, match="H13"):
        hipoteses.ler(arquivo)


@pytest.mark.parametrize("id_, metrica, combinacao, cenario, valor", [
    ("H0", "pool_cheio", "base", "SA1", 0.5),
    ("H0", "pool_cheio", "base", "SC2", 0.06),
    ("H1", "y", "base", "SA1", 0.62),
    ("H1", "y", "base", "SC1", 0.22),             # o limite e 60/(0,8 x 283) - 0,05 = 0,215
    ("H2", "y", "blk", "SA2", 0.5),
    ("H3", "consultas_no_prazo", "blk", "SC1", 0.94),
    ("H3", "consultas_no_prazo", "adm", "SA1", 0.95),
    ("H4", "y", "adm", "SC2", 0.95),
    ("H5", "y", "rt", "SC3", 0.95),
    ("H5", "y", "cb", "SC3", 0.8),
    ("H6", "y", "rt", "SC4", 0.6),
    ("H6", "y", "adm+rt", "SC4", 0.6),
    ("H7", "y", "adm+blk+cb+rt", "SC4", 0.69),
    ("H7", "y", "adm+blk+cb@50+rt", "SC4", 0.5),
    ("H8", "r", "adm", "SA1", 0.70),
    ("H8", "r", "blk", "SC1", 0.95),
    ("H9", "tempo_de_recuperacao_s", "base", "SC1", 0.0),
    ("H9", "tempo_de_recuperacao_s", "adm", "SC1", 10.0),
    ("H9", "tempo_de_recuperacao_s", "cb", "SC1", NAO_VOLTOU),
    ("H10", "y", "adm@60", "SC1", 0.22),
    ("H10", "y", "adm@80+blk", "SC1", 0.2),
    ("H11", "y", "blk+rt", "SC2", 1.0),
    ("H12", "y", "blk", "SC2", 1.0)])
def test_req_h01_refutada(id_, metrica, combinacao, cenario, valor):
    assert vereditos(trocar(tabela(), metrica, combinacao, cenario, valor))[id_]["veredito"] == "refutada"


@pytest.mark.parametrize("id_, metrica, combinacao, cenario, valor", [
    ("H0", "pool_cheio", "base", "SA1", {1: 0.0}),
    ("H1", "y", "base", "SC1", {1: 0.6, 2: 0.6}),
    ("H2", "y", "blk", "SA1", {1: 0.3}),
    ("H3", "consultas_no_prazo", "blk", "SC1", {1: 0.5}),
    ("H4", "y", "adm", "SC2", {1: 0.8, 2: 0.97, 3: 0.97, 4: 0.97, 5: 0.97}),
    ("H5", "y", "rt", "SC3", {1: 0.9, 2: 0.96, 3: 0.96, 4: 0.96, 5: 0.96}),
    ("H6", "y", "rt", "SC4", {1: 0.5, 2: 0.56, 3: 0.56, 4: 0.56, 5: 0.56}),
    ("H7", "y", "adm+blk+cb@50+rt", "SC4", {1: 0.4}),
    ("H8", "r", "base", "SA1", {1: 0.2, 2: 0.04, 3: 0.04, 4: 0.04, 5: 0.04}),
    ("H9", "tempo_de_recuperacao_s", "base", "SC1", {1: 0.0, 2: 0.0}),
    ("H10", "y", "adm@60", "SC1", {1: 0.0, 2: 0.24, 3: 0.24, 4: 0.24}),
    ("H11", "y", "blk+rt", "SC2", {1: 0.8, 2: 0.96, 3: 0.96, 4: 0.96, 5: 0.96}),
    ("H12", "y", "blk", "SC2", {1: 0.8, 2: 0.96, 3: 0.96, 4: 0.96, 5: 0.96})])
def test_req_h01_req_n05_inconclusiva(id_, metrica, combinacao, cenario, valor):
    hipotese = vereditos(trocar(tabela(), metrica, combinacao, cenario, valor))[id_]
    assert hipotese["veredito"] == "inconclusiva"
    assert "sem a rodada 1: " in hipotese["alternativas"]


def test_req_h01_h12_em_parte_quando_so_a_falha():
    medido = vereditos(trocar(tabela(), "y", "adm", "SA1", 0.3))
    assert medido["H12"]["veredito"] == "confirmada em parte"


def test_req_h01_h7_so_olha_as_rodadas_1_a_4():
    # Com a rodada 5, o conjunto sem cb teria media 0,55, e a diferenca passaria de delta.
    medido = vereditos(trocar(tabela(), "y", "adm+blk+rt", "SC4", {5: 0.0}))
    assert medido["H7"]["veredito"] == "confirmada"
    assert medido["H7"]["n"] == 4


def test_req_h01_h9_usa_a_mediana_e_aceita_uma_volta_da_base():
    dados = trocar(tabela(), "tempo_de_recuperacao_s", "base", "SC1", {4: 0.0})
    dados = trocar(dados, "tempo_de_recuperacao_s", "adm", "SC1", {2: NAO_VOLTOU})
    assert vereditos(dados)["H9"]["veredito"] == "confirmada"


def test_req_h01_h3_mostra_o_cb_sem_ele_entrar_na_regra():
    dados = trocar(tabela(), "consultas_no_prazo", "cb", "SC1", {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0})
    h3 = vereditos(dados)["H3"]
    assert h3["veredito"] == "confirmada"
    assert "consultas no prazo, cb em SC1 = 0,000 (fora da regra)" in h3["medido"]
    assert vereditos(retirar(dados, "cb", "SC1", 1, 2, 3))["H3"]["veredito"] == "confirmada"


def test_req_n06_sem_3_rodadas_a_hipotese_nao_e_avaliada():
    medido = vereditos(retirar(tabela(), "base", "SC2", 1, 2, 3))
    assert medido["H0"]["veredito"] == "não avaliada"
    assert medido["H0"]["n"] == 2
    assert medido["H1"]["veredito"] == "confirmada"


def test_req_n08_h7_nao_usa_a_rodada_5():
    """Com a rodada 5, a condicao mudaria ao retirar uma delas, e H7 sairia inconclusiva."""
    dados = trocar(tabela(), "y", "adm+blk+cb+rt", "SC4", {1: .62, 2: .62, 3: .62, 4: .62, 5: .76})
    assert vereditos(dados)["H7"]["veredito"] == "confirmada"
