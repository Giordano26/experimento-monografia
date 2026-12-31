"""./exp bateria e ./exp status, com executor simulado (REQ-E10, E12, X01 e SPEC 11)."""

import dataclasses
import http.client
import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from rich.console import Console

import campanha_pronta
from bateria_simulada import Executor
from campanha_pronta import PROJETO
from experimento import configuracao, execucao, noite, status, travas
from experimento.bateria import Fim
from experimento.execucao import Teste, TesteInterrompido
from experimento.progresso import Painel
from experimento.travas import Recusa
from noite_simulada import Noite, no_teste, config, ctrl_c, pasta, plano_curto, pronta, proximo  # noqa: F401


# --- REQ-X01 ---

def test_req_x01_bateria_bloqueada_nao_roda_nada(pasta, config):
    nada = lambda *_: pytest.fail("rodou")  # noqa: E731
    n = Noite(pasta, config)
    with pytest.raises(Recusa, match="./exp preparar"):
        n.rodar(executar=nada)
    campanha_pronta.preparar(pasta)
    with pytest.raises(Recusa, match="./exp liberar"):
        n.rodar(executar=nada)
    campanha_pronta.liberada(pasta, config)
    n.projeto = dataclasses.replace(PROJETO, sha256=PROJETO.sha256 | {"config.yml": "0" * 64})
    with pytest.raises(Recusa, match="config.yml"):
        n.rodar(executar=nada, ler=nada)
    assert not (pasta / "testes").exists() and n.derrubadas == 0


def test_req_x04_bateria_so_comeca_com_a_palavra(pronta):
    with pytest.raises(Recusa, match="rodar"):
        pronta.rodar(executar=lambda *_: pytest.fail("rodou"), ler=lambda _: "sim")


def test_req_x03_mudanca_no_meio_da_noite_para_antes_do_teste_seguinte(pronta):
    def mudar() -> None:
        pronta.projeto = dataclasses.replace(PROJETO, sem_registro=(" M gerador/gerador.js",))

    executar = no_teste(1, mudar)
    resultado = pronta.rodar(executar=executar)
    assert resultado.fim is Fim.BLOQUEADA and "gerador/gerador.js" in resultado.mensagem
    assert len(executar.testes) == 1


# --- REQ-E10 ---

@pytest.mark.parametrize("pedir", [ctrl_c, travas.pedir_pausa])
def test_req_e10_pausa_termina_o_teste_atual_e_para(pronta, pedir):
    executar = no_teste(1, pedir)
    resultado = pronta.rodar(executar=executar)
    assert resultado.fim is Fim.PAUSADA and "./exp bateria 1" in resultado.mensagem
    assert len(executar.testes) == 1 and "1 validos, 1 pendentes" in resultado.mensagem
    assert "./exp bateria 1" in proximo(pronta.status())

    executar = no_teste(9, ctrl_c)
    assert pronta.rodar(executar=executar).fim is Fim.TERMINOU, "o pedido antigo nao pode valer de novo"
    assert len(executar.testes) == 1


def test_req_e10_ctrl_c_duas_vezes_aborta_e_o_teste_e_refeito(pronta, plano_curto):
    def duas_vezes() -> None:
        ctrl_c()
        ctrl_c()

    resultado = pronta.rodar(executar=no_teste(2, duas_vezes))
    assert resultado.fim is Fim.ABORTADA and plano_curto[1].id in resultado.mensagem
    assert pronta.derrubadas == 2, "no comeco e ao abortar"
    assert Path(pronta.config["backup"]["destino"], "final", "testes", plano_curto[0].id).is_dir()
    assert "./exp bateria 1" in proximo(pronta.status())

    executar = no_teste(9, ctrl_c)
    assert pronta.rodar(executar=executar).fim is Fim.TERMINOU
    assert [(t.id, t.tentativa) for t in executar.testes] == [(plano_curto[1].id, 1)]


# --- o que ./exp bateria liga ao executor de verdade ---

