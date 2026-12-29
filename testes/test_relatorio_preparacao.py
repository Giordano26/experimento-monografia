"""O relatorio da preparacao, com dados sinteticos, contra o molde da SPEC 11.2 (REQ-X02, P03, P05)."""

import re
from pathlib import Path

import pytest

import preparacao_simulada
from bateria_simulada import CONFIG
from experimento import calibracao, configuracao, criterios, relatorio_preparacao
from experimento.maquina import Item
from experimento.travas import Recusa
from preparacao_simulada import Simulada, Y

SPEC = (configuracao.RAIZ / "SPEC.md").read_text(encoding="utf-8")
MOLDE = SPEC[SPEC.index("### 11.2"):].split("```markdown\n")[1].split("```")[0]


@pytest.fixture
def prep(tmp_path: Path) -> Simulada:
    prep = Simulada(tmp_path / "final")
    prep.comecar()
    prep.ja_caiu()
    return prep


def feito(prep: Simulada) -> str:
    prep.rodar_aqui()
    return prep.relatorio


def secao(texto: str, numero: int) -> str:
    return re.split(rf"^## {numero}\. .*\n", texto, flags=re.M)[1].split("\n## ")[0]


def titulos(texto: str) -> list[str]:
    """Os titulos de coluna, na ordem, sem as linhas de dados."""
    linhas = texto.splitlines()
    return [c.strip() for i, linha in enumerate(linhas) if linha.startswith("|")
            and (i + 1 < len(linhas) and linhas[i + 1].startswith("| ---")) for c in linha.strip("|").split("|")]


def do_molde(texto: str) -> list[str]:
    return [c.strip() for linha in texto.splitlines() if linha.startswith("|") for c in linha.strip("|").split("|")]


def test_spec_11_2_segue_o_molde(prep):
    texto = feito(prep)
    assert re.findall(r"^#+ .*$", texto, re.M) == re.findall(r"^#+ .*$", MOLDE, re.M)
    for n in range(1, 9):
        assert titulos(secao(texto, n)) == do_molde(secao(MOLDE, n)), f"secao {n}"
    como_ler = MOLDE.split("## Como ler\n")[1].split("\n\n")[0]
    assert como_ler in texto and "Este relatório NÃO aprova nada. Mande-o para revisão antes de liberar." in texto
    assert len(texto.splitlines()) <= 150


def test_spec_11_2_tudo_na_faixa(prep):
    texto = feito(prep)
    assert secao(texto, 0).startswith("Fora da faixa: nenhum.") and "Diferentes do previsto: nenhum." in secao(texto, 0)
    assert "283,8; 283,2; 284,1 | 283 " in secao(texto, 3) and "1,13" in secao(texto, 3)
    assert secao(texto, 4).count("\n| `") == 14
    for valor in ("0,401", "105,4"):
        assert valor in secao(texto, 7)


def test_req_x02_nao_da_veredito(prep):
    texto = feito(prep).lower()
    for proibido in ("aprovad", "ok para rodar", "pode rodar", "pode liberar", "pronto para"):
        assert proibido not in texto


def test_spec_11_2_sem_dado_pessoal(prep):
    prep.maquina = [Item("Disco", f"nao consegui ler {Path.home()}/x", "20 GB", False, "")]
    texto = feito(prep)
    assert str(Path.home()) not in texto and Path.home().name not in texto


def test_spec_11_2_previstos_sao_os_da_spec():
    for combinacao in calibracao.COMBINACOES:
        for cenario in configuracao.CENARIOS_DA_MATRIZ:
            assert criterios.Y_PREVISTO[combinacao][cenario] == Y[combinacao, cenario]
    linhas = dict(re.findall(r"^\| (`base`|`adm\+cb\+rt`; `blk\+cb\+rt`; conjunto) \| (1,00.*) \|$", SPEC, re.M))
    for nome, combinacao in (("`base`", "base"), ("`adm+cb+rt`; `blk+cb+rt`; conjunto", "adm+blk+cb+rt")):
        da_spec = [float(v.replace(",", ".")) for v in linhas[nome].split("|")]
        assert da_spec == list(criterios.Y_PREVISTO[combinacao].values())


