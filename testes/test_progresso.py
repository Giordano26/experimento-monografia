"""REQ-X06: o painel informa, nao mostra resultado e nao atrapalha o teste."""

import io
import os
import signal
import time

import pytest
from rich.console import Console

from experimento import configuracao, progresso, travas
from experimento.coletor import cpus
from experimento.progresso import Painel

CONFIG = configuracao.carregar()
S = 1_000_000_000


def tela(terminal: bool = True) -> Console:
    return Console(file=io.StringIO(), force_terminal=terminal, width=100, height=40, _environ={"TERM": "xterm"})


def desenho(painel: Painel) -> str:
    console = tela(terminal=False)
    console.print(painel._desenhar())
    return console.file.getvalue()


def linha(texto: str, comeco: str) -> str:
    return next(li for li in texto.splitlines() if comeco in li)


def test_req_x06_mostra_o_teste_quantos_faltam_e_o_tempo():
    painel = Painel("Ensaio", CONFIG, [60, 60, 120])
    painel.teste("base em S0")
    painel.terminou(valido=False)
    painel.teste("base em SA1")
    texto = desenho(painel)
    assert "Ensaio" in texto and "base em SA1" in texto
    assert "1 de 3 prontos, 1 invalidos; faltam 2" in texto
    assert "faltam ~2:59" in texto or "faltam ~3:00" in texto


def test_req_x06_a_fila_vem_de_quem_roda_e_pode_crescer():
    """Um invalido volta para a fila, e uma bateria retomada nao comeca do zero."""
    painel = Painel("Bateria 1", CONFIG)
    painel.fila(100, [60, 60], depois_s=480)
    assert "100 de 102 prontos, 0 invalidos; faltam 2" in desenho(painel)
    assert "faltam ~10:00" in desenho(painel)
    painel.teste("base em S0")
    painel.terminou(valido=False)
    painel.fila(100, [60, 75])
    assert "100 de 102 prontos, 1 invalidos; faltam 2" in desenho(painel)


def test_req_x06_teste_fora_da_fila_nao_gasta_o_tempo_do_primeiro():
    painel = Painel("", CONFIG, [60])
    painel.teste("referencia: base em S0", na_fila=False)
    assert painel._falta_s(time.monotonic() + 30) == 60


def test_req_e08_o_painel_diz_se_a_bateria_vai_parar_no_limite():
    assert "para no limite" in desenho(Painel("", CONFIG, [600], limite_s=300))
    assert "fim previsto" in desenho(Painel("", CONFIG, [600], limite_s=900))


def test_req_x06_conta_itens_que_nao_sao_testes():
    painel = Painel("Backup", CONFIG, conta="Arquivos")
    vistos = []
    for item in painel.cada("copia", ["a", "b", "c"]):
        vistos.append(item)
        if item == "c":
            texto = desenho(painel)
    assert vistos == ["a", "b", "c"]
    assert "Arquivos" in texto and "2 de 3 prontos; faltam 1" in texto and "copia" in texto
    assert "B (gateway)" not in texto and "Maquina" in texto and "invalidos" not in texto
    assert "3 de 3 prontos; faltam 0" in desenho(painel)


def test_req_x06_cada_sem_itens_nao_falha():
    painel = Painel("Backup", CONFIG, conta="Arquivos")
    assert list(painel.cada("copia", [])) == []
    assert "indisponivel" not in desenho(painel)


def test_req_e10_o_aviso_do_ctrl_c_fica_no_painel(monkeypatch, capfd):
    monkeypatch.setattr(progresso, "INTERVALO_S", 0.01)
    console = tela()
    with Painel("", CONFIG, [60], console) as painel, travas.CtrlC(painel.avisar) as ctrl_c:
        signal.raise_signal(signal.SIGINT)
        time.sleep(0.05)
        assert ctrl_c.pedido
    assert "Vou parar depois do teste atual" in console.file.getvalue()
    assert "Vou parar" not in capfd.readouterr().err


def test_req_e10_sem_painel_na_tela_o_aviso_do_ctrl_c_vai_para_o_terminal(capfd):
    with Painel("", CONFIG, [60]) as painel, travas.CtrlC(painel.avisar):
        signal.raise_signal(signal.SIGINT)
    assert "Vou parar depois do teste atual" in capfd.readouterr().err


def test_req_x06_as_fases_da_carga_seguem_o_relogio_do_teste(monkeypatch):
    painel = Painel("", CONFIG, [60])
    agora = [1000 * S]
    monkeypatch.setattr(progresso.time, "monotonic_ns", lambda: agora[0])
    painel.carga(t0_ns=1035 * S, aquecimento_s=30, fim_s=240, volta_s=120, espera_s=6)
    vistas = []
    for segundo in (0, 6, 36, 156, 276, 282):
        agora[0] = (1000 + segundo) * S
        vistas.append(painel._fase_atual()[0])
    assert vistas == ["k6 subindo", "aquecimento", "carga", "carga, depois da falha", "espera das desistencias",
                      "k6 terminando"]


