"""./exp analisar: figuras, tabelas e apendice, com a campanha sintetica (SPEC 9.9)."""

import hashlib
import json
import re
import shutil

import pandas as pd
import pytest

import campanha_sintetica
import sintetico
from analise import analisar, figuras
from bateria_simulada import SEM_VIOLACAO
from campanha_sintetica import CONFIG
from experimento import cli, configuracao
from experimento.campanha import Campanha
from experimento.travas import Recusa

SPEC = (configuracao.RAIZ / "SPEC.md").read_text(encoding="utf-8")
NOMES = [f"fig{i}" for i in range(7)] + [f"tab{i}" for i in range(1, 7)]
APENDICE = ["apendice_celulas", "apendice_invalidos", "apendice_noite", "apendice_ordem"]


def rodar(campanha: Campanha, saida, parcial: bool = False):
    return analisar.rodar(campanha, CONFIG, saida, parcial, campanha_sintetica.medir,
                          campanha_sintetica.no_tempo_previsto)


@pytest.fixture(scope="module")
def campanha(tmp_path_factory) -> Campanha:
    return campanha_sintetica.gravar(tmp_path_factory.mktemp("completa"), falhou=lambda t: t.id == "r2.blk.SA1")


@pytest.fixture(scope="module")
def saida(campanha, tmp_path_factory):
    return rodar(campanha, tmp_path_factory.mktemp("saida"))


@pytest.fixture(scope="module")
def tres_baterias(tmp_path_factory) -> Campanha:
    return campanha_sintetica.gravar(tmp_path_factory.mktemp("tres"), baterias=(1, 2, 3))


def texto(pasta, nome: str) -> str:
    return (pasta / nome).read_text(encoding="utf-8")


def linha(documento: str, comeco: str) -> str:
    achadas = [li for li in documento.splitlines() if li.startswith(comeco)]
    assert len(achadas) == 1, (comeco, achadas)
    return achadas[0]


# --- REQ-Q01: rastreabilidade ---

def _linhas_da_spec(padrao: str) -> dict[str, list[str]]:
    return {m[1]: re.findall(r"AF\d+", m[2]) for m in re.finditer(padrao, SPEC, re.M)}


def test_req_q01_as_saidas_citam_as_afirmacoes_da_spec_9_9():
    da_spec = _linhas_da_spec(r"^\| ((?:Fig|Tab)\. \d) \|.*\| ([^|]*) \|$")
    assert len(da_spec) == 13
    assert {s.titulo.partition(":")[0]: list(s.afirmacoes) for s in analisar.SAIDAS} == da_spec


def test_req_q01_as_afirmacoes_sao_as_da_spec_2_1():
    assert list(analisar.AFIRMACOES) == list(_linhas_da_spec(r"^\| (AF\d+) (\|).*$"))


def test_req_q01_afirmacao_sem_saida_ou_saida_sem_afirmacao_e_erro():
    analisar.conferir_afirmacoes(analisar.SAIDAS)
    sem_fig6 = [s for s in analisar.SAIDAS if s.nome != "fig6"]
    with pytest.raises(analisar.SemRastro, match="AF5"):
        analisar.conferir_afirmacoes(sem_fig6)
    muda = analisar.Saida("fig9", "Fig. 9: nada", (), figuras.fig6)
    with pytest.raises(analisar.SemRastro, match="Fig. 9"):
        analisar.conferir_afirmacoes([*analisar.SAIDAS, muda])


# --- REQ-N10 e REQ-N11: o que sai ---

def test_req_n10_saem_as_figuras_em_pdf_e_png_com_csv_as_tabelas_e_o_apendice(saida):
    assert {p.name for p in saida.iterdir()} == {
        *(f"{n}.csv" for n in NOMES + APENDICE), *(f"fig{i}.{tipo}" for i in range(7) for tipo in ("pdf", "png")),
        "figuras.md", "tabelas.md", "apendice.md",
        *(f"{n}.csv" for n in ("medidas", "efeitos", "pares", "contribuicoes", "hipoteses", "combinacoes",
                               "recomendacoes"))}
    for nome in NOMES:
        assert len(pd.read_csv(saida / f"{nome}.csv")) > 0, nome
    assert not any("PARCIAL" in texto(saida, p.name) for p in saida.glob("*.md"))


def test_req_n10_o_png_tem_300_dpi(saida):
    from PIL import Image
    assert round(Image.open(saida / "fig0.png").info["dpi"][0]) == 300


