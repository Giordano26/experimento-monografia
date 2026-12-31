"""./exp preparar, com executor simulado (REQ-X02 e REQ-P01 a P06)."""

import signal
from pathlib import Path

import pytest

import sintetico
from bateria_simulada import CONFIG
from campanha_pronta import PROJETO
from experimento import calibracao, cli, liberacao, plano, preparacao, status, travas
from experimento.campanha import Campanha, Tentativa
from experimento.execucao import TesteInterrompido
from experimento.maquina import Item
from experimento.progresso import Painel
from experimento.travas import Recusa
from preparacao_simulada import Simulada

TUDO = "adm+blk+cb+rt"
OS_24 = (["gerador", "prep-x1", "prep-x2", "prep-x3"]
         + [f"prep.{c}.{s}" for c in ("base", "adm_blk_cb_rt") for s in ("S0", "SA1", "SA2", "SC1", "SC2", "SC3", "SC4")]
         + [f"prep-v{i}.blk.SA1" for i in (1, 2, 3)] + [f"prep-v{i}.blk_rt.SC4" for i in (1, 2, 3)])


@pytest.fixture
def prep(tmp_path: Path) -> Simulada:
    return Simulada(tmp_path / "final")


@pytest.fixture
def sem_queda(prep) -> Simulada:
    """Comecada, e com a queda ja feita: a preparacao roda inteira neste processo."""
    prep.comecar()
    prep.ja_caiu()
    return prep


def ids(prep: Simulada) -> list[str]:
    return [t.id for t in prep.testes]


# --- o caminho todo ---

def test_req_p04_o_caminho_todo_com_o_vigia_e_sigkill_de_verdade(prep):
    prep.comecar()
    assert prep.rodar() == 0
    c = prep.campanha
    assert [t for t in OS_24 if len(prep.tentativas(t)) != 1] == []
    [refeito] = c.tentativas("prep-queda.base.S0")
    assert refeito.valida
    assert [p.name for p in (c.pasta / "interrompidos").iterdir()] == ["prep-queda.base.S0-1-1"]
    assert sum(e["evento"] == calibracao.EVENTO_QUEDA for e in c.diario()) == 1, "a queda e provocada uma vez so"
    assert prep.calibracao["completa"] and "INCOMPLETA" not in prep.relatorio
    hash_ = liberacao.hash_atual(prep.pasta, CONFIG, PROJETO)
    assert f"./exp liberar --hash {hash_}" in prep.relatorio


def test_spec_11_1_ordem_reinicios_e_sementes(sem_queda):
    assert sem_queda.rodar_aqui() == 0
    assert ids(sem_queda) == [*OS_24, "prep-queda.base.S0"]
    com_b = sem_queda.testes[4:]
    assert [t.id for t in com_b if t.reinicia] == [
        "prep.base.S0", "prep.adm_blk_cb_rt.S0", "prep-v1.blk.SA1", "prep-v1.blk_rt.SC4", "prep-queda.base.S0"]
    assert {t.n for t in com_b[:14]} == {"prep1"} and [t.n for t in com_b[14:17]] == ["prep1", "prep2", "prep3"]
    assert com_b[-1].n == "prep1"
    gerador, *xs = sem_queda.testes[:4]
    assert (gerador.n, [t.n for t in xs]) == ("gerador", ["prep1", "prep2", "prep3"])
    assert gerador.trechos == ((0, 60, 566.0),) and gerador.drenando
    assert xs[0].trechos == ((-15, 0, pytest.approx(396.2)), (0, 60, pytest.approx(396.2))) and not xs[0].drenando


def test_req_p02_testes_da_preparacao_ficam_fora_da_campanha(sem_queda):
    sem_queda.rodar_aqui()
    assert not (sem_queda.pasta / "testes").exists() and not (sem_queda.pasta / "conferencias").exists()


def test_req_f03_plano_nasce_no_inicio(prep):
    prep.comecar()
    assert (prep.pasta / "plano.csv").read_text() == plano.para_csv(plano.gerar(CONFIG))
    assert not prep.calibracao["completa"] and prep.calibracao["commit"] == PROJETO.commit
    assert "./exp preparar" in status.texto(CONFIG, prep.pasta, lambda: PROJETO)


# --- calibracao (REQ-P01, N01, F02) ---

