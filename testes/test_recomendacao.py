"""Quem serve em cada cenario e o que se recomenda (SPEC 9.8, REQ-N13)."""

import pytest

from analise import recomendacao
from analise.medidas import Medidas
from campanha_sintetica import CONFIG, DELTA, NAO_VOLTOU, retirar, tabela, trocar
from experimento import configuracao

TODAS = recomendacao.COMBINACOES
SAIDA = "saída"


def recomendadas(dados) -> dict[str, list[dict]]:
    linhas: dict[str, list[dict]] = {}
    for linha in recomendacao.recomendacoes(Medidas(dados), DELTA):
        linhas.setdefault(linha["situacao"], []).append(linha)
    return linhas


def nomes(dados, situacao: str) -> list[str]:
    return [linha["recomendada"] for linha in recomendadas(dados)[situacao]]


def zerar(metrica: str, valor: float = 0.0):
    dados = tabela()
    dados[metrica] = valor
    return dados


def test_req_n13_sao_as_16_combinacoes_da_matriz():
    assert len(set(TODAS)) == 16
    for nome in TODAS:
        configuracao.combinacao(CONFIG, nome)


def test_req_n13_recomendacao_por_cobertura():
    linhas = recomendadas(zerar("r"))[SAIDA]
    assert [(linha["recomendada"], linha["serve_em"]) for linha in linhas] == [("blk+rt", "3 de 4")]
    assert linhas[0]["texto"] == "blk+rt: serve em 3 de 4; exceto em SC2, onde perde 0,75"
    assert (linhas[0]["maior_arrependimento"], linhas[0]["cenario_do_maior"]) == (0.75, "SC2")
    assert (linhas[0]["maior_arrependimento_base"], linhas[0]["cenario_do_maior_base"]) == (0.27, "SC1")
    assert linhas[0]["confianca"] == "alta"


def test_req_n13_previsao_da_spec_9_8():
    medido = {situacao: nomes(tabela(), situacao) for situacao in recomendadas(tabela())}
    assert medido == {"S0": ["base"], "SA1": ["blk"], "SA2": ["blk"], "SC1": ["blk"], "SC2": ["base"], "SC3": ["rt"],
                      "SC4": ["blk+rt"], "entrada": ["blk"], "saída": ["blk+rt"], "desconhecida": ["blk+rt"]}
    texto = recomendadas(tabela())
    assert texto["entrada"][0]["texto"] == "blk: recomendada para a origem"
    assert texto["desconhecida"][0]["texto"] == "blk+rt: serve em 6 de 7; exceto em SC2, onde perde 0,75"


# Em SA1, as que servem com menos tecnicas sao adm e blk. Cada caso iguala os criterios anteriores.

def empate_em_sc1(**valores: tuple[float | None, float | None]):
    """adm e blk em SC1, com os valores dados na ordem (adm, blk). O resto fica igual."""
    dados = tabela()
    for metrica, padrao in (("r", 0.0), ("consultas_no_prazo", 1.0), ("tempo_de_recuperacao_s", 0.0)):
        for combinacao, valor in zip(("adm", "blk"), valores.get(metrica, (padrao, padrao))):
            dados = trocar(dados, metrica, combinacao, "SC1", valor)
    return dados


@pytest.mark.parametrize("valores, esperado", [
    ({"r": (0.0, 0.06), "consultas_no_prazo": (0.5, 1.0)}, ["adm"]),
    ({"r": (0.0, 0.05), "consultas_no_prazo": (0.5, 1.0)}, ["blk"]),
    ({"consultas_no_prazo": (0.95, 1.0), "tempo_de_recuperacao_s": (0.0, 10.0)}, ["adm"]),
    ({"tempo_de_recuperacao_s": (NAO_VOLTOU, 100.0)}, ["blk"]),
    ({"tempo_de_recuperacao_s": (0.0, 5.0)}, ["adm", "blk"]),
    ({"tempo_de_recuperacao_s": (NAO_VOLTOU, NAO_VOLTOU)}, ["adm", "blk"])])
def test_req_n13_cada_desempate_na_ordem(valores, esperado):
    assert nomes(empate_em_sc1(**valores), "SC1") == esperado


def test_req_n13_menos_tecnicas_vem_antes_de_tudo():
    dados = trocar(tabela(), "r", "blk", "SC1", 0.5)
    dados = trocar(dados, "r", "adm", "SC1", 0.5)
    assert nomes(dados, "SC1") == ["blk"]  # as de duas tecnicas tem r = 0


def test_req_n13_na_origem_o_desempate_usa_o_pior_valor():
    # adm e blk servem em SA1 e SA2. O pior r de blk vem de SA2.
    dados = trocar(tabela(), "r", "blk", "SA2", 0.3)
    assert nomes(dados, "entrada") == ["adm"]