def test_req_q01_cada_figura_e_tabela_traz_as_afirmacoes_no_texto(saida):
    documentos = texto(saida, "figuras.md") + texto(saida, "tabelas.md")
    for s in analisar.SAIDAS:
        bloco = documentos.split(f"## {s.titulo}")[1].split("\n## ")[0]
        assert all(af in bloco for af in s.afirmacoes)


def test_req_n11_duas_execucoes_dao_csvs_identicos(campanha, saida, tmp_path):
    outra = rodar(campanha, tmp_path)
    csvs = sorted(p.name for p in saida.glob("*.csv"))
    assert len(csvs) == 24
    assert [n for n in csvs if (saida / n).read_bytes() != (outra / n).read_bytes()] == []


def test_req_n10_legivel_sem_cor_cada_categoria_tem_a_sua_hachura():
    estilos = [hachura for _, hachura in figuras.CATEGORIAS.values()]
    assert len(estilos) == len(set(estilos)) == 8


# --- o conteudo ---

def test_af16_o_mapa_dos_pares_tem_sc4_com_30_e_com_50(saida):
    mapa = pd.read_csv(saida / "fig3.csv")
    assert len(mapa) == 48
    sc4 = mapa[mapa["cenario"] == "SC4"]
    assert sc4.groupby("limiar_cb_pct").size().to_dict() == {30: 6, 50: 6}
    assert set(sc4["limiar_e_erro"]) == {"com limiar abaixo da taxa de erro", "com limiar acima da taxa de erro"}


def test_req_n13_a_excecao_vai_na_mesma_linha_da_recomendacao(saida):
    tab5 = pd.read_csv(saida / "tab5.csv")
    assert list(tab5["Situação"]) == ["SA1", "SA2", "SC1", "SC2", "SC3", "SC4", "entrada", "saída", "desconhecida"]
    da_saida = linha(texto(saida, "tabelas.md"), "| saída | saída")
    assert "blk+rt" in da_saida and "3 de 4" in da_saida and "SC2: perde 0,75" in da_saida


def test_spec_9_8_a_linha_de_sc1_mostra_tambem_o_circuit_breaker(saida):
    sc1 = linha(texto(saida, "tabelas.md"), "| saída | SC1")
    assert "cb sozinho: y 0,04; r 0,15 (base 1,00); consultas 1,00; volta em 5 s" in sc1


def test_spec_9_8_por_que_e_condicao_de_calibracao(saida):
    sc4 = linha(texto(saida, "tabelas.md"), "| saída | SC4")
    assert "blk+rt: complementares" in sc4
    assert "blk: limite 40" in sc4 and "rt: 3 tentativas" in sc4


def test_af16_sensibilidade_compara_as_mesmas_rodadas(saida):
    tab3 = pd.read_csv(saida / "tab3.csv").set_index(["cenario", "combinacao"])
    assert set(tab3["n"]) == {4}
    assert len(tab3) == 16
    assert tab3.loc[("SC1", "adm@60+blk"), "classe_do_par"] == "dominância"


def test_af2_a_tab1_mostra_a_vazao_de_c_em_s0_e_sc1(saida):
    tab1 = pd.read_csv(saida / "tab1.csv")
    vazao = tab1[tab1["medida"] == "vazao_de_c"]
    assert vazao.groupby("cenario")["media"].agg(["size", "min", "max"]).to_dict("index") == {
        "S0": {"size": 16, "min": 226, "max": 226}, "SC1": {"size": 16, "min": 60, "max": 60}}
    assert set(tab1["medida"]) == {"y", "vazao_de_c"} and (tab1["medida"] == "y").sum() == 16 * 7
    bloco = texto(saida, "tabelas.md").split("## Tab. 1")[1].split("\n## ")[0]
    assert "| base | 226 (226–226) | 60 (60–60) |" in bloco


def test_af10_pressao_com_30_e_50_nas_mesmas_rodadas(saida):
    tab2 = pd.read_csv(saida / "tab2.csv")
    assert tab2.groupby(["cenario", "rodadas"]).size().to_dict() == {
        ("SC3", "1 2 3 4 5"): 16, ("SC4", "1 2 3 4 5"): 16, ("SC4", "1 2 3 4"): 10}


def test_af1_a_curva_vai_de_050_a_200_com_o_ideal(saida):
    curva = pd.read_csv(saida / "fig1.csv")
    assert sorted(set(curva["carga"])) == [0.5, 0.8, 0.9, 1.1, 1.25, 1.5, 2.0]
    assert set(curva["n"]) == {4}
    assert curva.set_index("carga").loc[2.0, "ideal"].tolist() == [0.5, 0.5]


