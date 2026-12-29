"""O que fica no disco: gravacao, leitura e diario (SPEC 8.5)."""

import json
import os
from pathlib import Path

import pytest

from bateria_simulada import PLANO, Executor
from experimento.campanha import CONCLUIDO, Campanha, Situacao
from experimento.execucao import Teste

ID = "r1.base.S0"


@pytest.fixture
def campanha(tmp_path: Path) -> Campanha:
    return Campanha(tmp_path / "campanha", max_refacoes=2)


def gravar(campanha: Campanha, valido: bool = True, violacao: bool = False) -> Path:
    numero, pasta = campanha.abrir(ID)
    teste = Teste(uso="r1", n="1", combinacao="base", cenario="S0", tentativa=numero)
    Executor(invalido=lambda t: not valido, violacao=lambda t: violacao)(teste, pasta)
    return campanha.concluir(ID, numero).pasta


def test_req_e03_ordem_de_gravacao(campanha, monkeypatch):
    passos = []
    fsync, rename = os.fsync, os.rename

    def anotar_fsync(descritor: int) -> None:
        passos.append(("fsync", Path(os.readlink(f"/proc/self/fd/{descritor}")).name))
        fsync(descritor)

    def anotar_rename(de, para) -> None:
        passos.append(("rename", Path(para).name))
        rename(de, para)

    monkeypatch.setattr(os, "fsync", anotar_fsync)
    monkeypatch.setattr(os, "rename", anotar_rename)
    destino = gravar(campanha)

    assert destino == campanha.pasta / "testes" / ID / "tentativa-1"
    assert set(passos[:5]) == {("fsync", n) for n in (
        "a_pagamentos.csv.gz", "b_requisicoes.csv.gz", "c_chamadas.csv.gz", "manifesto.json",
        "recursos.csv.gz")}
    assert passos[5:8] == [("fsync", CONCLUIDO), ("fsync", f"{ID}-1"), ("rename", "tentativa-1")]
    assert ("fsync", ID) in passos[8:]
    assert not list((campanha.pasta / "em_andamento").iterdir())


def test_req_e02_so_conta_com_concluido_e_hashes_certos(campanha):
    assert campanha.situacao(campanha.tentativas(ID)) is Situacao.PENDENTE
    destino = gravar(campanha)
    [tentativa] = campanha.tentativas(ID)
    assert tentativa.defeito is None and tentativa.manifesto["idTeste"] == ID
    assert campanha.situacao([tentativa]) is Situacao.VALIDO
    assert set(json.loads((destino / CONCLUIDO).read_text())["sha256"]) == {
        "a_pagamentos.csv.gz", "b_requisicoes.csv.gz", "c_chamadas.csv.gz", "manifesto.json",
        "recursos.csv.gz"}


@pytest.mark.parametrize("estragar, motivo", [
    (lambda p: (p / "c_chamadas.csv.gz").write_text("outro"), "c_chamadas.csv.gz"),
    (lambda p: (p / "c_chamadas.csv.gz").unlink(), "c_chamadas.csv.gz"),
    (lambda p: (p / "a_mais.txt").write_text("x"), "a_mais.txt"),
    (lambda p: (p / "manifesto.json").write_text("{"), "manifesto.json"),
    (lambda p: (p / CONCLUIDO).unlink(), "falta o CONCLUIDO.json"),
    (lambda p: (p / CONCLUIDO).write_text('{"sha2'), "CONCLUIDO.json ilegivel"),
])
def test_req_e02_arquivo_corrompido_depois_de_concluido_e_detectado(campanha, estragar, motivo):
    destino = gravar(campanha)
    estragar(destino)
    [tentativa] = campanha.tentativas(ID)
    assert motivo in tentativa.defeito and tentativa.manifesto is None
    assert campanha.situacao([tentativa]) is Situacao.PENDENTE
    assert gravar(campanha).name == "tentativa-2", "a pasta estragada tem de ficar onde esta"
    assert campanha.situacao(campanha.tentativas(ID)) is Situacao.VALIDO


def test_req_e06_estados_do_teste(campanha):
    vistos = []
    for _ in range(3):
        gravar(campanha, valido=False)
        vistos.append(campanha.situacao(campanha.tentativas(ID)))
    assert vistos == [Situacao.REFAZER, Situacao.REFAZER, Situacao.FALHOU]
    assert [t.numero for t in campanha.tentativas(ID)] == [1, 2, 3]  # REQ-E07: toda tentativa fica guardada


def test_req_e06_valido_depois_de_invalido(campanha):
    gravar(campanha, valido=False)
    gravar(campanha)
    assert campanha.situacao(campanha.tentativas(ID)) is Situacao.VALIDO


def test_req_m04_violacao_nao_conta_como_valido_nem_como_invalido(campanha):
    gravar(campanha, violacao=True)
    [tentativa] = campanha.tentativas(ID)
    assert tentativa.violacoes == {"duplicidade": 1}
    assert campanha.situacao([tentativa]) is Situacao.PENDENTE


def test_req_e04_interrompidos_saem_de_em_andamento_e_nada_se_perde(campanha):
    for vez in (1, 2):
        numero, pasta = campanha.abrir(ID)
        assert numero == 1, "interrupcao nao conta como tentativa"
        (pasta / "a_pagamentos.csv.gz").write_text(f"vez {vez}")
        assert campanha.recolher_interrompidos() == [f"{ID}-1"]
    guardados = sorted((campanha.pasta / "interrompidos").glob("*/a_pagamentos.csv.gz"))
    assert [g.read_text() for g in guardados] == ["vez 1", "vez 2"]
    assert campanha.recolher_interrompidos() == []


def test_diario_sobrevive_a_uma_linha_cortada(campanha):
    campanha.registrar("inicio", bateria=1)
    with (campanha.pasta / "diario.jsonl").open("a") as arquivo:
        arquivo.write('{"quando": "2027-01-0')
    campanha.registrar("inicio", bateria=2)
    assert [(e["evento"], e["bateria"]) for e in campanha.diario()] == [("inicio", 1), ("inicio", 2)]


def test_pastas_da_campanha_nao_dependem_do_plano():
    assert len({t.id for t in PLANO}) == 636