def test_req_p01_calibracao_guarda_o_que_as_travas_e_a_noite_leem(sem_queda):
    sem_queda.y = {"prep-v1.blk.SA1": 0.66, "prep-v2.blk.SA1": 0.721}
    sem_queda.rodar_aqui()
    c = sem_queda.calibracao
    assert c["x"] == 283 and c["medidasX"] == [283.8, 283.2, 284.1]
    assert set(sem_queda.xs) == {283}, "os testes com B usam o x medido (REQ-F02)"
    assert c["delta"] == 0.07, "0,061 arredondado para cima"
    assert c["referencias"] == {"latencia_p50_ms": 110.0, "vazao_util": 280.0}
    assert c["duracaoS"] == dict.fromkeys(["S0", "SA1", "SA2", "SC1", "SC2", "SC3", "SC4"], 180.0) | {"reinicio": 75.0}
    assert (c["sha256"], c["imagens"]) == (dict(PROJETO.sha256), dict(PROJETO.imagens))
    assert liberacao.preparacao_concluida(sem_queda.pasta) == c


@pytest.mark.parametrize("amplitudes, esperado", [
    ([0.0, 0.0], 0.05), ([0.05, 0.01], 0.05), ([0.0500001, 0.0], 0.05), ([0.051, 0.0], 0.06), ([0.02, 0.07], 0.07),
    ([0.0, 0.0801], 0.09)])
def test_req_n01_delta(amplitudes, esperado):
    assert calibracao.delta(amplitudes, CONFIG) == esperado


def test_req_p01_as_medidas_saem_dos_arquivos_do_teste(tmp_path):
    dados, manifesto = sintetico.montar("S0")
    dados["b_amostras"].loc[5, "filaTomcat"] = 71
    dados["c_amostras"].loc[9, "na_fila"] = 1300
    for nome, tabela in dados.items():
        tabela.to_csv(tmp_path / f"{nome}.csv.gz", index=False)
    m = calibracao.medir_do_disco(Tentativa(1, tmp_path, None, manifesto), CONFIG)
    assert (m["y"], m["fila_b_max"], m["fila_c_max"]) == (1.0, 71, 1300)
    assert m["latencia_p50_ms"] == pytest.approx(109) and m["vazao_util"] == pytest.approx(0.8 * 283, rel=0.05)


@pytest.mark.parametrize("medidas, x", [([250.0, 251.9, 260.0], 251), ([300.0, 299.0, 298.0], 299)])
def test_req_p03_x_fora_da_faixa_segue_ate_o_fim_e_nao_ajusta_nada(sem_queda, medidas, x):
    antes = (cli.configuracao.RAIZ / "config.yml").read_bytes()
    sem_queda.x = medidas
    assert sem_queda.rodar_aqui() == 0
    assert set(sem_queda.xs) == {x} == {sem_queda.calibracao["x"]} and sem_queda.calibracao["completa"]
    topo = sem_queda.relatorio.split("## 0. Fora da faixa")[1].split("\n## ")[0]
    assert f"x = {x}" in topo
    assert (cli.configuracao.RAIZ / "config.yml").read_bytes() == antes


# --- retomada (REQ-P05, P06) ---

class Parada(BaseException):
    """Faz o papel de uma queda sem aviso: nada a trata."""


@pytest.mark.parametrize("onde", ["gerador", "prep-x2", "prep.base.SC1", "prep-v2.blk.SA1", "prep-queda.base.S0"])
def test_req_p06_cada_passo_retoma_de_onde_parou(sem_queda, onde):
    def cair(teste) -> None:
        if teste.id == onde:
            raise Parada

    sem_queda.antes = cair
    with pytest.raises(Parada):
        sem_queda.rodar_aqui()
    feitos = ids(sem_queda)[:-1]
    assert not sem_queda.calibracao["completa"]

    sem_queda.antes, sem_queda.testes = lambda t: None, []
    sem_queda.comecar()
    assert sem_queda.rodar_aqui() == 0
    assert feitos + ids(sem_queda) == [*OS_24, "prep-queda.base.S0"]
    primeiro_com_b = next((t for t in sem_queda.testes if hasattr(t, "reinicia")))
    assert primeiro_com_b.reinicia
    assert {t.tentativa for t in sem_queda.testes} == {1}, "interrupcao nao gasta tentativa"


