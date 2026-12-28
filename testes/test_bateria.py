"""O que rodar e quando parar (SPEC 8.5 e 8.6), com executor simulado."""

import errno
import os
import random
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest

import bateria_simulada
from bateria_simulada import CONFIG, ETAPAS, PLANO, REINICIO_S, Executor, rodar
from experimento import bateria, configuracao
from experimento.bateria import Fim
from experimento.campanha import Campanha, Situacao
from experimento.execucao import TesteInterrompido

NOITE_1 = [t for t in PLANO if t.bateria == 1]
POUCOS = NOITE_1[:10]  # as 7 da primeira combinacao e 3 da segunda


def situacoes(pasta: Path, testes: list) -> list[Situacao]:
    campanha = Campanha(pasta, CONFIG["limites"]["max_refacoes"])
    return [campanha.situacao(campanha.tentativas(t.id)) for t in testes]


def ids(executor: Executor) -> list[str]:
    return [t.id for t in executor.testes]


# --- ordem, reinicio e identidade ---

def test_req_e05_bateria_inteira_na_ordem_do_plano_e_depois_nao_faz_nada(tmp_path, capsys):
    executor = Executor()
    assert rodar(tmp_path, 1, executor).fim is Fim.TERMINOU
    assert ids(executor) == [t.id for t in NOITE_1]
    assert [t.reinicia for t in executor.testes] == [t.reinicia for t in NOITE_1]
    assert set(situacoes(tmp_path, NOITE_1)) == {Situacao.VALIDO}

    de_novo = Executor()
    resultado = rodar(tmp_path, 1, de_novo, derrubar=lambda: pytest.fail("nao era para mexer em nada"))
    assert resultado.fim is Fim.JA_TERMINADA and "ja terminou" in resultado.mensagem
    assert de_novo.testes == []


def test_req_g05_o_n_da_semente_e_a_rodada_na_matriz_e_a_bateria_nas_complementares(tmp_path):
    executor = Executor()
    rodar(tmp_path, 2, executor)
    assert {(t.uso, t.n) for t in executor.testes} == {("r2", "2"), ("r5", "5"), ("k2", "2")}
    assert all(t.bateria == 2 and t.rodada == (0 if t.uso == "k2" else int(t.n)) for t in executor.testes)


def test_req_n09_posicao_e_teste_anterior(tmp_path):
    executor = Executor()
    rodar(tmp_path, 1, executor, POUCOS)
    assert [t.posicao_na_combinacao for t in executor.testes] == [1, 2, 3, 4, 5, 6, 7, 1, 2, 3]
    assert [t.teste_anterior for t in executor.testes] == [None, *[t.id for t in POUCOS[:-1]]]


# --- retomada ---

def test_req_e04_ao_continuar_derruba_os_conteineres_e_recria_b(tmp_path, capsys):
    def cair_no_quarto(teste, pasta):
        if teste.ordem == 4:
            raise KeyboardInterrupt
        Executor()(teste, pasta)

    with pytest.raises(KeyboardInterrupt):
        rodar(tmp_path, 1, cair_no_quarto, POUCOS)
    derrubadas, executor = [], Executor()
    assert rodar(tmp_path, 1, executor, POUCOS, derrubar=lambda: derrubadas.append(1)).fim is Fim.TERMINOU
    assert derrubadas == [1]
    assert ids(executor) == [t.id for t in POUCOS[3:]]
    primeiro = executor.testes[0]
    assert primeiro.reinicia and not POUCOS[3].reinicia
    assert primeiro.tentativa == 1, "interrupcao nao conta como tentativa"
    assert (primeiro.posicao_na_combinacao, primeiro.teste_anterior) == (1, None)
    assert [p.name for p in (tmp_path / "interrompidos").iterdir()] == [f"{POUCOS[3].id}-1-1"]


def test_req_e02_corrompido_e_dito_e_refeito(tmp_path, capsys):
    rodar(tmp_path, 1, Executor(), POUCOS)
    (tmp_path / "testes" / POUCOS[2].id / "tentativa-1" / "c_chamadas.csv.gz").write_text("outro")
    capsys.readouterr()
    executor = Executor()
    assert rodar(tmp_path, 1, executor, POUCOS).fim is Fim.TERMINOU
    saida = capsys.readouterr().out
    assert POUCOS[2].id in saida and "c_chamadas.csv.gz" in saida
    assert [(t.id, t.tentativa) for t in executor.testes] == [(POUCOS[2].id, 2)]


