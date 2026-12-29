"""Hash da configuracao, bloqueio das baterias e liberacao (REQ-F03, X01, X03, X05)."""

import copy
import dataclasses
import json

import pytest

import campanha_pronta
from bateria_simulada import CONFIG
from campanha_pronta import PROJETO
from experimento import cli, configuracao, liberacao
from experimento.liberacao import Projeto
from experimento.travas import Recusa

REVISADO = lambda _: "revisado"  # noqa: E731
OUTRO_COMMIT = dataclasses.replace(PROJETO, commit="b" * 40)


def com_arquivo_mudado(nome: str) -> Projeto:
    return dataclasses.replace(PROJETO, sha256=PROJETO.sha256 | {nome: "0" * 64})


# --- REQ-F03 ---

def _hash(**troca) -> str:
    itens = {"config": CONFIG, "calibracao": b'{"x": 280}', "plano": b"ordem\n1\n", "commit": PROJETO.commit,
             "imagens": PROJETO.imagens}
    return liberacao.hash_da_configuracao(**itens | troca)


def test_req_f03_hash_muda_com_um_byte_de_qualquer_item():
    config = copy.deepcopy(CONFIG)
    config["gateway"]["bulkhead"]["limite"] = 41
    outros = [_hash(config=config), _hash(calibracao=b'{"x": 281}'), _hash(plano=b"ordem\n2\n"),
              _hash(commit="b" + PROJETO.commit[1:])]
    outros += [_hash(imagens=PROJETO.imagens | {parte: "sha256:outra"}) for parte in PROJETO.imagens]
    assert len({_hash(), *outros}) == 9


def test_req_f03_hash_nao_depende_da_ordem_das_chaves():
    assert _hash(config=dict(reversed(CONFIG.items())), imagens=dict(reversed(PROJETO.imagens.items()))) == _hash()
    assert len(_hash()) == 64


def test_req_f03_projeto_de_verdade_tem_commit_e_os_quatro_arquivos(monkeypatch):
    monkeypatch.setattr(liberacao.execucao, "imagens_construidas", lambda config: PROJETO.imagens)
    lido = liberacao.ler_projeto(CONFIG)
    assert len(lido.commit) == 40 and lido.imagens == PROJETO.imagens
    assert set(lido.sha256) == {"config.yml", "compose.yml", "gerador/gerador.js", "experimento/criterios.py"}


# --- REQ-X01: baterias bloqueadas ---

def test_req_x01_bloqueada_sem_preparacao_ou_com_ela_pela_metade(tmp_path):
    assert "./exp preparar" in liberacao.bloqueio(tmp_path, CONFIG, PROJETO)
    campanha_pronta.preparar(tmp_path, completa=False)
    assert "./exp preparar" in liberacao.bloqueio(tmp_path, CONFIG, PROJETO)


def test_req_x01_bloqueada_ate_liberar(tmp_path):
    campanha_pronta.preparar(tmp_path)
    motivo = liberacao.bloqueio(tmp_path, CONFIG, PROJETO)
    assert "revisao" in motivo
    assert f"./exp liberar --hash {liberacao.hash_atual(tmp_path, CONFIG, PROJETO)}" in motivo
    campanha_pronta.liberada(tmp_path)
    assert liberacao.bloqueio(tmp_path, CONFIG, PROJETO) is None


@pytest.mark.parametrize("projeto, texto", [
    (com_arquivo_mudado("config.yml"), "config.yml"),
    (com_arquivo_mudado("gerador/gerador.js"), "gerador/gerador.js"),
    (dataclasses.replace(PROJETO, imagens=PROJETO.imagens | {"gateway": "sha256:outra"}), "imagem gateway"),
    (dataclasses.replace(PROJETO, sem_registro=(" M experimento/validade.py",)), "experimento/validade.py"),
    (OUTRO_COMMIT, "commit"),
])
def test_req_x03_mudanca_depois_da_liberacao_bloqueia_tudo(tmp_path, projeto, texto):
    campanha_pronta.liberada(tmp_path)
    motivo = liberacao.bloqueio(tmp_path, CONFIG, projeto)
    assert "bloqueadas" in motivo and texto in motivo and "Proximo passo" in motivo


def test_req_x01_parametro_mudado_bloqueia(tmp_path):
    campanha_pronta.liberada(tmp_path)
    config = copy.deepcopy(CONFIG)
    config["semente"] += 1
    assert "bloqueadas" in liberacao.bloqueio(tmp_path, config, PROJETO)