def test_req_p05_invalido_e_refeito_uma_vez_ao_fim_do_passo(sem_queda):
    sem_queda.invalido = lambda t: t.id == "prep.base.SA1" and t.tentativa == 1
    assert sem_queda.rodar_aqui() == 0
    feitos = ids(sem_queda)
    assert feitos.count("prep.base.SA1") == 2 and feitos[18] == "prep.base.SA1", "depois do ultimo teste do passo 4"
    assert sem_queda.testes[18].reinicia
    assert sem_queda.calibracao["completa"]


def test_req_p05_invalido_duas_vezes_segue_e_vai_para_fora_da_faixa(sem_queda):
    sem_queda.invalido = lambda t: t.id == "prep.base.SA1"
    assert sem_queda.rodar_aqui() == 0
    assert ids(sem_queda).count("prep.base.SA1") == 2 and sem_queda.calibracao["completa"]
    assert "prep.base.SA1" in sem_queda.relatorio.split("## 0. Fora da faixa")[1].split("\n## ")[0]


@pytest.mark.parametrize("id_teste", ["prep-v2.blk.SA1", "prep-v3.blk_rt.SC4", "prep.base.S0"])
def test_req_p05_sem_uma_medida_fica_incompleta_e_liberar_recusa(sem_queda, id_teste):
    sem_queda.invalido = lambda t: t.id == id_teste
    assert sem_queda.rodar_aqui() == 1
    assert "prep-queda.base.S0" in ids(sem_queda), "o programa segue ate o relatorio"
    assert not sem_queda.calibracao["completa"]
    assert "INCOMPLETA" in sem_queda.relatorio.splitlines()[1] and id_teste in sem_queda.relatorio
    hash_ = liberacao.hash_atual(sem_queda.pasta, CONFIG, PROJETO)
    assert hash_ not in sem_queda.relatorio.split("## 9.")[1]
    with pytest.raises(Recusa, match="nao terminou"):
        liberacao.liberar(Campanha(sem_queda.pasta, 2), CONFIG, PROJETO, hash_, None, ler=lambda _: "revisado")

    # Chamar de novo da mais uma tentativa, e so a quem falta
    sem_queda.testes = []
    sem_queda.comecar()
    assert sem_queda.rodar_aqui() == 1 and ids(sem_queda) == [id_teste]
    sem_queda.invalido, sem_queda.testes = lambda t: False, []
    assert sem_queda.rodar_aqui() == 0 and [(t.id, t.tentativa) for t in sem_queda.testes] == [(id_teste, 4)]
    assert sem_queda.calibracao["completa"]


def test_req_p05_sem_as_tres_medidas_de_x_nada_com_b_roda(sem_queda):
    """Os testes com B usam o x medido (REQ-F02): sem ele, nao ha com que rodar."""
    sem_queda.invalido = lambda t: t.id == "prep-x3"
    assert sem_queda.rodar_aqui() == 1
    assert ids(sem_queda) == ["gerador", "prep-x1", "prep-x2", "prep-x3", "prep-x3"]
    assert "INCOMPLETA" in sem_queda.relatorio and "prep-x3" in sem_queda.relatorio


def test_req_p06_completa_nao_faz_nada(sem_queda, capsys):
    sem_queda.rodar_aqui()
    assert sem_queda.comecar(ler=lambda _: pytest.fail("perguntou")) is False
    assert "ja terminou" in capsys.readouterr().out


# --- paradas: toda parada gera o relatorio (REQ-P06) ---

def test_req_p05_violacao_de_invariante_para_e_so_o_recomeco_serve(sem_queda):
    sem_queda.violacao = lambda t: t.id == "prep.base.SA2"
    assert sem_queda.rodar_aqui() == 1
    assert ids(sem_queda)[-1] == "prep.base.SA2"
    assert "INCOMPLETA" in sem_queda.relatorio.splitlines()[1] and "DEFEITO" in sem_queda.relatorio
    sem_queda.testes = []
    assert sem_queda.rodar_aqui() == 1 and sem_queda.testes == [], "repetir nao passa por cima do defeito"


def cair_em(id_teste: str, erro: BaseException):
    def antes(teste) -> None:
        if teste.id == id_teste:
            raise erro
    return antes