@pytest.mark.parametrize("depois", [False, True])
def test_req_e03_queda_em_cada_fsync_e_cada_rename(tmp_path, monkeypatch, depois):
    """Cai antes ou depois da n-esima operacao, para todo n, e continua. Nada se perde nem se repete."""
    class Queda(BaseException):
        pass

    contagem = {"n": 0, "cair_em": 0}

    def com_queda(original):
        def operacao(*argumentos):
            contagem["n"] += 1
            cair = contagem["n"] == contagem["cair_em"]
            if cair and not depois:
                raise Queda
            original(*argumentos)
            if cair:
                raise Queda
        return operacao

    monkeypatch.setattr(os, "fsync", com_queda(os.fsync))
    monkeypatch.setattr(os, "rename", com_queda(os.rename))
    testes = NOITE_1[:3]
    quedas = 0
    while True:
        pasta = tmp_path / str(quedas)
        contagem.update(n=0, cair_em=quedas + 1)
        try:
            rodar(pasta, 1, Executor(), testes)
            break  # ja passou da ultima operacao
        except Queda:
            quedas += 1
        contagem["cair_em"] = 0
        rodar(pasta, 1, Executor(), testes)
        validas = Counter(p.parent.parent.name for p in pasta.glob("testes/*/*/CONCLUIDO.json"))
        assert validas == {t.id: 1 for t in testes}, f"queda na operacao {quedas}"
        assert set(situacoes(pasta, testes)) == {Situacao.VALIDO}
    assert quedas >= 3 * 9


def test_req_e02_a_e05_quarenta_quedas_com_sigkill(tmp_path, capsys):
    """SPEC 12: queda sem perda nem duplicacao."""
    sorteio = random.Random(20261228)
    comando = [sys.executable, bateria_simulada.__file__, str(tmp_path)]
    ambiente = os.environ | {"PYTHONPATH": str(configuracao.RAIZ)}
    abrir = {"env": ambiente, "stdout": subprocess.PIPE, "text": True}
    for _ in range(40):
        with subprocess.Popen(comando, **abrir) as processo:
            assert processo.stdout.readline() == "pronto\n"
            time.sleep(sorteio.uniform(0, 0.3))
            processo.kill()
        assert processo.returncode == -9, "a bateria acabou antes da queda"
    validos_antes = situacoes(tmp_path, NOITE_1).count(Situacao.VALIDO)
    assert subprocess.run(comando, **abrir).returncode == 0

    campanha = Campanha(tmp_path, 2)
    tentativas = {t.id: campanha.tentativas(t.id) for t in NOITE_1}
    validas = Counter(sum(t.valida for t in lista) for lista in tentativas.values())
    invalidas = sum(not t.valida for lista in tentativas.values() for t in lista)
    interrompidos = len(list((tmp_path / "interrompidos").iterdir()))
    with capsys.disabled():
        print(f"\n40 quedas com SIGKILL: {len(tentativas)} testes planejados; {validas[1]} com exatamente uma "
              f"tentativa valida; {validas[0]} perdidos; {sum(n for v, n in validas.items() if v > 1)} duplicados; "
              f"{invalidas} invalidas e refeitas; {interrompidos} interrompidos; "
              f"{validos_antes} ja validos na ultima queda.")
    assert validas == {1: 159}
    assert invalidas == sum(t.ordem % 20 == 0 for t in NOITE_1)
    assert all(t.defeito is None for lista in tentativas.values() for t in lista)
    assert {p.name for p in (tmp_path / "testes").iterdir()} == set(tentativas)
    assert not list((tmp_path / "em_andamento").iterdir())
    assert interrompidos > 0


# --- invalidos ---

