"""./exp ensaio (SPEC 11) com executor simulado: nenhum conteiner sobe aqui."""

import copy

import pytest

import sintetico
from experimento import cli, configuracao, ensaio, execucao
from experimento.execucao import TesteInterrompido

CONFIG = configuracao.carregar()
VALIDO = {"valido": True, "criterios": {
    "VAL02": {"ok": True, "valor": {"p99Ms": 3.0, "maxMs": 9.0}}, "VAL10": {"ok": True, "valor": {"emCSemB": 0}}},
    "alertas": []}
INVALIDO = {"valido": False, "criterios": VALIDO["criterios"] | {"VAL03": {"ok": False, "valor": 0.5}}, "alertas": []}


class Executor:
    """Faz o papel de execucao.executar. `validades` e `invariantes`: o que dizer em cada teste, pelo id."""

    def __init__(self, validades: dict | None = None, invariantes: dict | None = None) -> None:
        self.testes: list[execucao.Teste] = []
        self.chamadas: list[dict] = []
        self._validades, self._invariantes = validades or {}, invariantes or {}
        self._dados, self._manifesto = sintetico.montar("S0")

    def __call__(self, teste, config, x, pasta, janela_val03_s, painel):
        self.testes.append(teste)
        self.chamadas.append({"config": config, "x": x, "pasta": pasta, "janela_val03_s": janela_val03_s})
        for nome, tabela in self._dados.items():
            tabela.head(2000).to_csv(pasta / f"{nome}.csv.gz", index=False)
        return copy.deepcopy(self._manifesto) | {
            "idTeste": teste.id, "combinacao": teste.combinacao, "cenario": teste.cenario,
            "validade": self._validades.get(teste.id, VALIDO),
            "invariantes": self._invariantes.get(teste.id, {"duplicidade": 0, "falsoNaoCobrado": 0})}


def test_spec_11_ensaio_base_e_conjunto_em_s0_sa1_e_sc1(tmp_path):
    executor = Executor()
    assert ensaio.rodar(CONFIG, tmp_path, executor)
    assert [t.id for t in executor.testes] == [
        "ensaio.base.S0", "ensaio.base.SA1", "ensaio.base.SC1",
        "ensaio.adm_blk_cb_rt.S0", "ensaio.adm_blk_cb_rt.SA1", "ensaio.adm_blk_cb_rt.SC1"]
    assert [t.reinicia for t in executor.testes] == [True, False, False] * 2
    assert {t.n for t in executor.testes} == {"ensaio"}  # as sementes da tabela de 8.4
    for t, c in zip(executor.testes, executor.chamadas):
        assert c["x"] == CONFIG["capacidade"]["x_nominal"]  # REQ-F02
        assert c["janela_val03_s"] == 5
        assert c["pasta"] == tmp_path / t.id


def test_spec_11_ensaio_so_encurta_os_tempos():
    curta = ensaio.encurtar(CONFIG)
    assert curta["tempos_s"] == CONFIG["tempos_s"] | {"aquecimento": 10, "preparo_partida": 15}
    c = curta["cenarios"]
    assert c["S0"] == {"fases": [[0, 10, 0.8]], "coorte": [0, 10]}
    assert c["SA1"] == {"fases": [[0, 10, 1.5]], "coorte": [0, 10]}
    assert c["SC1"] == {"fases": [[0, 20, 0.8]], "coorte": [0, 10], "recuperacao_de": 10,
                        "c": CONFIG["cenarios"]["SC1"]["c"] | {"ate": 10}}
    iguais = set(CONFIG) - {"tempos_s", "cenarios"}
    assert all(curta[chave] == CONFIG[chave] for chave in iguais)
    assert CONFIG == configuracao.carregar(), "o ensaio mudou o config de quem o chamou"


def test_teste_invalido_nao_para_o_ensaio_mas_ele_falha(tmp_path, capsys):
    executor = Executor(validades={"ensaio.base.S0": INVALIDO})
    assert not ensaio.rodar(CONFIG, tmp_path, executor)
    assert len(executor.testes) == 6
    saida = capsys.readouterr().out
    assert "INVALIDO" in saida and "VAL03" in saida


def test_req_m04_violacao_de_invariante_para_o_ensaio(tmp_path, capsys):
    executor = Executor(invariantes={"ensaio.base.SA1": {"duplicidade": 1, "falsoNaoCobrado": 0}})
    assert not ensaio.rodar(CONFIG, tmp_path, executor)
    assert [t.id for t in executor.testes] == ["ensaio.base.S0", "ensaio.base.SA1"]
    assert "DEFEITO DE CODIGO" in capsys.readouterr().out


def test_ensaio_mostra_categorias_atraso_e_desalinhamento(tmp_path, capsys):
    ensaio.rodar(CONFIG, tmp_path, Executor())
    saida = capsys.readouterr().out
    for texto in ("SUCESSO", "SEM_RESPOSTA", "p99", "Desalinhamento", "Reconciliacao"):
        assert texto in saida


@pytest.mark.parametrize("deu_certo, codigo", [(True, 0), (False, 1)])
def test_comando_ensaio_grava_fora_de_campanha_e_libera_as_portas(monkeypatch, tmp_path, capsys, deu_certo, codigo):
    pastas, derrubados = [], []
    monkeypatch.setattr(ensaio, "SAIDA", tmp_path / "saida" / "ensaio")
    monkeypatch.setattr(ensaio, "rodar", lambda config, pasta: pastas.append(pasta) or deu_certo)
    monkeypatch.setattr(execucao, "derrubar", lambda config: derrubados.append(1))
    assert cli.main(["ensaio"]) == codigo
    assert pastas[0].is_dir() and pastas[0].parent == tmp_path / "saida" / "ensaio"
    assert derrubados == [1]
    assert "Nao vale como dado" in capsys.readouterr().out


def test_ensaio_grava_em_saida_e_nao_em_campanha():
    assert ensaio.SAIDA == configuracao.RAIZ / "saida" / "ensaio"


def test_comando_interrompido_mostra_o_motivo_e_deixa_os_conteineres(monkeypatch, tmp_path, capsys):
    def interromper(config, pasta) -> None:
        raise TesteInterrompido("O k6 saiu com o codigo 137.")

    monkeypatch.setattr(ensaio, "SAIDA", tmp_path)
    monkeypatch.setattr(ensaio, "rodar", interromper)
    monkeypatch.setattr(execucao, "derrubar", lambda config: pytest.fail("os logs se perderiam"))
    assert cli.main(["ensaio"]) == 1
    assert "O k6 saiu com o codigo 137." in capsys.readouterr().err