def test_req_x06_mostra_o_que_cada_parte_usa_e_o_que_sobra():
    """B: 50% de 4 CPUs e 512 MB de 2 GB."""
    painel = Painel("", CONFIG, [60])
    painel.recursos([{"t_ns": time.monotonic_ns(), "processo": "gateway", "cpu_pct_da_cota": 50.0,
                      "memoria_mb": 512.0, "deslocamento_ns": 0}])
    texto = desenho(painel)
    de_b = " ".join(linha(texto, "B (gateway)").split())
    assert "2,0 de 4,0 2,0" in de_b and "0,5 GB de 2,0 GB 1,5 GB" in de_b
    assert "so na carga" in linha(texto, "C (adquirente)")
    assert "Maquina" in texto


def test_req_x06_leitura_velha_nao_aparece_como_atual():
    painel = Painel("", CONFIG, [60])
    painel.recursos([{"t_ns": time.monotonic_ns() - 10 * S, "processo": "gateway", "cpu_pct_da_cota": 50.0,
                      "memoria_mb": 512.0, "deslocamento_ns": 0}])
    assert "so na carga" in linha(desenho(painel), "B (gateway)")


def test_req_x06_contas_da_maquina():
    assert progresso.tempos_de_cpu("cpu  10 1 5 80 4 0 0 0 7 0\ncpu0 1 1 1 1\n") == (16, 100)
    assert progresso.memoria_da_maquina("MemTotal: 100 kB\nMemFree: 5 kB\nMemAvailable: 60 kB\n") == (40960, 102400)
    assert [progresso.bytes_de(t) for t in ("2g", "1536m")] == [2 * 1024**3, 1536 * 1024**2]


def test_req_x06_o_disco_e_o_do_backup_lido_ao_abrir(tmp_path):
    console = tela()
    with Painel("", CONFIG | {"backup": {"destino": str(tmp_path / "ainda" / "nao existe")}}, [60], console):
        pass
    assert "Disco C:" in console.file.getvalue()


def test_req_x06_erro_ao_desenhar_nao_chega_ao_teste(monkeypatch):
    monkeypatch.setattr(progresso, "INTERVALO_S", 0.01)
    console = tela()
    with Painel("", {}, [60], console) as painel:  # config vazia: o desenho e a thread falham
        time.sleep(0.05)
        print("o teste segue")
        painel.fase("drenagem")
    assert "o teste segue" in console.file.getvalue()


def test_req_x06_terminal_que_falha_nao_para_o_teste(monkeypatch):
    monkeypatch.setattr(progresso, "INTERVALO_S", 0.01)
    console = tela()
    with Painel("", CONFIG, [60], console) as painel:
        monkeypatch.setattr(console.file, "write", lambda _: (_ for _ in ()).throw(OSError("terminal fechado")))
        painel._thread.join(5)
        assert not painel._thread.is_alive()


def test_req_x06_sem_terminal_nada_aparece(capsys):
    with Painel("Ensaio", CONFIG, [60]) as painel:
        painel.teste("base em S0")
        print("[1/6] ensaio.base.S0...")
    assert capsys.readouterr().out == "[1/6] ensaio.base.S0...\n"


def test_req_x06_o_que_o_programa_imprime_fica_inteiro_acima_do_painel():
    console = tela()
    with Painel("Ensaio", CONFIG, [60], console):
        print("[1/6] ensaio.base.S0...")
    assert "[1/6] ensaio.base.S0..." in console.file.getvalue()


def test_spec_3_4_so_a_thread_do_painel_vai_para_a_cpu_do_orquestrador(monkeypatch):
    monkeypatch.setattr(progresso, "INTERVALO_S", 0.01)
    vistas = []
    monkeypatch.setattr(Painel, "_desenhar", lambda self: vistas.append(os.sched_getaffinity(0)) or "")
    antes = os.sched_getaffinity(0)
    with Painel("", CONFIG, [60], tela()):
        time.sleep(0.1)
    assert cpus(CONFIG["recursos"]["orquestrador"]["cpus"]) in vistas
    assert os.sched_getaffinity(0) == antes


@pytest.mark.parametrize("proibido", ["SUCESSO", "p99", "latencia", "VAL"])
def test_spec_11_4_o_painel_nao_mostra_resultado(proibido):
    painel = Painel("Bateria 1", CONFIG, [60])
    painel.teste("base em SA1")
    painel.terminou(valido=True)
    assert proibido not in desenho(painel)