def test_req_e07_invalido_vai_para_o_fim_da_fila_com_b_recriado(tmp_path):
    ruins = {POUCOS[1].id, POUCOS[4].id}
    executor = Executor(invalido=lambda t: t.id in ruins and t.tentativa < (3 if t.id == POUCOS[1].id else 2))
    assert rodar(tmp_path, 1, executor, POUCOS).fim is Fim.TERMINOU
    assert ids(executor) == [t.id for t in POUCOS] + [POUCOS[1].id, POUCOS[4].id, POUCOS[1].id]
    assert [(t.tentativa, t.reinicia, t.posicao_na_combinacao) for t in executor.testes[10:]] == [
        (2, True, 1), (2, True, 1), (3, True, 1)]


def test_req_e06_tres_invalidos_do_mesmo_teste_viram_falhou(tmp_path):
    executor = Executor(invalido=lambda t: t.id == POUCOS[1].id)
    resultado = rodar(tmp_path, 1, executor, POUCOS)
    assert resultado.fim is Fim.TERMINOU
    assert ids(executor).count(POUCOS[1].id) == 3
    assert situacoes(tmp_path, POUCOS).count(Situacao.FALHOU) == 1
    assert POUCOS[1].id in resultado.mensagem
    assert rodar(tmp_path, 1, Executor(), POUCOS).fim is Fim.JA_TERMINADA


def test_req_e13_tres_invalidos_seguidos_param_e_a_contagem_recomeca(tmp_path):
    executor = Executor(invalido=lambda t: t.ordem in (2, 4, 5, 6))
    resultado = rodar(tmp_path, 1, executor, POUCOS)
    assert resultado.fim is Fim.INVALIDOS
    assert ids(executor) == [t.id for t in POUCOS[:6]]
    assert "VAL03" in resultado.mensagem and "VAL01" not in resultado.mensagem
    assert all(t.id in resultado.mensagem for t in POUCOS[3:6])

    executor = Executor(invalido=lambda t: t.ordem in (7, 8))
    rodar(tmp_path, 1, executor, POUCOS)
    assert ids(executor)[:4] == [t.id for t in POUCOS[6:]], "a contagem tinha de recomecar"


# --- invariantes, erros e limite ---

def test_req_m04_violacao_para_a_bateria_e_impede_continuar(tmp_path):
    executor = Executor(violacao=lambda t: t.ordem == 3)
    resultado = rodar(tmp_path, 1, executor, POUCOS)
    assert resultado.fim is Fim.INVARIANTE and len(executor.testes) == 3
    assert POUCOS[2].id in resultado.mensagem and "duplicidade" in resultado.mensagem
    for qual in (1, 2, "extra"):
        de_novo = Executor()
        assert rodar(tmp_path, qual, de_novo).fim is Fim.INVARIANTE
        assert de_novo.testes == []


@pytest.mark.parametrize("erro", [OSError(errno.ENOSPC, "No space left on device"),
                                  TesteInterrompido("O k6 saiu com o codigo 137.")])
def test_req_e03_erro_para_a_bateria_e_conta_como_interrompido(tmp_path, erro):
    def falhar(teste, pasta):
        (pasta / "a_pagamentos.csv.gz").write_text("pela metade")
        raise erro

    resultado = rodar(tmp_path, 1, falhar, POUCOS)
    assert resultado.fim is Fim.INTERROMPIDA
    assert str(erro) in resultado.mensagem and POUCOS[0].id in resultado.mensagem
    assert set(situacoes(tmp_path, POUCOS)) == {Situacao.PENDENTE}
    executor = Executor()
    rodar(tmp_path, 1, executor, POUCOS)
    assert executor.testes[0].tentativa == 1


def _cair(executor: Executor, vezes: int, ordem: int, erro: Exception):
    """Executor que cai nas primeiras `vezes` em que o teste `ordem` roda."""
    quedas = []

    def executar(teste, pasta):
        if teste.ordem == ordem and len(quedas) < vezes:
            quedas.append(teste)
            (pasta / "a_pagamentos.csv.gz").write_text("pela metade")
            raise erro
        executor(teste, pasta)
    return executar, quedas