def test_spec_11_2_diferente_do_previsto_fica_em_lista_separada(prep):
    prep.y = {"prep.base.SA1": 0.40, "prep.base.SA2": 0.42}  # previstos 0,02 e 0,33
    zero = secao(feito(prep), 0)
    fora, diferentes = zero.split("Diferentes do previsto")
    assert "nenhum" in fora and "SA1" in diferentes and "SA2" not in diferentes


def _gerador(campo, valor):
    return lambda p: p.gerador.update({campo: valor})


def _amplitude(p):
    p.y = {"prep-v1.blk.SA1": 0.60, "prep-v2.blk.SA1": 0.70}


@pytest.mark.parametrize("estragar, esperado", [
    (_gerador("p99", 51.0), "p99"), (_gerador("cpu", 85.0), "CPU"), (_gerador("memoria", 1800.0), "memória"),
    (_amplitude, "δ"),
    (lambda p: setattr(p, "x", [255.0, 255.0, 255.0]), "x = 255"),
    (lambda p: setattr(p, "invalido", lambda t: t.id == "prep.base.SC2" and t.tentativa == 1), "prep.base.SC2")])
def test_spec_11_2_fora_da_faixa_aparece_no_topo(prep, estragar, esperado):
    estragar(prep)
    assert esperado in secao(feito(prep), 0).split("Diferentes do previsto")[0]


@pytest.mark.parametrize("nome, valor, esperado", [
    ("VAL14", {"amostrado": 30.0, "dosRegistros": 40.0}, "Little"),
    ("VAL11", {"amplitudeMs": 0.4, "desalinhamentoMs": 61.0, "maiorLacunaS": 1.0}, "elógio"),
    ("VAL09", 0.002, "C_INACESSIVEL")])
def test_spec_11_2_conferencias_internas_fora_da_faixa(prep, monkeypatch, nome, valor, esperado):
    monkeypatch.setitem(preparacao_simulada.CRITERIOS, nome, {"ok": False, "valor": valor})
    assert esperado in secao(feito(prep), 0)


def test_spec_11_2_cpu_de_b_em_sa1_e_projecao(prep, monkeypatch):
    monkeypatch.setattr(relatorio_preparacao, "recursos", lambda *_: ({"gateway": 71.0}, {"adquirente": 2700.0}))
    monkeypatch.setattr(relatorio_preparacao, "horas_previstas", lambda *_: 12.4)
    zero = secao(feito(prep), 0)
    assert "CPU de B" in zero and "SA1" in zero and "memória de C" in zero and "projeção" in zero


def test_spec_11_2_perdido_e_duplicado(prep):
    prep.rodar_aqui()
    c = prep.campanha
    assert "| 0 | 0 |" in secao(prep.relatorio, 6)
    c.registrar("queda_provocada", teste=calibracao.TESTE_DA_QUEDA.id, gravadas=["prep-sumiu/tentativa-1"])
    _, pasta = c.abrir("prep.base.S0")
    antiga = c.tentativas("prep.base.S0")[0].pasta
    for arquivo in antiga.iterdir():
        if arquivo.name != "CONCLUIDO.json":
            (pasta / arquivo.name).write_bytes(arquivo.read_bytes())
    c.concluir("prep.base.S0", 2)
    texto = relatorio_preparacao.gerar(prep.pasta, CONFIG, prep.projeto, prep.medir)
    assert "| 1 | 1 |" in secao(texto, 6)
    assert "perdido" in secao(texto, 0) and "duplicado" in secao(texto, 0)


def test_req_p01_relatorio_gerado_de_novo_mostra_o_hash_atual(prep):
    antigo = feito(prep)
    prep.mudar_projeto(commit="b" * 40)
    novo = relatorio_preparacao.gerar(prep.pasta, CONFIG, prep.projeto, prep.medir)
    assert "bbbbbbbbbbbb" in novo and "--motivo" in secao(novo, 9) and "--motivo" not in secao(antigo, 9)


def test_spec_11_relatorio_antes_da_preparacao_e_recusado(tmp_path):
    vazia = Simulada(tmp_path / "vazia")
    with pytest.raises(Recusa, match="preparar"):
        relatorio_preparacao.gerar(vazia.pasta, CONFIG, vazia.projeto, vazia.medir)
