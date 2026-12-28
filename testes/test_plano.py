"""Planejador (SPEC 8.4 e "plano de referencia" da SPEC 12)."""

import hashlib
from collections import Counter
from itertools import groupby, permutations

import pytest

from experimento import configuracao, plano

REFERENCIA = "6656447cbf7250ff8dcedcfa5ccfd1225c9d769082411406d02bb2f8b18b84a4"  # REQ-G03
GRUPOS = [  # tabela da SPEC 8.4
    {"base", "adm+blk+cb", "blk+rt", "adm+cb+rt"},
    {"adm+blk", "cb", "adm+rt", "blk+cb+rt"},
    {"adm", "blk+cb", "adm+blk+rt", "cb+rt"},
    {"blk", "adm+cb", "rt", "adm+blk+cb+rt"},
]
MATRIZ = set().union(*GRUPOS)
CENARIOS = {"S0", "SA1", "SA2", "SC1", "SC2", "SC3", "SC4"}


@pytest.fixture(scope="module")
def config():
    return configuracao.carregar()


@pytest.fixture(scope="module")
def testes(config):
    return plano.gerar(config)


def _quartos(testes, bateria):
    """As combinacoes de cada quarto da rodada completa daquela noite, na ordem em que rodam."""
    combinacoes = [c for c, _ in groupby(t.combinacao for t in testes if t.bateria == t.rodada == bateria)]
    assert len(combinacoes) == 16
    return [combinacoes[i:i + 4] for i in range(0, 16, 4)]


def test_req_g03_plano_de_referencia(testes):
    cabecalho, corpo = plano.para_csv(testes).split("\n", 1)
    assert cabecalho == "ordem,bateria,rodada,combinacao,cenario,reinicia"  # REQ-G02
    assert corpo.splitlines()[:3] == ["1,1,1,adm+cb+rt,SC3,1", "2,1,1,adm+cb+rt,SC1,0", "3,1,1,adm+cb+rt,S0,0"]
    assert hashlib.sha256(corpo.encode("utf-8")).hexdigest() == REFERENCIA


def test_req_g01_mesma_semente_mesmo_plano_e_outra_semente_outro_plano(config, testes):
    assert plano.gerar(config) == testes
    assert plano.gerar(config | {"semente": 1}) != testes


def test_req_g01_quantidades(testes):
    assert [t.ordem for t in testes] == list(range(1, 637))
    assert [t.bateria for t in testes] == [b for b in (1, 2, 3, 4) for _ in range(159)]
    for bateria in (1, 2, 3, 4):
        por_rodada = Counter(t.rodada for t in testes if t.bateria == bateria)
        assert por_rodada == {bateria: 112, 5: 28, 0: 19}


def test_req_g01_cada_celula_da_matriz_uma_vez_em_cada_uma_das_5_rodadas(testes):
    celulas = Counter((t.rodada, t.combinacao, t.cenario) for t in testes if t.rodada > 0)
    assert celulas == {(r, c, s): 1 for r in range(1, 6) for c in MATRIZ for s in CENARIOS}


def test_req_g02_complementares_uma_vez_por_bateria_com_rodada_zero(config, testes):
    celulas = Counter((t.bateria, t.combinacao, t.cenario) for t in testes if t.rodada == 0)
    esperadas = [(c, s) for c, dados in config["complementares"].items() for s in dados["cenarios"]]
    assert len(esperadas) == 19
    assert celulas == {(b, c, s): 1 for b in (1, 2, 3, 4) for c, s in esperadas}


def test_req_g01_cada_combinacao_uma_vez_em_cada_quarto_da_noite(testes):
    noites = [_quartos(testes, b) for b in (1, 2, 3, 4)]
    for quarto in range(4):
        assert {c for noite in noites for c in noite[quarto]} == MATRIZ


def test_req_g01_cada_grupo_segue_cada_outro_uma_vez(testes):
    pares = []
    for bateria in (1, 2, 3, 4):
        grupos = [GRUPOS.index(set(quarto)) for quarto in _quartos(testes, bateria)]
        pares += zip(grupos, grupos[1:])
    assert sorted(pares) == sorted(permutations(range(4), 2))


def test_req_g01_cada_tecnica_em_2_das_4_de_cada_grupo(testes):
    rodada_5 = [{t.combinacao for t in testes if t.bateria == b and t.rodada == 5} for b in (1, 2, 3, 4)]
    assert sorted(map(sorted, rodada_5)) == sorted(map(sorted, GRUPOS))
    quartos = [set(q) for b in (1, 2, 3, 4) for q in _quartos(testes, b)]
    for grupo in rodada_5 + quartos:
        for tecnica in ("adm", "blk", "cb", "rt"):
            assert sum(tecnica in combinacao.split("+") for combinacao in grupo) == 2


def test_req_g01_posicao_media_com_e_sem_cada_tecnica_difere_menos_de_2(testes):
    """A SPEC 8.4 da esta conta como conferida."""
    matriz = [t for t in testes if t.rodada > 0]
    for tecnica in ("adm", "blk", "cb", "rt"):
        com = [t.ordem for t in matriz if tecnica in t.combinacao.split("+")]
        sem = [t.ordem for t in matriz if tecnica not in t.combinacao.split("+")]
        assert abs(sum(com) / len(com) - sum(sem) / len(sem)) < 2


def test_req_g02_reinicia_so_no_primeiro_teste_de_cada_combinacao(testes):
    for anterior, atual in zip([None, *testes], testes):
        mudou = anterior is None or (anterior.bateria, anterior.rodada, anterior.combinacao) != (
            atual.bateria, atual.rodada, atual.combinacao)
        assert atual.reinicia == mudou
    assert Counter(t.bateria for t in testes if t.reinicia) == {1: 31, 2: 31, 3: 31, 4: 31}  # SPEC 8.1


def test_req_g04_nomes_dos_testes_do_plano_sao_unicos(testes):
    nomes = {t.id for t in testes}
    assert len(nomes) == 636
    assert {"r1.adm_blk.SC1", "r5.base.S0", "k1.adm60_blk.SC1", "k4.basecurva.L200"} <= nomes