def test_tab6_o_modulo_nao_quebra_a_tabela(saida):
    h5 = linha(texto(saida, "tabelas.md"), "| H5 ")
    assert len(re.findall(r"(?<!\\)\|", h5)) == 8


def test_req_n10_numeros_das_figuras_com_virgula():
    _, eixos = figuras.nova(1, 1, (3, 2))
    assert eixos[0, 0].yaxis.get_major_formatter()(0.25, 0) == "0,25"


# --- REQ-F03: a analise com a configuracao da campanha ---

def test_req_f03_o_apendice_diz_com_que_configuracao_a_campanha_rodou(saida):
    apendice = texto(saida, "apendice.md")
    assert "x = 283" in apendice and "δ = 0,05" in apendice and "c" * 40 in apendice and "h" * 64 in apendice
    assert not any("ATENÇÃO" in texto(saida, f"{nome}.md") for nome in ("figuras", "tabelas", "apendice"))


@pytest.mark.parametrize("arquivo", ["config.yml", "experimento/criterios.py", "calibracao.json"])
def test_req_f03_configuracao_mudada_depois_da_campanha_sai_em_destaque(campanha, tmp_path, capsys, arquivo):
    mudada = Campanha(tmp_path / "c", 2)
    shutil.copytree(campanha.pasta, mudada.pasta)
    calibracao = json.loads((mudada.pasta / "calibracao.json").read_text())
    if arquivo == "calibracao.json":
        calibracao["delta"] = 0.06
    else:
        calibracao["sha256"][arquivo] = "0" * 64
        liberacao = json.loads((mudada.pasta / "liberacao.json").read_text())
        nova = json.dumps(calibracao)
        liberacao["sha256Calibracao"] = hashlib.sha256(nova.encode()).hexdigest()
        (mudada.pasta / "liberacao.json").write_text(json.dumps(liberacao))
    (mudada.pasta / "calibracao.json").write_text(json.dumps(calibracao))
    pasta = rodar(mudada, tmp_path / "s")
    assert "ATENCAO" in (tela := capsys.readouterr().out) and arquivo in tela
    for nome in ("figuras", "tabelas", "apendice"):
        assert "ATENÇÃO" in texto(pasta, f"{nome}.md") and arquivo in texto(pasta, f"{nome}.md")


# --- REQ-N14 ---

RUIM = re.compile(r"prejudica|atrapalha|retira|preju[ií]zo|conflito|abaixo da base|evitar", re.I)
TEM_CB = re.compile(r"\bcb\b|circuit breaker", re.I)
RESSALVA = re.compile(r"(abaixo|acima) da taxa de erro|sem erro injetado", re.I)


def test_req_n14_o_circuit_breaker_nunca_atrapalha_sem_dizer_o_limiar(saida):
    conferidas = 0
    for arquivo in [*saida.glob("*.md"), *saida.glob("*.csv")]:
        for li in arquivo.read_text(encoding="utf-8").splitlines():
            if TEM_CB.search(li) and RUIM.search(li):
                conferidas += 1
                assert RESSALVA.search(li), f"{arquivo.name}: {li}"
    assert conferidas > 10


# --- apendice: validade, REQ-N07 e REQ-N09 ---

def test_req_e14_o_apendice_lista_falhou_e_refacoes(saida):
    celulas = pd.read_csv(saida / "apendice_celulas.csv").set_index(["combinacao", "cenario"])
    assert celulas.loc[("blk", "SA1")].to_dict() == {"validos": 4, "refeitos": 1, "falhou": 1, "invalidos": 3}
    assert celulas["falhou"].sum() == 1
    assert "r2.blk.SA1" in texto(saida, "apendice.md")
    assert set(pd.read_csv(saida / "apendice_invalidos.csv")["criterios"]) == {"VAL03"}


def test_req_n07_referencia_que_muda_de_noite_e_ameaca(campanha, saida, tmp_path):
    assert "ameaça" not in texto(saida, "apendice.md")
    mudada = Campanha(tmp_path / "c", 2)
    shutil.copytree(campanha.pasta, mudada.pasta)
    campanha_sintetica.gravar_referencia(mudada, 4, "ini", "blk", "SA1", y=0.40)
    pasta = rodar(mudada, tmp_path / "s")
    assert "ameaça à validade" in texto(pasta, "apendice.md")
    noite = pd.read_csv(pasta / "apendice_noite.csv").set_index(["combinacao", "momento"])
    assert noite.loc[("blk", "ini"), "diferenca"] == pytest.approx(0.135)  # a noite 4 vale a media de 0,67 e 0,40
    assert noite.loc[("blk", "ini"), "acima_de_delta"] == "sim"


