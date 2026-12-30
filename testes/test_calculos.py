"""Da campanha em disco aos CSVs (SPEC 9.3 a 9.8)."""

import json
from pathlib import Path

import pandas as pd
import pytest

import campanha_sintetica
import sintetico
from analise import calculos, medidas, metricas
from bateria_simulada import SEM_VIOLACAO
from campanha_sintetica import CONFIG, ler
from experimento.campanha import Campanha


@pytest.fixture(scope="module")
def campanha(tmp_path_factory) -> Campanha:
    return campanha_sintetica.gravar(tmp_path_factory.mktemp("campanha"), falhou=lambda t: t.id == "r2.blk.SA1")


def gerar(campanha: Campanha, destino: Path) -> list[Path]:
    r = calculos.calcular(campanha, ler(campanha), CONFIG, campanha_sintetica.medir)
    destino.mkdir(exist_ok=True)
    return [calculos.gravar_csv(destino / f"{nome}.csv", linhas) for nome, linhas in r.para_csv().items()]


def test_req_n06_le_so_os_validos_e_a_complementar_leva_a_rodada_da_noite(campanha):
    lidas = medidas.carregar(ler(campanha), CONFIG, campanha_sintetica.medir)
    assert len(lidas) == 635
    assert "r2.blk.SA1" not in set(lidas["teste"])
    assert set(lidas.loc[lidas["combinacao"] == "adm@60", "rodada"]) == {1, 2, 3, 4}


def test_req_n01_a_n13_a_campanha_sintetica_gera_os_csvs(campanha, tmp_path):
    arquivos = gerar(campanha, tmp_path)
    lidos = {a.name: pd.read_csv(a) for a in arquivos}
    assert {nome: len(t) for nome, t in lidos.items()} == {
        "medidas.csv": 635, "efeitos.csv": 32, "pares.csv": 48, "contribuicoes.csv": 29, "hipoteses.csv": 13,
        "combinacoes.csv": 112, "recomendacoes.csv": 10}
    assert set(lidos["hipoteses.csv"]["veredito"]) == {"confirmada"}
    pares = lidos["pares.csv"].set_index(["cenario", "limiar_cb_pct", "par"])
    assert pares.loc[("SA1", 30, "adm+blk"), "n"] == 4


def test_req_n01_usa_o_delta_travado_na_calibracao(campanha, tmp_path):
    calibracao = campanha.pasta / "calibracao.json"
    original = calibracao.read_text()
    calibracao.write_text(json.dumps({"x": 283, "delta": 0.08}))
    try:
        gerar(campanha, tmp_path)
    finally:
        calibracao.write_text(original)
    pares = pd.read_csv(tmp_path / "pares.csv").set_index(["cenario", "limiar_cb_pct", "par"])
    assert set(pares["delta"]) == {0.08}
    assert pares.loc[("SC4", 30, "adm+rt"), "classe"] == "complementares"  # 0,69 contra 0,60 + 0,08


def test_req_n11_duas_execucoes_dao_csvs_identicos(campanha, tmp_path):
    a, b = (gerar(campanha, tmp_path / nome) for nome in "ab")
    assert [p.read_bytes() for p in a] == [p.read_bytes() for p in b]


def test_req_m01_as_medidas_de_verdade_saem_dos_arquivos_do_teste(tmp_path):
    campanha = Campanha(tmp_path, 2)
    dados, manifesto = sintetico.montar("SC1", "base")
    numero, pasta = campanha.abrir("r1.base.SC1")
    for nome, tabela in dados.items():
        tabela.to_csv(pasta / f"{nome}.csv.gz", index=False)
    (pasta / "manifesto.json").write_text(json.dumps(
        manifesto | {"posicaoNaCombinacao": 1, "reiniciouB": True, "testeAnterior": None,
                     "validade": {"valido": True}, "invariantes": SEM_VIOLACAO}))
    campanha.concluir("r1.base.SC1", numero)
    linha = medidas.carregar(ler(campanha), CONFIG).iloc[0]
    esperado = metricas.calcular(dados, manifesto, CONFIG)
    assert (linha["y"], linha["r"]) == (esperado["y"], esperado["r"])
    assert linha["rodada"] == 1