@pytest.mark.parametrize("arquivo", ["calibracao.json", "plano.csv"])
def test_req_x03_arquivo_da_preparacao_mudado_bloqueia_e_nao_se_libera_de_novo(tmp_path, arquivo):
    campanha = campanha_pronta.liberada(tmp_path)
    (tmp_path / arquivo).write_bytes((tmp_path / arquivo).read_bytes() + b"\n")
    assert arquivo in liberacao.bloqueio(tmp_path, CONFIG, PROJETO)
    novo = liberacao.hash_atual(tmp_path, CONFIG, PROJETO)
    with pytest.raises(Recusa, match=arquivo):
        liberacao.liberar(campanha, CONFIG, PROJETO, novo, "motivo", REVISADO)


# --- liberar ---

def _liberar(campanha, projeto=PROJETO, hash_=None, motivo=None, ler=REVISADO) -> None:
    hash_ = hash_ or liberacao.hash_atual(campanha.pasta, CONFIG, projeto)
    liberacao.liberar(campanha, CONFIG, projeto, hash_, motivo, ler)


@pytest.mark.parametrize("troca, texto", [
    ({"hash_": "f" * 64}, "hash"),
    ({"projeto": dataclasses.replace(PROJETO, sem_registro=("?? novo.py",))}, "novo.py"),
    ({"projeto": com_arquivo_mudado("compose.yml")}, "compose.yml"),
    ({"projeto": OUTRO_COMMIT}, "--motivo"),
    ({"ler": lambda _: "sim"}, "revisado"),
])
def test_req_x01_liberar_recusa(tmp_path, troca, texto):
    campanha = campanha_pronta.preparar(tmp_path)
    with pytest.raises(Recusa, match=texto):
        _liberar(campanha, **troca)
    assert not (tmp_path / "liberacao.json").exists() and campanha.diario() == []


def test_req_x01_liberar_recusa_preparacao_incompleta(tmp_path):
    campanha = campanha_pronta.preparar(tmp_path, completa=False)
    with pytest.raises(Recusa, match="preparacao"):
        liberacao.liberar(campanha, CONFIG, PROJETO, "x", None, REVISADO)


def test_req_x01_liberar_grava_e_registra(tmp_path, capsys):
    campanha = campanha_pronta.preparar(tmp_path)
    _liberar(campanha)
    gravada = json.loads((tmp_path / "liberacao.json").read_text())
    assert gravada["hash"] == liberacao.hash_atual(tmp_path, CONFIG, PROJETO)
    assert [e["evento"] for e in campanha.diario()] == ["liberacao"]
    assert "./exp bateria 1" in capsys.readouterr().out
    _liberar(campanha, ler=lambda _: pytest.fail("ja estava liberada"))
    assert len(campanha.diario()) == 1


def test_req_x03_correcao_que_nao_toca_a_medicao_exige_motivo_e_vai_ao_diario(tmp_path):
    campanha = campanha_pronta.liberada(tmp_path)
    with pytest.raises(Recusa, match="--motivo"):
        _liberar(campanha, OUTRO_COMMIT)
    with pytest.raises(Recusa, match="--motivo"):
        _liberar(campanha, OUTRO_COMMIT, motivo="  ")
    _liberar(campanha, OUTRO_COMMIT, motivo="texto do relatorio")
    assert liberacao.bloqueio(tmp_path, CONFIG, OUTRO_COMMIT) is None
    ultima = campanha.diario()[-1]
    assert (ultima["evento"], ultima["motivo"], ultima["commit"]) == (
        "liberacao", "texto do relatorio", OUTRO_COMMIT.commit)
    # Voltar ao commit antigo tambem e mudanca depois da liberacao
    assert liberacao.bloqueio(tmp_path, CONFIG, PROJETO)
    with pytest.raises(Recusa, match="--motivo"):
        _liberar(campanha)


# --- REQ-X05 ---

def _construir(monkeypatch) -> tuple[int, list]:
    chamados = []
    monkeypatch.setattr(cli.subprocess, "run", lambda comando, **_: chamados.append(comando)
                        or cli.subprocess.CompletedProcess(comando, 0))
    return cli.main(["construir"]), chamados


def test_req_x05_construir_recusa_com_a_campanha_liberada(monkeypatch, capsys):
    campanha_pronta.liberada(configuracao.pasta_da_campanha(CONFIG))
    codigo, chamados = _construir(monkeypatch)
    assert codigo == 1 and chamados == []
    assert "outro ID" in capsys.readouterr().err


@pytest.mark.parametrize("completa, avisa", [(True, True), (False, False)])
def test_req_x05_construir_avisa_se_ha_preparacao_concluida(monkeypatch, capsys, completa, avisa):
    campanha_pronta.preparar(configuracao.pasta_da_campanha(CONFIG), completa)
    codigo, chamados = _construir(monkeypatch)
    assert codigo == 0 and len(chamados) == 3
    assert ("refeita" in capsys.readouterr().out) == avisa