def test_req_e04_queda_e_refeita_sozinha_no_mesmo_lugar_da_ordem(tmp_path, capsys):
    executor, derrubadas = Executor(), []
    executar, quedas = _cair(executor, 2, ordem=3, erro=TesteInterrompido("O k6 saiu com o codigo 137."))
    resultado = rodar(tmp_path, 1, executar, POUCOS, derrubar=lambda: derrubadas.append(1))
    assert resultado.fim is Fim.TERMINOU
    assert ids(executor) == [t.id for t in POUCOS]
    assert len(quedas) == 2 and len(derrubadas) == 3  # o comeco e uma por queda
    refeito = executor.testes[2]
    assert (refeito.tentativa, refeito.reinicia, refeito.posicao_na_combinacao) == (1, True, 1)
    assert not POUCOS[2].reinicia
    assert len(list((tmp_path / "interrompidos").iterdir())) == 2
    anotadas = [e for e in Campanha(tmp_path, 2).diario() if e["evento"] == "queda"]
    assert [(e["teste"], e["erro"]) for e in anotadas] == [(POUCOS[2].id, "O k6 saiu com o codigo 137.")] * 2
    assert "O k6 saiu com o codigo 137." in capsys.readouterr().out


def test_req_e04_tres_quedas_seguidas_do_mesmo_teste_param(tmp_path):
    executor = Executor()
    executar, quedas = _cair(executor, 99, ordem=3, erro=TesteInterrompido("C nao respondeu"))
    resultado = rodar(tmp_path, 1, executar, POUCOS)
    assert resultado.fim is Fim.INTERROMPIDA and len(quedas) == 3
    assert ids(executor) == [t.id for t in POUCOS[:2]]
    assert "C nao respondeu" in resultado.mensagem and "3 vezes seguidas" in resultado.mensagem
    assert situacoes(tmp_path, POUCOS)[2] is Situacao.PENDENTE


def test_req_e03_erro_de_disco_nao_e_repetido(tmp_path):
    executar, quedas = _cair(Executor(), 99, ordem=3, erro=OSError(errno.ENOSPC, "No space left on device"))
    assert rodar(tmp_path, 1, executar, POUCOS).fim is Fim.INTERROMPIDA
    assert len(quedas) == 1


def test_req_e08_o_limite_vale_tambem_para_a_repeticao(tmp_path):
    relogio = {"s": 0.0}

    def cair_devagar(teste, pasta):
        relogio["s"] += 1000
        raise TesteInterrompido("caiu")

    limite = CONFIG["limites"]["reserva_final_s"] + 1100
    resultado = rodar(tmp_path, 1, cair_devagar, POUCOS, limite, lambda: relogio["s"])
    assert resultado.fim is Fim.LIMITE and relogio["s"] == 1000


def test_req_e03_erro_ao_gravar_o_concluido(tmp_path, monkeypatch):
    fsync = os.fsync

    def disco_cheio(descritor: int) -> None:
        if "em_andamento" in os.readlink(f"/proc/self/fd/{descritor}"):
            raise OSError(errno.ENOSPC, "No space left on device")
        fsync(descritor)

    monkeypatch.setattr(os, "fsync", disco_cheio)
    executor = Executor()
    assert rodar(tmp_path, 1, executor, POUCOS).fim is Fim.INTERROMPIDA
    assert len(executor.testes) == 1
    assert set(situacoes(tmp_path, POUCOS)) == {Situacao.PENDENTE}


def test_req_e08_limite_que_so_comporta_32_testes(tmp_path):
    """SPEC 12: o 33o nao comeca e aparece como PENDENTE."""
    executor = Executor()
    reserva = CONFIG["limites"]["reserva_final_s"]
    # S0 dura o mesmo que o executor simula; so testes de 180 s, para a conta ser exata
    testes = [t for t in NOITE_1 if t.cenario not in ("SA2", "SC1")][:40]
    esperado = Executor()
    rodar(tmp_path / "conta", 1, esperado, testes[:32])
    limite = esperado.agora_s + reserva
    resultado = rodar(tmp_path / "c", 1, executor, testes, limite, lambda: executor.agora_s)
    assert resultado.fim is Fim.LIMITE and "./exp bateria 1" in resultado.mensagem
    assert len(executor.testes) == 32
    assert situacoes(tmp_path / "c", testes) == [Situacao.VALIDO] * 32 + [Situacao.PENDENTE] * 8


