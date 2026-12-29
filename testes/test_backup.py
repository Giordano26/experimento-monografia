"""Backup: copia o que falta, confere os hashes e nunca apaga (REQ-E12)."""

import copy
import errno
import shutil
from pathlib import Path

import pytest

import campanha_pronta
from bateria_simulada import CONFIG, PLANO, Executor, rodar
from experimento import backup, cli, configuracao
from experimento.campanha import Campanha


@pytest.fixture
def campanha(tmp_path: Path) -> Campanha:
    pronta = campanha_pronta.liberada(tmp_path / "final")
    rodar(pronta.pasta, 1, Executor(), PLANO[:3])
    return pronta


@pytest.fixture
def config(tmp_path: Path) -> dict:
    return copy.deepcopy(CONFIG) | {"backup": {"destino": str(tmp_path / "windows")}}


def conteudo(pasta: Path) -> dict[str, bytes]:
    return {str(p.relative_to(pasta)): p.read_bytes() for p in pasta.rglob("*") if p.is_file()}


def test_req_e12_copia_tudo_confere_e_registra(campanha, config, tmp_path, capsys):
    antes = conteudo(campanha.pasta)
    assert backup.fazer(campanha, config)
    assert conteudo(tmp_path / "windows" / "final") == antes
    registro = campanha.diario()[-1]
    assert (registro["evento"], registro["arquivos"], registro["falhas"]) == ("backup", len(antes), [])
    assert f"{len(antes)} arquivos conferidos" in capsys.readouterr().out


def test_req_e12_a_segunda_vez_so_copia_o_que_falta(campanha, config, monkeypatch):
    backup.fazer(campanha, config)
    rodar(campanha.pasta, 1, Executor(), PLANO[:4])
    copiados = []
    copiar = shutil.copyfile
    monkeypatch.setattr(shutil, "copyfile", lambda de, para: copiados.append(Path(de)) or copiar(de, para))
    assert backup.fazer(campanha, config)
    assert {p.name for p in copiados if "testes" not in p.parts} == {"diario.jsonl"}
    assert {p.parts[-3] for p in copiados if "testes" in p.parts} == {PLANO[3].id}


def test_req_e12_copia_com_hash_errado_e_falha(campanha, config, monkeypatch, capsys):
    antes = conteudo(campanha.pasta)
    monkeypatch.setattr(shutil, "copyfile", lambda de, para: Path(para).write_bytes(b"estragado"))
    assert not backup.fazer(campanha, config)
    assert "BACKUP FALHOU" in capsys.readouterr().out
    assert campanha.diario()[-1]["falhas"]
    depois = conteudo(campanha.pasta)
    depois.pop("diario.jsonl"), antes.pop("diario.jsonl")
    assert depois == antes


def test_req_e12_teste_diferente_da_copia_nao_e_sobrescrito(campanha, config, tmp_path, capsys):
    """Um dos dois estragou depois de gravado. Copiar por cima poderia destruir o unico bom."""
    backup.fazer(campanha, config)
    arquivo = Path("testes") / PLANO[0].id / "tentativa-1" / "c_chamadas.csv.gz"
    bom = (campanha.pasta / arquivo).read_bytes()
    (campanha.pasta / arquivo).write_bytes(b"estragado")
    assert not backup.fazer(campanha, config)
    assert (tmp_path / "windows" / "final" / arquivo).read_bytes() == bom
    assert (campanha.pasta / arquivo).read_bytes() == b"estragado"
    assert "c_chamadas.csv.gz" in capsys.readouterr().out


def test_req_e12_falha_no_meio_nao_apaga_nada_e_a_proxima_termina(campanha, config, monkeypatch, tmp_path, capsys):
    antes = conteudo(campanha.pasta)
    copiar, copias = shutil.copyfile, []

    def disco_cheio(de, para):
        if len(copias) == 5:
            raise OSError(errno.ENOSPC, "No space left on device")
        copias.append(de)
        copiar(de, para)

    monkeypatch.setattr(shutil, "copyfile", disco_cheio)
    assert not backup.fazer(campanha, config)
    saida = capsys.readouterr().out
    assert "BACKUP FALHOU" in saida and "No space left" in saida and "./exp backup" in saida
    assert len(conteudo(tmp_path / "windows")) == 5
    assert conteudo(campanha.pasta).keys() == antes.keys()
    monkeypatch.undo()
    assert backup.fazer(campanha, config)


def test_req_e12_destino_que_nao_existe_e_falha_e_nao_erro(campanha, config, tmp_path, capsys):
    (tmp_path / "windows").write_text("um arquivo no lugar da pasta")
    assert not backup.fazer(campanha, config)
    assert "BACKUP FALHOU" in capsys.readouterr().out


def test_req_e12_teste_pela_metade_nao_vai_para_o_backup(campanha, config, tmp_path):
    _, pasta = campanha.abrir(PLANO[5].id)
    (pasta / "a_pagamentos.csv.gz").write_text("pela metade")
    assert backup.fazer(campanha, config)
    assert not (tmp_path / "windows" / "final" / "em_andamento").exists()


def test_req_e12_comando_backup(monkeypatch, tmp_path, config, capsys):
    monkeypatch.setattr(configuracao, "carregar", lambda: config)
    assert cli.main(["backup"]) == 1
    assert "nada para copiar" in capsys.readouterr().err
    campanha_pronta.preparar(configuracao.pasta_da_campanha(config))
    assert cli.main(["backup"]) == 0
    assert (tmp_path / "windows" / "final" / "plano.csv").exists()
