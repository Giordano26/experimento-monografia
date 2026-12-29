"""./exp bateria e ./exp status, com executor simulado (REQ-E10, E12, X01 e SPEC 11)."""

import copy
import dataclasses
import shutil
import signal
from pathlib import Path

import pytest

import campanha_pronta
from bateria_simulada import CONFIG, PLANO, Executor
from campanha_pronta import PROJETO
from experimento import noite, status, travas
from experimento.bateria import Fim
from experimento.execucao import TesteInterrompido
from experimento.travas import Recusa

RODAR = lambda _: "rodar"  # noqa: E731


@pytest.fixture
def pasta(tmp_path: Path) -> Path:
    return tmp_path / "final"


@pytest.fixture
def config(tmp_path: Path) -> dict:
    return copy.deepcopy(CONFIG) | {"backup": {"destino": str(tmp_path / "windows")}}


@pytest.fixture(autouse=True)
def plano_curto(monkeypatch):
    """Dois testes por bateria: o que se prova aqui nao depende do tamanho dela."""
    curto = [t for b in (1, 2, 3, 4) for t in [t for t in PLANO if t.bateria == b][:2]]
    monkeypatch.setattr(noite.plano, "gerar", lambda config: curto)
    monkeypatch.setattr(campanha_pronta, "PLANO", curto)
    return curto


class Noite:
    def __init__(self, pasta: Path, config: dict) -> None:
        self.pasta, self.config = pasta, config
        self.projeto = PROJETO
        self.derrubadas = 0

    def rodar(self, qual=1, executar=None, limite_horas=None, ler=RODAR):
        def derrubar() -> None:
            self.derrubadas += 1
        return noite.rodar(self.config, self.pasta, qual, limite_horas, lambda: self.projeto, ler,
                           executar or Executor(), derrubar)

    def status(self) -> str:
        return status.texto(self.config, self.pasta, lambda: self.projeto)


@pytest.fixture
def pronta(pasta, config) -> Noite:
    campanha_pronta.liberada(pasta, config)
    return Noite(pasta, config)


def _no_teste(ordem_na_chamada: int, fazer):
    """Executor que faz algo no meio do n-esimo teste da chamada."""
    executor = Executor()

    def executar(teste, pasta):
        if len(executor.testes) + 1 == ordem_na_chamada:
            fazer()
        executor(teste, pasta)
    executar.testes = executor.testes
    return executar


def ctrl_c() -> None:
    signal.raise_signal(signal.SIGINT)


def proximo(texto: str) -> str:
    return texto.split("Proximo passo:")[1]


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

    executar = _no_teste(1, mudar)
    resultado = pronta.rodar(executar=executar)
    assert resultado.fim is Fim.BLOQUEADA and "gerador/gerador.js" in resultado.mensagem
    assert len(executar.testes) == 1


# --- REQ-E10 ---

@pytest.mark.parametrize("pedir", [ctrl_c, travas.pedir_pausa])
def test_req_e10_pausa_termina_o_teste_atual_e_para(pronta, pedir):
    executar = _no_teste(1, pedir)
    resultado = pronta.rodar(executar=executar)
    assert resultado.fim is Fim.PAUSADA and "./exp bateria 1" in resultado.mensagem
    assert len(executar.testes) == 1 and "1 validos, 1 pendentes" in resultado.mensagem
    assert "./exp bateria 1" in proximo(pronta.status())

    executar = _no_teste(9, ctrl_c)
    assert pronta.rodar(executar=executar).fim is Fim.TERMINOU, "o pedido antigo nao pode valer de novo"
    assert len(executar.testes) == 1


def test_req_e10_ctrl_c_duas_vezes_aborta_e_o_teste_e_refeito(pronta, plano_curto):
    def duas_vezes() -> None:
        ctrl_c()
        ctrl_c()

    resultado = pronta.rodar(executar=_no_teste(2, duas_vezes))
    assert resultado.fim is Fim.ABORTADA and plano_curto[1].id in resultado.mensagem
    assert pronta.derrubadas == 2, "no comeco e ao abortar"
    assert Path(pronta.config["backup"]["destino"], "final", "testes", plano_curto[0].id).is_dir()
    assert "./exp bateria 1" in proximo(pronta.status())

    executar = _no_teste(9, ctrl_c)
    assert pronta.rodar(executar=executar).fim is Fim.TERMINOU
    assert [(t.id, t.tentativa) for t in executar.testes] == [(plano_curto[1].id, 1)]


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
        pronta.rodar(2, executar=_no_teste(1, morrer))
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
        pronta.rodar(executar=_no_teste(2, olhar))
    assert "bateria 1" in textos[0] and plano_curto[1].id in textos[0]
    assert "./exp pausar" in proximo(textos[0])