@pytest.mark.parametrize("erro, texto", [(TesteInterrompido("C nao respondeu"), "C nao respondeu"),
                                         (OSError("disco cheio"), "disco cheio"), (KeyboardInterrupt(), "abortada")])
def test_req_p06_queda_erro_de_disco_e_aborto_geram_relatorio(sem_queda, erro, texto):
    sem_queda.antes = cair_em("prep.base.SA2", erro)
    assert sem_queda.rodar_aqui() == 1
    assert "INCOMPLETA" in sem_queda.relatorio.splitlines()[1] and texto in sem_queda.relatorio


def test_req_p06_ctrl_c_uma_vez_termina_o_teste_atual_e_para(sem_queda):
    sem_queda.antes = lambda t: signal.raise_signal(signal.SIGINT) if t.id == "prep.base.S0" else None
    assert sem_queda.rodar_aqui() == 1
    assert ids(sem_queda)[-1] == "prep.base.S0" and sem_queda.tentativas("prep.base.S0") == [1]
    assert "INCOMPLETA" in sem_queda.relatorio


def test_spec_11_1_maquina_reprovada_para_antes_de_medir(sem_queda):
    sem_queda.maquina = [Item("Energia", "na bateria", "na tomada", False, "Ligue na tomada.")]
    assert sem_queda.rodar_aqui() == 1
    assert sem_queda.testes == [] and "na bateria" in sem_queda.relatorio and "INCOMPLETA" in sem_queda.relatorio


def test_req_p06_projeto_mudado_no_meio_para_antes_do_teste_seguinte(sem_queda):
    sem_queda.antes = lambda t: sem_queda.mudar_projeto(commit="b" * 40) if t.id == "prep-x1" else None
    assert sem_queda.rodar_aqui() == 1
    assert ids(sem_queda)[-1] == "prep-x1" and "--do-zero" in sem_queda.relatorio


# --- comecar e recomecar (REQ-P06, X04) ---

def test_req_x04_preparar_so_comeca_com_a_palavra(prep):
    with pytest.raises(Recusa, match="preparar"):
        prep.comecar(ler=lambda _: "sim")
    assert not prep.pasta.exists()


def test_req_p06_git_sujo_recusa(prep):
    prep.mudar_projeto(sem_registro=(" M gerador/gerador.js",))
    with pytest.raises(Recusa, match="gerador/gerador.js"):
        prep.comecar()


@pytest.mark.parametrize("mudanca, nome", [
    ({"commit": "b" * 40}, "commit"),
    ({"sha256": PROJETO.sha256 | {"config.yml": "0" * 64}}, "config.yml"),
    ({"imagens": PROJETO.imagens | {"gateway": "sha256:outra"}}, "gateway")])
def test_req_p06_mudanca_no_meio_exige_do_zero(prep, mudanca, nome):
    prep.comecar()
    prep.mudar_projeto(**mudanca)
    with pytest.raises(Recusa, match="--do-zero") as erro:
        prep.comecar(ler=lambda _: pytest.fail("perguntou"))
    assert nome in str(erro.value)
    assert prep.comecar(do_zero=True)
    assert prep.calibracao["commit"] == prep.projeto.commit


def test_req_p06_do_zero_move_e_nao_apaga(sem_queda):
    sem_queda.rodar_aqui()
    pasta = sem_queda.pasta
    antes = {p.relative_to(pasta): p.read_bytes() for p in pasta.rglob("*") if p.is_file()}
    assert sem_queda.comecar(do_zero=True)
    [guardada] = (pasta / "preparacao-anterior").iterdir()
    movidos = {p.relative_to(guardada): p.read_bytes() for p in guardada.rglob("*") if p.is_file()}
    de_volta = {(Path("relatorios") / n if n.name == "preparacao.md" else n): b for n, b in movidos.items()}
    assert de_volta == {n: b for n, b in antes.items() if n.name != "diario.jsonl" or n.parts[0] == "preparacao"}
    assert not sem_queda.calibracao["completa"] and sem_queda.tentativas("prep-x1") == []


