"""Conferencia do inicio e referencia do fim da noite, com maquina e executor simulados (SPEC 11.3)."""

import dataclasses
import json
from datetime import datetime, timedelta

import pytest

from bateria_simulada import Executor
from campanha_pronta import PROJETO
from experimento import travas
from experimento.bateria import Fim
from experimento.campanha import CONCLUIDO
from experimento.execucao import TesteInterrompido
from experimento.maquina import Item
from noite_simulada import Noite, config, ctrl_c, pasta, plano_curto, pronta, proximo  # noqa: F401

INICIO = ["ref-b1-ini.base.S0", "ref-b1-ini.blk.SA1"]
FIM = "ref-b1-fim.blk.SA1"


def nada(*_):
    pytest.fail("rodou um teste da bateria")


def ids(noite: Noite) -> list[str]:
    return [t.id for t in noite.referencias.testes]


def envelhecer(noite: Noite, horas: float) -> None:
    """Muda a hora das conferencias anotadas no diario."""
    arquivo = noite.pasta / "diario.jsonl"
    eventos = [json.loads(linha) for linha in arquivo.read_text().splitlines()]
    for e in eventos:
        if e["evento"] == "conferencia":
            e["quando"] = (datetime.now().astimezone() - timedelta(hours=horas)).isoformat(timespec="seconds")
    arquivo.write_text("".join(json.dumps(e) + "\n" for e in eventos))


def test_spec_11_3_noite_boa_faz_os_tres_passos_e_repete_o_terceiro_no_fim(pronta, capsys):
    assert pronta.rodar().fim is Fim.TERMINOU
    assert ids(pronta) == [*INICIO, FIM]
    assert all(t.n == "ref" and t.reinicia and t.bateria == 1 for t in pronta.referencias.testes)
    assert "PODE RODAR" in capsys.readouterr().out


def test_spec_11_3_testes_da_conferencia_ficam_em_conferencias_e_nao_contam(pronta):
    resultado = pronta.rodar()
    assert "2 testes: 2 validos" in resultado.mensagem
    pastas = sorted((pronta.pasta / "conferencias").iterdir())
    assert sorted(p.name.split(".", 1)[1] for p in pastas) == sorted(f"{i}-1" for i in [*INICIO, FIM])
    assert all((p / CONCLUIDO).exists() and datetime.strptime(p.name.split(".")[0], "%Y%m%d-%H%M%S") for p in pastas)
    assert not list((pronta.pasta / "testes").glob("ref-*"))


@pytest.mark.parametrize("item", [Item("Energia", "na bateria", "na tomada", False, "Ligue o computador na tomada."),
                                  Item("Energia", "nao consegui ler", "na tomada", False, "Confira a mao.")])
def test_spec_11_3_maquina_reprovada_da_nao_rode_sem_rodar_teste_nenhum(pronta, item):
    pronta.maquina = [item]
    resultado = pronta.rodar(executar=nada)
    assert resultado.fim is Fim.NAO_RODE and "NÃO RODE" in resultado.mensagem
    assert item.o_que_fazer in resultado.mensagem and ids(pronta) == []
    assert "./exp bateria 1" in proximo(pronta.status())


def test_spec_11_3_hash_que_muda_depois_da_confirmacao_da_nao_rode(pronta):
    def mudar_e_confirmar(_):
        pronta.projeto = dataclasses.replace(PROJETO, commit="b" * 40)
        return "rodar"

    resultado = pronta.rodar(executar=nada, ler=mudar_e_confirmar)
    assert resultado.fim is Fim.NAO_RODE and "Hash da configuracao" in resultado.mensagem and ids(pronta) == []


@pytest.mark.parametrize("medidas, trecho", [
    ({"y": 0.989}, "99% dos pagamentos"),
    ({"y": float("nan")}, "99% dos pagamentos"),
    ({"latencia_p50_ms": 110 * 1.151}, "latencia p50"),
    ({"latencia_p50_ms": 110 * 0.849}, "latencia p50"),
    ({"latencia_p50_ms": float("nan")}, "latencia p50"),
    ({"vazao_util": 280 * 1.051}, "vazao util"),
    ({"vazao_util": 280 * 0.949}, "vazao util")])
def test_spec_11_3_referencia_fora_da_faixa_da_nao_rode(pronta, medidas, trecho):
    pronta.medidas |= medidas
    resultado = pronta.rodar(executar=nada)
    assert resultado.fim is Fim.NAO_RODE and trecho in resultado.mensagem
    assert ids(pronta) == (INICIO if "vazao_util" in medidas else INICIO[:1])


def test_spec_11_3_referencia_na_faixa_passa(pronta):
    pronta.medidas = {"y": 0.99, "latencia_p50_ms": 110 * 1.149, "vazao_util": 280 * 0.951}
    assert pronta.rodar().fim is Fim.TERMINOU


def test_spec_11_3_referencia_invalida_ou_que_cai_da_nao_rode(pronta):
    pronta.referencias = Executor(invalido=lambda t: True)
    resultado = pronta.rodar(executar=nada)
    assert resultado.fim is Fim.NAO_RODE and "VAL03" in resultado.mensagem

    def cair(teste, pasta):
        raise TesteInterrompido("C nao respondeu")
    pronta.referencias = cair
    resultado = pronta.rodar(executar=nada)
    assert resultado.fim is Fim.NAO_RODE and "C nao respondeu" in resultado.mensagem
    pronta.referencias = Executor()
    assert pronta.rodar().fim is Fim.TERMINOU, "a queda nao pode travar a chamada seguinte"