def _manifesto(cenario: str, carga: float, reinicio: float | None = None) -> dict:
    return {"cenario": cenario, "reiniciouB": reinicio is not None,
            "duracaoS": ETAPAS | {"carga": carga, "reinicio": reinicio or 0.0}}


def test_req_e08_previsto_usa_campanha_depois_preparacao_depois_spec():
    outras = sum(ETAPAS.values()) - ETAPAS["carga"]
    validos = [_manifesto("S0", 150), _manifesto("S0", 170, reinicio=90), _manifesto("SC1", 280)]
    preparacao = {"S0": 500.0, "SA1": 200.0, "reinicio": 60.0}
    assert bateria.previsto_s(validos, preparacao, CONFIG, "S0", reinicia=False) == outras + 170
    assert bateria.previsto_s(validos, preparacao, CONFIG, "S0", reinicia=True) == outras + 170 + 90
    assert bateria.previsto_s([], preparacao, CONFIG, "SA1", reinicia=True) == 260
    # tabela 8.1
    assert [bateria.previsto_s([], {}, CONFIG, c, reinicia=False) for c in ("S0", "SA2", "SC1", "L200")] == [
        180, 210, 300, 180]
    assert bateria.previsto_s([], {}, CONFIG, "S0", reinicia=True) == 180 + REINICIO_S


def test_req_e08_so_testes_validos_entram_no_previsto(tmp_path):
    """O invalido demorou 1.000 s. Se contasse, o segundo teste nao caberia."""
    executor = Executor(invalido=lambda t: t.ordem == 1)
    etapas = dict(ETAPAS)

    def com_invalido_lento(teste, pasta):
        ETAPAS["carga"] = 1000.0 if teste.ordem == 1 and teste.tentativa == 1 else etapas["carga"]
        try:
            executor(teste, pasta)
        finally:
            ETAPAS.update(etapas)

    mesmos = [t for t in NOITE_1 if t.cenario == POUCOS[0].cenario][:3]
    limite = CONFIG["limites"]["reserva_final_s"] + 600
    assert rodar(tmp_path, 1, com_invalido_lento, mesmos, limite).fim is Fim.TERMINOU


# --- bateria extra ---

def test_req_e09_extra_so_depois_das_quatro(tmp_path):
    for b in (1, 2, 3):
        rodar(tmp_path, b, Executor(), limite_s=0)
    executor = Executor()
    resultado = rodar(tmp_path, "extra", executor)
    assert resultado.fim is Fim.CEDO and "4" in resultado.mensagem
    assert executor.testes == []


def test_req_e09_extra_roda_so_o_que_falta_na_ordem_do_plano(tmp_path):
    por_noite = {b: [t for t in PLANO if t.bateria == b][:4] for b in (1, 2, 3, 4)}
    testes = [t for noite in por_noite.values() for t in noite]
    a_refazer, falhou = por_noite[1][2], por_noite[2][0]

    def com_queda_no_refazer(executor):
        def executar(teste, pasta):
            if teste.id == a_refazer.id and teste.tentativa == 2:
                raise TesteInterrompido("caiu")
            executor(teste, pasta)
        return executar

    rodar(tmp_path, 1, com_queda_no_refazer(Executor(invalido=lambda t: t.id == a_refazer.id)), testes)
    rodar(tmp_path, 2, Executor(invalido=lambda t: t.id == falhou.id), testes)
    rodar(tmp_path, 3, Executor(), testes, limite_s=0)  # nenhum cabe
    rodar(tmp_path, 4, Executor(), testes)

    executor = Executor()
    assert rodar(tmp_path, "extra", executor, testes).fim is Fim.TERMINOU
    assert ids(executor) == [t.id for t in [a_refazer, *por_noite[3]]]
    assert executor.testes[0].tentativa == 2 and executor.testes[0].reinicia
    assert Counter(situacoes(tmp_path, testes)) == {Situacao.VALIDO: 15, Situacao.FALHOU: 1}
    assert rodar(tmp_path, "extra", Executor(), testes).fim is Fim.JA_TERMINADA
