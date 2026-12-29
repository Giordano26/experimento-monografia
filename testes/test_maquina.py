"""./exp verificar: cada item que falha, ou que nao pode ser lido, da NAO RODE (SPEC 11.3, passo 1)."""

import inspect
import os
from pathlib import Path

import pytest

from bateria_simulada import CONFIG
from experimento import conferencia, configuracao, maquina
from experimento.maquina import Amostra, Leituras

# Saida real do powercfg.exe em portugues, com os acentos que o Python nao consegue ler
POWERCFG = """
    GUID de Configura\ufffd\ufffdo de Energia: 29f6c1db-86da-48c5-9fdb-f2b67b1f44da  (Suspender depois de)
      Alias GUID: STANDBYIDLE
      Configura\ufffd\ufffdo M\ufffdnima Poss\ufffdvel: 0x00000000
      Configura\ufffd\ufffdo M\ufffdxima Poss\ufffdvel: 0xffffffff
      Incremento de Configura\ufffd\ufffdes Poss\ufffdveis: 0x00000001
    \ufffdndice de Configura\ufffd\ufffdes de Correntes Alternadas Atuais: 0x00000708
    \ufffdndice de Configura\ufffd\ufffdes de Correntes Cont\ufffdnuas Atuais: 0x00000384
"""


class Boa:
    """Uma maquina com tudo certo."""

    def windows(self):
        return {"tomada": "Online", "reinicioPendente": False, "memoriaLivreKb": 6 * 1024**2, "cpuOciosaPct": 97.0}

    def suspende_em_s(self, qual):
        return 0

    def temporizador(self, nome):
        return {"ActiveState": "inactive", "UnitFileState": "disabled"}

    def disco_livre_gb(self, pasta):
        return 200.0

    def memoria_do_wsl_kb(self):
        return {"MemAvailable": 9_400_000, "SwapTotal": 0}

    def cpus_do_wsl(self):
        return 10

    def sysctl(self, nome):
        return maquina.ajustes_pedidos()[nome]

    def acerto_de_hora(self):
        return "no"

    def conteineres(self):
        return []

    def amostra(self):
        return Amostra(cpu_ociosa_pct=98.0, erro_do_ritmo=0.0, salto_ms=0.1)


def conferir(**trocas) -> list[maquina.Item]:
    """trocas: leitura -> funcao que a substitui."""
    ler = Boa()
    for nome, funcao in trocas.items():
        setattr(ler, nome, funcao)
    return maquina.conferir(CONFIG, ler)


def windows(**trocas):
    return lambda: Boa().windows() | trocas


def reprovados(itens) -> list[str]:
    return [i.nome for i in itens if not i.ok]


def test_spec_11_3_maquina_boa_passa_e_a_simulada_tem_todas_as_leituras():
    assert reprovados(conferir()) == []
    publicos = {n for n, _ in inspect.getmembers(Leituras, inspect.isfunction) if not n.startswith("_")}
    assert publicos == {n for n, _ in inspect.getmembers(Boa, inspect.isfunction)}