def test_req_p06_do_zero_interrompido_no_meio_nao_aproveita_teste_antigo(sem_queda):
    sem_queda.rodar_aqui()
    (sem_queda.pasta / "calibracao.json").unlink()  # movida; a queda veio antes de mover o resto
    with pytest.raises(Recusa, match="--do-zero"):
        sem_queda.comecar()
    assert sem_queda.comecar(do_zero=True) and sem_queda.tentativas("prep-x1") == []


def test_req_p06_do_zero_recusa_com_a_campanha_liberada(sem_queda):
    sem_queda.rodar_aqui()
    liberacao.liberar(Campanha(sem_queda.pasta, 2), CONFIG, PROJETO,
                      liberacao.hash_atual(sem_queda.pasta, CONFIG, PROJETO), None, ler=lambda _: "revisado")
    with pytest.raises(Recusa, match="liberada"):
        sem_queda.comecar(do_zero=True)
    assert sem_queda.calibracao["completa"]


# --- vigia (REQ-P04) ---

def test_req_p04_o_vigia_so_refaz_a_queda_de_proposito(prep):
    """Um SIGKILL que ninguem pediu (falta de memoria, por exemplo) nao e escondido."""
    prep.comecar()
    chamadas = prep.pasta / "chamadas"

    def morrer() -> int:
        with chamadas.open("a") as f:
            f.write("x")
        signal.raise_signal(signal.SIGKILL)

    assert preparacao.com_vigia(morrer, prep.campanha, espera_s=0) == 1
    assert chamadas.read_text() == "x"


def test_req_p04_a_trava_continua_com_o_vigia_durante_a_queda(prep):
    prep.comecar()
    with travas.instancia_unica("preparar"):
        assert prep.rodar() == 0
        assert travas.rodando() == "preparar"


def test_req_p04_se_a_queda_nao_acontece_a_preparacao_nao_finge_que_houve(prep, monkeypatch):
    prep.comecar()
    monkeypatch.setattr(prep, "_executar_e_cair", lambda *_: None)
    assert prep.rodar_aqui() == 1
    assert "INCOMPLETA" in prep.relatorio and not prep.calibracao["completa"]


# --- comando ---

def test_spec_11_comandos_da_preparacao(monkeypatch):
    pedidos = []
    monkeypatch.setattr(cli.travas, "exigir_terminal", lambda _: None)
    monkeypatch.setattr(cli.preparacao, "comando", lambda do_zero: pedidos.append(do_zero) or 0)
    monkeypatch.setattr(cli.relatorio_preparacao, "comando", lambda: pedidos.append("relatorio") or 0)
    assert cli.main(["preparar"]) == cli.main(["preparar", "--do-zero"]) == cli.main(["relatorio", "preparacao"]) == 0
    assert pedidos == [False, True, "relatorio"]
    with pytest.raises(SystemExit):
        cli.main(["relatorio", "preparacao", "1"])


# --- REQ-X06 ---

def test_req_x06_o_painel_conta_os_25_testes_e_termina_sem_nenhum(sem_queda, monkeypatch):
    filas = []
    monkeypatch.setattr(Painel, "fila", lambda self, prontos, previstos: filas.append((prontos, previstos)))
    assert sem_queda.rodar_aqui(Painel()) == 0
    assert [(prontos, len(previstos)) for prontos, previstos in filas] == [(0, 25)] + [(i, 25 - i) for i in range(25)]
    assert 60 * 60 < sum(filas[0][1]) < 120 * 60, "a preparacao leva cerca de 1,5 h"


def test_req_x06_invalido_na_preparacao_e_contado_ate_a_ultima_tentativa(sem_queda, monkeypatch):
    prontos = []
    monkeypatch.setattr(Painel, "fila", lambda self, n, previstos: prontos.append((n, len(previstos))))
    sem_queda.invalido = lambda t: t.id == "gerador"
    sem_queda.rodar_aqui(Painel())
    assert prontos[:4] == [(0, 25), (0, 25), (0, 25), (1, 24)], "duas tentativas, e nao e obrigatorio"


def test_req_x06_quem_morre_com_um_sinal_deixa_o_cursor_a_mostra(prep, monkeypatch, capsys):
    monkeypatch.setattr(preparacao.sys.stdout, "isatty", lambda: True)
    prep.comecar()
    assert prep.rodar() == 0
    assert capsys.readouterr().out.count(preparacao.MOSTRA_O_CURSOR) == 1
