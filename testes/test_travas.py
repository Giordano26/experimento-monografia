"""Instancia unica, terminal, confirmacao, pausa e Ctrl+C (REQ-E10, E11, X04)."""

import io
import os
import re
import signal
import subprocess
import sys

import pytest

from experimento import cli, coletor, configuracao, execucao, travas
from experimento.travas import Recusa


# --- REQ-E11 ---

OUTRO = "from experimento import travas; from pathlib import Path; import sys; travas.TRAVA = Path(sys.argv[1])\n"


def _outro_processo(codigo: str) -> subprocess.Popen:
    processo = subprocess.Popen([sys.executable, "-c", OUTRO + codigo, str(travas.TRAVA)], cwd=configuracao.RAIZ,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert processo.stdout.readline() == "pronto\n"
    return processo


def test_req_e11_a_segunda_instancia_recusa_e_diz_quem_esta_rodando():
    assert travas.rodando() is None
    with _outro_processo("with travas.instancia_unica('bateria 1'): print('pronto', flush=True); input()") as outro:
        assert travas.rodando() == "bateria 1"
        with pytest.raises(Recusa, match="bateria 1"):
            with travas.instancia_unica("bateria 2"):
                pytest.fail("duas instancias ao mesmo tempo")
        assert travas.rodando() == "bateria 1", "a recusa estragou a trava de quem roda"
        outro.communicate("\n")
    with travas.instancia_unica("bateria 2"):
        assert travas.rodando() == "bateria 2"
    assert travas.rodando() is None


def test_req_e11_a_trava_some_com_sigkill_mesmo_com_filho_vivo():
    codigo = ("import subprocess\nwith travas.instancia_unica('bateria 1'):\n"
              " filho = subprocess.Popen(['sleep', '20'], stdout=subprocess.DEVNULL)\n"
              " print('pronto', flush=True); print(filho.pid, flush=True); input()")
    with _outro_processo(codigo) as outro:
        filho = int(outro.stdout.readline())
        outro.kill()
    try:
        assert travas.rodando() is None
    finally:
        os.kill(filho, signal.SIGKILL)


@pytest.mark.parametrize("argumentos", [["construir"], ["ensaio"], ["backup"]])
def test_req_e11_comandos_que_mexem_em_algo_recusam_com_outro_rodando(argumentos, capsys, monkeypatch):
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("rodou"))
    with travas.instancia_unica("bateria 1"):
        assert cli.main(argumentos) == 1
    assert "bateria 1" in capsys.readouterr().err


# --- REQ-X04 ---

@pytest.mark.parametrize("argumentos", [
    ["preparar"], ["liberar", "--hash", "x"], ["bateria", "1"], ["bateria", "extra"]])
def test_req_x04_sem_terminal_interativo_recusa(argumentos, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("rodar\nrevisado\n"))
    for modulo, nome in ((cli.preparacao, "comando"), (cli, "liberar"), (cli.noite, "comando")):
        monkeypatch.setattr(modulo, nome, lambda *_: pytest.fail("rodou"))
    assert cli.main(argumentos) == 1
    assert "terminal" in capsys.readouterr().err


@pytest.mark.parametrize("argumentos", [["5"], ["0"], ["abc"], ["1", "--limite-horas", "0"],
                                        ["1", "--limite-horas", "nan"], []])
def test_spec_11_bateria_so_aceita_1_a_4_ou_extra_e_limite_positivo(argumentos):
    with pytest.raises(SystemExit) as erro:
        cli.main(["bateria", *argumentos])
    assert erro.value.code == 2


def test_req_x04_a_leitura_padrao_da_confirmacao_exige_terminal():
    with pytest.raises(Recusa, match="terminal"):
        travas.confirmar("rodar", "")


@pytest.mark.parametrize("resposta", ["", "sim", "Revisado", "revisad"])
def test_req_x04_so_a_palavra_exata_confirma(resposta):
    with pytest.raises(Recusa, match="revisado"):
        travas.confirmar("revisado", "", ler=lambda _: resposta)


def test_req_x04_a_palavra_certa_confirma():
    travas.confirmar("revisado", "", ler=lambda _: " revisado ")


# --- REQ-E10 ---

def test_req_e10_pausar_so_vale_com_uma_bateria_rodando(capsys):
    assert cli.main(["pausar"]) == 1
    assert not travas.pausa_pedida()
    with travas.instancia_unica("ensaio"):
        assert cli.main(["pausar"]) == 1
    assert not travas.pausa_pedida()
    with travas.instancia_unica("bateria 1"):
        assert cli.main(["pausar"]) == 0
        assert cli.main(["pausar"]) == 0, "pedir duas vezes e o mesmo que pedir uma"
    assert travas.pausa_pedida()
    travas.esquecer_pausa()
    travas.esquecer_pausa()
    assert not travas.pausa_pedida()


def test_req_e10_ctrl_c_uma_vez_so_anota_e_duas_interrompe():
    antes = signal.getsignal(signal.SIGINT)
    with travas.CtrlC() as ctrl_c:
        assert not ctrl_c.pedido
        signal.raise_signal(signal.SIGINT)
        assert ctrl_c.pedido
        with pytest.raises(KeyboardInterrupt):
            signal.raise_signal(signal.SIGINT)
        signal.raise_signal(signal.SIGINT)  # a terceira nao atrapalha a limpeza
    assert signal.getsignal(signal.SIGINT) is antes


def test_req_e10_ctrl_c_no_terminal_nao_mata_o_que_o_teste_abriu():
    """No terminal, o Ctrl+C vai para o grupo inteiro: sem sessao propria, o docker e o k6 morreriam com o primeiro."""
    codigo = ("from experimento import execucao\nwith travas.CtrlC() as c:\n print('pronto', flush=True)\n"
              " execucao.saida(['sleep', '1'])\n print('terminou', c.pedido, flush=True)")
    with subprocess.Popen([sys.executable, "-c", OUTRO + codigo, str(travas.TRAVA)], cwd=configuracao.RAIZ,
                          stdout=subprocess.PIPE, text=True, start_new_session=True) as processo:
        assert processo.stdout.readline() == "pronto\n"
        execucao.time.sleep(0.3)
        os.killpg(processo.pid, signal.SIGINT)
        assert processo.stdout.read() == "terminou True\n"
    assert processo.returncode == 0


@pytest.mark.parametrize("modulo", [execucao, coletor])
def test_req_e10_todo_programa_aberto_no_teste_tem_sessao_propria(modulo):
    texto = open(modulo.__file__, encoding="utf-8").read()
    abertos = len(re.findall(r"subprocess\.(?:run|Popen)\(", texto))
    assert abertos == texto.count("start_new_session=True") > 0