def executor_do_comando(monkeypatch, tmp_path, executar):
    """O executor que `comando` entrega a `rodar`, com `execucao.executar` trocado."""
    entregue = []
    (tmp_path / "calibracao.json").write_text(json.dumps({"x": 277}))
    (tmp_path / "liberacao.json").write_text(json.dumps({"hash": "h"}))
    monkeypatch.setattr(configuracao, "pasta_da_campanha", lambda _: tmp_path)
    monkeypatch.setattr(execucao, "executar", executar)

    def rodar(*argumentos, painel):
        entregue.append(argumentos[6])
        return noite.Resultado(Fim.TERMINOU, "")
    monkeypatch.setattr(noite, "rodar", rodar)
    noite.comando(1, None)
    return entregue[0]


def test_req_f02_a_bateria_usa_o_x_medido_e_nao_o_nominal(monkeypatch, tmp_path):
    usados = []
    executar = executor_do_comando(monkeypatch, tmp_path, lambda teste, config, x, pasta, hash_configuracao, painel:
                                   usados.append((x, hash_configuracao)))
    executar(Teste("r1", "1", "base", "S0"), tmp_path)
    assert usados == [(277, "h")]


@pytest.mark.parametrize("erro, vira", [
    (RuntimeError("o coletor parou"), TesteInterrompido),
    (subprocess.CalledProcessError(1, "docker ps"), TesteInterrompido),
    (http.client.IncompleteRead(b"meio"), TesteInterrompido),
    (KeyError("defeito"), KeyError), (ValueError("defeito"), ValueError)])
def test_req_e04_falha_passageira_vira_queda_e_defeito_de_codigo_aparece(monkeypatch, tmp_path, erro, vira):
    def falhar(*_, **__):
        raise erro

    executar = executor_do_comando(monkeypatch, tmp_path, falhar)
    with pytest.raises(vira) as visto:
        executar(Teste("r1", "1", "base", "S0"), tmp_path)
    assert vira is not TesteInterrompido or str(erro) in str(visto.value)


# --- fim da bateria ---

def test_req_e12_ao_terminar_copia_e_libera_as_portas(pronta, plano_curto, capsys):
    assert pronta.rodar().fim is Fim.TERMINOU
    assert pronta.derrubadas == 2
    destino = Path(pronta.config["backup"]["destino"], "final")
    assert {p.name for p in (destino / "testes").iterdir()} == {t.id for t in plano_curto[:2]}
    assert pronta.rodar(executar=lambda *_: pytest.fail("rodou")).fim is Fim.JA_TERMINADA


def test_req_e12_falha_de_backup_nao_muda_o_fim_da_bateria(pronta, monkeypatch, capsys):
    monkeypatch.setattr(shutil, "copyfile", lambda *_: (_ for _ in ()).throw(OSError("sem espaco")))
    assert pronta.rodar().fim is Fim.TERMINOU
    assert "BACKUP FALHOU" in capsys.readouterr().out
    assert "./exp bateria 2" in proximo(pronta.status())


def test_queda_deixa_os_conteineres_para_se_lerem_os_logs(pronta):
    def cair(teste, pasta):
        raise TesteInterrompido("C nao respondeu")

    assert pronta.rodar(executar=cair).fim is Fim.INTERROMPIDA
    assert pronta.derrubadas == 3, "so as do comeco de cada tentativa"


def test_req_e08_limite_em_horas_e_o_do_config_ou_o_pedido(pronta):
    assert pronta.rodar(limite_horas=0.1).fim is Fim.LIMITE
    assert pronta.rodar().fim is Fim.TERMINOU


# --- status ---

def test_spec_11_status_antes_da_preparacao_e_da_liberacao(pasta, config):
    n = Noite(pasta, config)
    assert "./exp preparar" in proximo(n.status())
    campanha_pronta.preparar(pasta, completa=False)
    assert "./exp preparar" in proximo(n.status())
    campanha_pronta.preparar(pasta)
    assert "./exp liberar --hash" in proximo(n.status()) and "revisao" in n.status()


def test_spec_11_status_antes_da_preparacao_nao_precisa_do_docker(pasta, config):
    assert "./exp preparar" in status.texto(config, pasta, lambda: pytest.fail("leu o projeto"))


def test_spec_11_status_noite_a_noite(pronta):
    for b in (1, 2, 3, 4):
        assert f"./exp bateria {b}" in proximo(pronta.status())
        pronta.rodar(b)
    assert "./exp analisar" in proximo(pronta.status())


