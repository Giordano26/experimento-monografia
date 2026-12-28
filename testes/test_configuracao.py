"""config.yml sem chave a mais nem a menos, combinacoes, nomes de pasta e o x de cada teste (REQ-F01, F02, G04)."""

import copy
import json

import pytest
import yaml

from experimento import cli, configuracao
from experimento.configuracao import ConfiguracaoInvalida

CONFIG = configuracao.carregar()


def carregar_alterado(tmp_path, alterar) -> dict:
    config = copy.deepcopy(CONFIG)
    alterar(config)
    arquivo = tmp_path / "config.yml"
    arquivo.write_text(yaml.safe_dump(config), encoding="utf-8")
    return configuracao.carregar(arquivo)


@pytest.mark.parametrize("alterar, chave", [
    (lambda c: c.update(inventada=1), "inventada"),
    (lambda c: c["gateway"]["retry"].update(tentativa=3), "gateway.retry.tentativa"),
    (lambda c: c["cenarios"].update(SC5=c["cenarios"]["SC4"]), "cenarios.SC5"),
    (lambda c: c["cenarios"]["S0"].update(recuperacao=30), "cenarios.S0.recuperacao"),
    (lambda c: c["cenarios"]["SC1"]["c"].update(atraso_ms=1), "cenarios.SC1.c.atraso_ms"),
])
def test_req_f01_chave_desconhecida_e_erro(tmp_path, alterar, chave):
    with pytest.raises(ConfiguracaoInvalida, match=f"desconhecida: {chave}$"):
        carregar_alterado(tmp_path, alterar)


@pytest.mark.parametrize("alterar, chave", [
    (lambda c: c.pop("semente"), "semente"),
    (lambda c: c["gateway"]["admissao"].pop("fila"), "gateway.admissao.fila"),
    (lambda c: c["cenarios"].pop("SA2"), "cenarios.SA2"),
    (lambda c: c["cenarios"]["SC2"]["c"].pop("rede_ms"), "cenarios.SC2.c.rede_ms"),
    (lambda c: c["complementares"]["cb@50"].pop("troca"), "complementares.cb@50.troca"),
    (lambda c: c.update(metrica=None), "metrica.slo_ms"),
])
def test_req_f01_chave_ausente_e_erro(tmp_path, alterar, chave):
    with pytest.raises(ConfiguracaoInvalida, match=f"ausente: {chave}"):
        carregar_alterado(tmp_path, alterar)


def test_req_f01_troca_de_parametro_que_nao_existe_e_erro(tmp_path):
    with pytest.raises(ConfiguracaoInvalida, match="admissao.limit"):
        carregar_alterado(tmp_path, lambda c: c["complementares"]["adm@60"].update(troca={"admissao.limit": 60}))


def test_req_f01_o_config_yml_do_projeto_passa():
    assert configuracao.carregar()["versao_spec"] == "1.0"


# --- combinacoes ---

@pytest.mark.parametrize("nome, profiles", [
    ("base", []),
    ("adm+blk", ["admissao", "bulkhead"]),
    ("adm+blk+cb+rt", ["admissao", "bulkhead", "circuit-breaker", "retry"]),
])
def test_req_t01_combinacao_da_matriz_so_muda_os_profiles(nome, profiles):
    assert configuracao.combinacao(CONFIG, nome) == (profiles, CONFIG)


def test_req_t01_complementar_troca_so_o_seu_parametro():
    profiles, config = configuracao.combinacao(CONFIG, "adm+blk+cb@50+rt")
    assert profiles == ["admissao", "bulkhead", "circuit-breaker", "retry"]
    assert config["gateway"]["circuit_breaker"]["limiar_pct"] == 50
    config["gateway"]["circuit_breaker"]["limiar_pct"] = CONFIG["gateway"]["circuit_breaker"]["limiar_pct"]
    assert config == CONFIG
    assert CONFIG["gateway"]["circuit_breaker"]["limiar_pct"] == 30, "a troca vazou para as outras combinacoes"


def test_req_t01_curva_e_a_combinacao_da_matriz():
    assert configuracao.combinacao(CONFIG, "base@curva") == ([], CONFIG)


@pytest.mark.parametrize("nome", ["blk+adm", "adm+adm", "cb@40", "", "adm+xyz"])
def test_combinacao_desconhecida_e_erro(nome):
    with pytest.raises(ConfiguracaoInvalida, match="combinacao desconhecida"):
        configuracao.combinacao(CONFIG, nome)


def test_req_f01_config_esperada_de_b_so_mostra_as_tecnicas_ligadas():
    g = CONFIG["gateway"]
    simples = {k: v for k, v in g.items() if not isinstance(v, dict)}
    assert configuracao.config_esperada_de_b(CONFIG, []) == {"profiles": [], **simples}
    assert configuracao.config_esperada_de_b(CONFIG, ["admissao", "circuit-breaker"]) == {
        "profiles": ["admissao", "circuit-breaker"], **simples,
        "admissao": g["admissao"], "circuit_breaker": g["circuit_breaker"]}


# --- nomes ---

@pytest.mark.parametrize("uso, combinacao, cenario, esperado", [
    ("r1", "adm+blk", "SC1", "r1.adm_blk.SC1"),
    ("k1", "adm@60+blk", "SC1", "k1.adm60_blk.SC1"),
    ("k4", "adm+blk+cb@50+rt", "SC4", "k4.adm_blk_cb50_rt.SC4"),
    ("ref-b1-ini", "blk", "SA1", "ref-b1-ini.blk.SA1"),
    ("ensaio", "base", "S0", "ensaio.base.S0"),
])
def test_req_g04_nomes_de_pasta(uso, combinacao, cenario, esperado):
    assert configuracao.id_teste(uso, combinacao, cenario) == esperado


def test_req_g04_nomes_nao_se_repetem():
    nomes = {configuracao.id_teste("k1", c, "SC1") for c in CONFIG["complementares"]}
    assert len(nomes) == len(CONFIG["complementares"])


# --- x ---

def test_req_f02_x_vem_da_calibracao(tmp_path):
    arquivo = tmp_path / "calibracao.json"
    arquivo.write_text(json.dumps({"x": 277}))
    assert configuracao.x_em_uso(CONFIG, arquivo) == 277


def test_req_f02_sem_calibracao_so_o_nominal_pedido_de_proposito(tmp_path):
    assert configuracao.x_em_uso(CONFIG, None) == CONFIG["capacidade"]["x_nominal"]
    with pytest.raises(ConfiguracaoInvalida, match="calibracao"):
        configuracao.x_em_uso(CONFIG, tmp_path / "calibracao.json")


def test_req_f01_o_comando_mostra_o_erro_sem_rastro(monkeypatch, capsys):
    def invalida() -> None:
        raise ConfiguracaoInvalida("chave ausente: semente")

    monkeypatch.setattr(configuracao, "carregar", invalida)
    assert cli.main(["construir"]) == 1
    assert capsys.readouterr().err == "chave ausente: semente\n"