def test_req_n09_residuos_por_quarto_posicao_e_cenario_anterior(saida):
    ordem = pd.read_csv(saida / "apendice_ordem.csv")
    contagem = ordem.groupby("fator")["n"].sum().to_dict()
    assert set(contagem.values()) == {559}  # os 560 da matriz, menos o que falhou
    assert list(ordem.loc[ordem["fator"] == "quarto da noite", "nivel"]) == [
        "1", "2", "3", "4", "rodada 5 (depois dos quartos)"]
    assert ordem["residuo_medio"].abs().max() < 1e-6


# --- REQ-N12 ---

def test_req_n12_recusa_antes_do_fim_sem_parcial(tres_baterias, tmp_path):
    with pytest.raises(Recusa, match="--parcial"):
        rodar(tres_baterias, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_req_n12_parcial_marca_toda_saida_e_registra_no_diario(tres_baterias, tmp_path):
    pasta = rodar(tres_baterias, tmp_path, parcial=True)
    arquivos = list(pasta.iterdir())
    assert len(arquivos) == 24 + 14 + 3
    assert all(p.name.startswith("PARCIAL_") for p in arquivos)
    for p in pasta.glob("*.csv"):
        assert set(pd.read_csv(p)["marca"]) <= {"PARCIAL"}
    assert all("PARCIAL" in p.read_text(encoding="utf-8").splitlines()[0] for p in pasta.glob("*.md"))
    evento = tres_baterias.diario()[-1]
    assert (evento["evento"], evento["faltam"]) == ("analise_parcial", 159)


def test_req_n12_parcial_marca_a_propria_figura():
    figura, _ = figuras.nova(1, 1, (3, 2))
    figuras.marcar(figura, "PARCIAL")
    assert "PARCIAL" in [t.get_text() for t in figura.texts]


def test_req_n12_parcial_com_uma_so_bateria_nao_classifica_nada(tmp_path):
    uma = campanha_sintetica.gravar(tmp_path / "c", baterias=(1,))
    pasta = rodar(uma, tmp_path / "s", parcial=True)
    assert "não classificada" in texto(pasta, "PARCIAL_tabelas.md")


def test_req_n12_terminada_ignora_o_parcial(campanha, tmp_path):
    antes = campanha.diario()
    assert (rodar(campanha, tmp_path, parcial=True) / "tab1.csv").exists()  # ha um FALHOU, que nao impede
    assert campanha.diario() == antes


def test_req_n12_sem_preparacao_ou_sem_teste_valido_explica(tmp_path):
    with pytest.raises(Recusa, match="status"):
        rodar(Campanha(tmp_path / "nada", 2), tmp_path, parcial=True)
    vazia = campanha_sintetica.gravar(tmp_path / "vazia", baterias=())
    with pytest.raises(Recusa, match="status"):
        rodar(vazia, tmp_path, parcial=True)


def test_req_n12_o_comando_recusa_e_diz_o_proximo_passo(capsys):
    assert cli.main(["analisar"]) == 1
    assert "Proximo passo" in capsys.readouterr().err


def test_req_n11_le_os_arquivos_de_verdade_dos_testes(tmp_path):
    """Sem os leitores de mentira: os 8 arquivos da SPEC 7.4, como o experimento os grava."""
    campanha = campanha_sintetica.gravar(tmp_path / "c", baterias=())
    for rodada in (1, 2, 3):
        dados, manifesto = sintetico.montar("SC1", "base")
        id_teste = f"r{rodada}.base.SC1"
        numero, pasta = campanha.abrir(id_teste)
        for nome, tabela in dados.items():
            tabela.to_csv(pasta / f"{nome}.csv.gz", index=False)
        (pasta / "manifesto.json").write_text(json.dumps(manifesto | {
            "idTeste": id_teste, "posicaoNaCombinacao": 1, "reiniciouB": True, "testeAnterior": None,
            "validade": {"valido": True, "criterios": {}}, "invariantes": SEM_VIOLACAO}))
        campanha.concluir(id_teste, numero)
    saida = analisar.rodar(campanha, CONFIG, tmp_path / "s", parcial=True)
    fig0 = pd.read_csv(saida / "PARCIAL_fig0.csv")
    assert fig0.groupby("medida")["n"].agg(["size", "max"]).to_dict("index") == {
        "threads": {"size": 48, "max": 3}, "fila": {"size": 48, "max": 3}, "w_c_ms": {"size": 1, "max": 3}}