def test_req_n13_empatadas_em_cenarios_diferentes_saem_todas():
    # cb+rt passa a servir em SC2, SC3 e SC4; blk+rt serve em SC1, SC3 e SC4. r nao desempata.
    dados = trocar(tabela(), "y", "cb+rt", "SC4", 0.76)
    dados = trocar(dados, "r", "cb+rt", "SC4", 0.5)
    linhas = recomendadas(dados)[SAIDA]
    assert [linha["texto"] for linha in linhas] == [
        "blk+rt: serve em 3 de 4; exceto em SC2, onde perde 0,75",
        "cb+rt: serve em 3 de 4; exceto em SC1, onde perde 0,23"]


def test_req_n13_na_origem_so_entra_quem_serve_em_s0():
    dados = trocar(tabela(), "y", "blk", "S0", 0.9)
    assert nomes(dados, "entrada") == ["adm"]
    assert nomes(dados, "SA1") == ["blk"]  # por situacao, S0 nao conta


def test_req_n13_duas_excecoes_na_mesma_linha():
    # Em SC1, so adm passa a servir: blk+rt perde ali tambem.
    dados = tabela()
    for combinacao in TODAS:
        dados = trocar(dados, "y", combinacao, "SC1", 0.5 if combinacao == "adm" else 0.0)
    for combinacao in TODAS:
        if combinacao not in ("blk+rt", "base"):
            dados = trocar(dados, "y", combinacao, "SC3", 0.5)
    linha = next(linha for linha in recomendadas(dados)[SAIDA] if linha["recomendada"] == "blk+rt")
    assert linha["texto"] == "blk+rt: serve em 2 de 4; exceto em SC1, onde perde 0,50, e em SC2, onde perde 0,75"


def test_req_n13_confianca_inconclusiva_mostra_as_alternativas():
    # r medio de blk em SC1 = 0,06: adm ganha. Sem a rodada 1, r = 0 e as consultas decidem por blk.
    linha = recomendadas(trocar(tabela(), "r", "blk", "SC1", {1: 0.3}))["SC1"][0]
    assert linha["recomendada"] == "adm"
    assert linha["confianca"] == "inconclusiva"
    assert linha["alternativas"] == "sem a rodada 1: blk"


def test_req_n06_teste_que_falhou_tira_a_rodada_das_16():
    dados = trocar(retirar(tabela(), "cb+rt", "SA1", 2), "y", "base", "SA1", {2: 1.0})
    linhas = {(c["cenario"], c["combinacao"]): c for c in recomendacao.combinacoes(Medidas(dados), DELTA)}
    assert linhas["SA1", "base"]["rodadas"] == "1 3 4 5"
    assert linhas["SA1", "base"]["y_media"] == pytest.approx(0.02)
    assert linhas["SA2", "base"]["n"] == 5


def test_req_n06_sem_3_rodadas_o_cenario_e_a_origem_ficam_sem_recomendacao():
    medido = recomendadas(retirar(tabela(), "cb+rt", "SA1", 1, 2, 3))
    for situacao in ("SA1", "entrada", "desconhecida"):
        assert [linha["recomendada"] for linha in medido[situacao]] == ["não classificada"]
    assert [linha["recomendada"] for linha in medido[SAIDA]] == ["blk+rt"]


def test_req_n04_combinacoes_mostra_quem_serve_e_quem_evitar():
    dados = trocar(tabela(), "tempo_de_recuperacao_s", "cb", "SC1", {1: NAO_VOLTOU})
    dados = trocar(dados, "y", "blk", "SC2", {1: 0.20, 2: 0.30})
    linhas = {(c["cenario"], c["combinacao"]): c for c in recomendacao.combinacoes(Medidas(dados), DELTA)}
    assert len(linhas) == 112
    blk = linhas["SC2", "blk"]
    assert (blk["y_media"], blk["y_min"], blk["y_max"]) == (pytest.approx(0.25), 0.20, 0.30)
    assert (blk["arrependimento"], blk["serve"], blk["abaixo_da_base"]) == (0.75, "não", "sim")
    assert (linhas["SC2", "base"]["serve"], linhas["SC2", "base"]["abaixo_da_base"]) == ("sim", "não")
    assert (linhas["SC1", "cb"]["recuperacao_s"], linhas["SC1", "cb"]["voltou"]) == (5.0, "4 de 5")
    assert (linhas["SC1", "base"]["recuperacao_s"], linhas["SC1", "base"]["voltou"]) == ("não voltou", "0 de 5")
    assert linhas["SC2", "blk"]["recuperacao_s"] is None


def test_req_n13_diferenca_igual_a_delta_ainda_serve_e_nao_fica_abaixo_da_base():
    dados = trocar(trocar(tabela(), "y", "blk", "SC1", .22), "y", "adm", "S0", .95)
    linhas = {(li["cenario"], li["combinacao"]): li for li in recomendacao.combinacoes(Medidas(dados), DELTA)}
    assert linhas["SC1", "blk"]["serve"] == "sim"
    assert linhas["S0", "adm"]["abaixo_da_base"] == "não"