def test_spec_11_status_do_que_sobrou_do_limite(pronta):
    pronta.rodar(1, limite_horas=0.01)
    assert "./exp bateria 2" in proximo(pronta.status())
    for b in (2, 3, 4):
        pronta.rodar(b)
    texto = pronta.status()
    assert "./exp bateria extra" in proximo(texto) and "Bateria 1: 2 testes: 0 validos, 2 pendentes" in texto


def test_spec_11_status_depois_de_tres_invalidos(pronta):
    assert pronta.rodar(executar=Executor(invalido=lambda t: True)).fim is Fim.INVALIDOS
    assert "VAL03" in pronta.status() and "./exp bateria 1" in proximo(pronta.status())


def test_spec_11_status_depois_de_programa_morto(pronta):
    class Queda(BaseException):
        pass

    def morrer() -> None:
        raise Queda

    with pytest.raises(Queda):
        pronta.rodar(2, executar=no_teste(1, morrer))
    assert "./exp bateria 2" in proximo(pronta.status())


def test_spec_11_status_bloqueada_e_com_defeito(pronta):
    pronta.projeto = dataclasses.replace(PROJETO, commit="b" * 40)
    assert "bloqueadas" in pronta.status() and "revisao" in proximo(pronta.status())
    pronta.projeto = PROJETO
    pronta.rodar(executar=Executor(violacao=lambda t: True))
    assert "DEFEITO" in pronta.status() and "chat" in proximo(pronta.status())


def test_spec_11_status_com_a_bateria_rodando_nao_le_os_dados(pronta, plano_curto):
    """Conferir os hashes disputaria disco e CPU com o teste em andamento."""
    textos = []
    pronta.projeto = PROJETO

    def olhar() -> None:
        textos.append(status.texto(pronta.config, pronta.pasta, lambda: pytest.fail("leu o projeto")))

    with travas.instancia_unica("bateria 1"):
        pronta.rodar(executar=no_teste(2, olhar))
    assert "bateria 1" in textos[0] and plano_curto[1].id in textos[0]
    assert "./exp pausar" in proximo(textos[0])


# --- REQ-X06 ---

class Anota(Painel):
    """Um painel que guarda o que lhe dizem."""

    def __init__(self) -> None:
        super().__init__()
        self.filas, self.testes = [], []

    def fila(self, prontos, previstos, depois_s=0) -> None:
        self.filas.append((prontos, len(previstos)))
        super().fila(prontos, previstos, depois_s)

    def teste(self, descricao, na_fila=True) -> None:
        self.testes.append((descricao.split(",")[0], na_fila))
        super().teste(descricao, na_fila)


def test_req_x06_a_bateria_conta_ao_painel_o_que_falta_segundo_o_disco(pronta, plano_curto):
    primeiro, segundo = (f"{t.combinacao} em {t.cenario}" for t in plano_curto[:2])
    painel = Anota()
    pronta.rodar(executar=no_teste(1, ctrl_c), painel=painel)
    assert painel.filas == [(0, 2), (0, 2)]
    assert painel.testes == [("referencia: base em S0", False), ("referencia: blk em SA1", False), (primeiro, True)]
    retomada = Anota()
    pronta.rodar(painel=retomada)
    assert retomada.filas == [(1, 1), (1, 1)] and (segundo, True) in retomada.testes


def test_req_x06_invalido_volta_para_a_conta(pronta):
    painel = Anota()
    pronta.rodar(executar=Executor(invalido=lambda t: t.tentativa == 1 and t.posicao_na_combinacao == 1), painel=painel)
    assert painel._invalidos >= 1
    assert painel.filas[-1] == (1, 1), "o refeito e o ultimo, e so falta ele"


def test_req_x06_painel_quebrado_nao_para_a_bateria(pronta, monkeypatch):
    monkeypatch.setattr(Painel, "_andamento", lambda self: 1 / 0)
    monkeypatch.setattr("experimento.progresso.INTERVALO_S", 0.01)
    console = Console(file=io.StringIO(), force_terminal=True, _environ={"TERM": "xterm"})
    assert pronta.rodar(painel=Painel("Bateria 1", pronta.config, console=console)).fim is Fim.TERMINOU
    assert "painel indisponivel" in console.file.getvalue()