@pytest.mark.parametrize("trocas, esperado", [
    ({"windows": windows(tomada="Offline")}, ["Energia"]),
    ({"windows": windows(tomada="Unknown")}, ["Energia"]),
    ({"windows": windows(reinicioPendente=True)}, ["Windows: reinicio pendente"]),
    ({"windows": windows(reinicioPendente=None)}, ["Windows: reinicio pendente"]),
    ({"windows": windows(memoriaLivreKb=1.9 * 1024**2)}, ["Windows: memoria livre"]),
    ({"windows": windows(cpuOciosaPct=84.0)}, ["Windows: CPU ociosa"]),
    ({"suspende_em_s": lambda q: 1800 if q == "suspensao" else 0}, ["Windows: suspensao na tomada"]),
    ({"suspende_em_s": lambda q: 1800 if q == "hibernacao" else 0}, ["Windows: hibernacao na tomada"]),
    ({"temporizador": lambda n: {"ActiveState": "active", "UnitFileState": "enabled"}},
     ["Ubuntu: apt-daily.timer", "Ubuntu: apt-daily-upgrade.timer"]),
    ({"temporizador": lambda n: {"ActiveState": "inactive", "UnitFileState": "enabled"}},
     ["Ubuntu: apt-daily.timer", "Ubuntu: apt-daily-upgrade.timer"]),
    ({"disco_livre_gb": lambda p: 19.9 if p == configuracao.CAMPANHAS else 200.0}, ["Disco dos dados: espaco livre"]),
    ({"disco_livre_gb": lambda p: 19.9 if p == Path(CONFIG["backup"]["destino"]) else 200.0},
     ["Disco do backup: espaco livre"]),
    ({"memoria_do_wsl_kb": lambda: {"MemAvailable": 8_000_000, "SwapTotal": 0}}, ["WSL: memoria disponivel"]),
    ({"memoria_do_wsl_kb": lambda: {"MemAvailable": 9_400_000, "SwapTotal": 1024}}, ["WSL: swap"]),
    ({"cpus_do_wsl": lambda: 9}, ["WSL: CPUs"]),
    ({"sysctl": lambda n: "0"}, list(maquina.ajustes_pedidos())),
    ({"acerto_de_hora": lambda: "yes"}, ["Relogio: acerto de hora do Ubuntu"]),
    ({"conteineres": lambda: ["outro-projeto"]}, ["Docker: conteineres rodando"]),
    ({"amostra": lambda: Amostra(84.0, 0.0, 0.0)}, ["WSL: CPU ociosa"]),
    ({"amostra": lambda: Amostra(98.0, -0.083, 0.0)}, ["Relogio: ritmo e saltos"]),
    ({"amostra": lambda: Amostra(98.0, 0.0, 2900.0)}, ["Relogio: ritmo e saltos"]),
])
def test_spec_11_3_cada_item_que_falha_reprova_so_ele_e_diz_o_que_fazer(trocas, esperado):
    itens = conferir(**trocas)
    assert reprovados(itens) == esperado
    assert all(i.o_que_fazer for i in itens if not i.ok)


@pytest.mark.parametrize("leitura", [n for n, _ in inspect.getmembers(Boa, inspect.isfunction)])
def test_spec_11_3_item_ilegivel_reprova_e_diz_como_conferir_a_mao(leitura):
    vezes = []

    def quebrar(*_):
        vezes.append(1)
        raise OSError("sem acesso")

    itens = conferir(**{leitura: quebrar})
    falhas = [i for i in itens if not i.ok]
    assert falhas and len(falhas) < len(itens), "os outros itens tem de ser lidos assim mesmo"
    assert all("nao consegui ler (sem acesso)" in i.valor and "Confira a mao" in i.o_que_fazer for i in falhas)
    if leitura in ("windows", "amostra"):
        assert len(vezes) == 1, "a leitura demorada nao se repete"


def test_spec_11_3_verificar_mostra_nao_rode_ou_maquina_pronta(monkeypatch, capsys):
    monkeypatch.setattr(maquina, "Leituras", Boa)
    assert conferencia.verificar() == 0
    assert "MAQUINA PRONTA" in capsys.readouterr().out
    monkeypatch.setattr(Boa, "cpus_do_wsl", lambda self: 4)
    assert conferencia.verificar() == 1
    saida = capsys.readouterr().out
    assert "NÃO RODE" in saida and ".wslconfig" in saida


def test_spec_11_3_powercfg_e_lido_em_qualquer_lingua():
    assert maquina.segundos_na_tomada(POWERCFG) == 1800
    with pytest.raises(IndexError):
        maquina.segundos_na_tomada("Parametros invalidos")


def test_req_i05_ajustes_pedidos_vem_do_arquivo_que_o_autor_copia():
    assert maquina.ajustes_pedidos() == {
        "net.ipv4.ip_local_port_range": "10000 65000",
        "net.ipv4.ip_local_reserved_ports": "15432,18080-18083",
        "net.netfilter.nf_conntrack_max": "524288"}


def test_spec_11_2_versoes_sem_dado_pessoal():
    versoes = maquina.versoes()
    assert versoes["Ubuntu"].startswith("Ubuntu 24.04") and versoes["Python"].startswith("3.12")
    assert all(versoes.values())
    texto = " ".join(versoes.values())
    assert os.uname().nodename not in texto and Path.home().name not in texto