def test_spec_11_3_retomada_recente_so_faz_o_passo_1(pronta, capsys):
    pronta.rodar(limite_horas=0.01)
    pronta.referencias.testes.clear()
    capsys.readouterr()
    assert pronta.rodar().fim is Fim.TERMINOU
    assert ids(pronta) == [FIM]
    assert "PODE RODAR" in capsys.readouterr().out


def test_spec_11_3_retomada_recente_ainda_confere_a_maquina(pronta):
    pronta.rodar(limite_horas=0.01)
    pronta.maquina = [Item("Energia", "na bateria", "na tomada", False, "Ligue.")]
    assert pronta.rodar(executar=nada).fim is Fim.NAO_RODE


@pytest.mark.parametrize("horas, repete", [(2.9, False), (3.0, True), (-1.0, True)])
def test_spec_11_3_conferencia_vale_menos_de_tres_horas(pronta, horas, repete):
    pronta.rodar(limite_horas=0.01)
    envelhecer(pronta, horas)
    pronta.referencias.testes.clear()
    pronta.rodar()
    assert ids(pronta) == ([*INICIO, FIM] if repete else [FIM])


def test_spec_11_3_conferencia_reprovada_ou_de_outra_bateria_nao_dispensa(pronta):
    pronta.medidas["vazao_util"] = 1.0
    pronta.rodar(executar=nada)
    pronta.medidas["vazao_util"] = 280.0
    pronta.referencias.testes.clear()
    pronta.rodar()
    assert ids(pronta) == [*INICIO, FIM]
    assert [t.tentativa for t in pronta.referencias.testes] == [2, 2, 1]
    pronta.referencias.testes.clear()
    pronta.rodar(2)
    assert ids(pronta) == ["ref-b2-ini.base.S0", "ref-b2-ini.blk.SA1", "ref-b2-fim.blk.SA1"]


def test_spec_11_3_bateria_terminada_nao_faz_conferencia(pronta):
    pronta.rodar()
    pronta.referencias.testes.clear()
    assert pronta.rodar().fim is Fim.JA_TERMINADA and ids(pronta) == []


def test_req_e10_pausa_na_conferencia_para_antes_do_teste_seguinte(pronta):
    def pausar(teste, pasta, executor=Executor()):
        executor(teste, pasta)
        travas.pedir_pausa()
    pronta.referencias = pausar
    assert pronta.rodar(executar=nada).fim is Fim.PAUSADA


def test_req_e10_pausa_no_ultimo_teste_dispensa_a_referencia_do_fim(pronta):
    def pausar(teste, pasta, executor=Executor()):
        executor(teste, pasta)
        if teste.ordem == 2:
            ctrl_c()
    assert pronta.rodar(executar=pausar).fim is Fim.TERMINOU
    assert ids(pronta) == INICIO


def _so_no_fim(fazer):
    def executar(teste, pasta, executor=Executor()):
        if teste.id == FIM:
            fazer(pasta)
        executor(teste, pasta)
    return executar


def test_spec_11_3_referencia_do_fim_fora_da_faixa_avisa_e_nao_muda_a_bateria(pronta, capsys):
    pronta.referencias = _so_no_fim(lambda _: pronta.medidas.update(vazao_util=200.0))
    assert pronta.rodar().fim is Fim.TERMINOU
    assert "a maquina mudou durante a noite" in capsys.readouterr().out
    assert "a máquina mudou durante a noite" in (pronta.pasta / "relatorios" / "bateria-1.md").read_text()


@pytest.mark.parametrize("como", ["queda", "ctrl_c"])
def test_spec_11_3_referencia_do_fim_que_nao_acaba_nao_muda_a_bateria(pronta, como):
    def falhar(_):
        if como == "queda":
            raise TesteInterrompido("C nao respondeu")
        ctrl_c()
        ctrl_c()
    pronta.referencias = _so_no_fim(falhar)
    assert pronta.rodar().fim is Fim.TERMINOU
    assert "não foi medida" in (pronta.pasta / "relatorios" / "bateria-1.md").read_text()
    assert not list((pronta.pasta / "em_andamento").iterdir())


@pytest.mark.parametrize("quando", ["ini", "fim"])
def test_req_m04_invariante_violada_na_referencia_bloqueia_todas_as_baterias(pronta, quando):
    pronta.referencias = Executor(violacao=lambda t: quando in t.uso)
    assert pronta.rodar().fim is Fim.INVARIANTE
    pronta.referencias = Executor()
    assert pronta.rodar(2, executar=nada).fim is Fim.INVARIANTE
    assert "DEFEITO" in pronta.status()


def test_req_e12_referencia_ja_copiada_nao_e_sobrescrita(pronta, tmp_path):
    pronta.rodar()
    [copia] = (tmp_path / "windows" / "final" / "conferencias").glob(f"*.{FIM}-1")
    (copia / "manifesto.json").write_text("estragado")
    pronta.rodar(2)
    assert (copia / "manifesto.json").read_text() == "estragado"
