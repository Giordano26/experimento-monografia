"""Lista de chegadas e conversao da saida do k6 (SPEC 6). Nada aqui usa conteiner."""

import gzip
import hashlib
import json
import math
import random
import statistics

import pytest

from experimento import chegadas, configuracao

CONFIG = configuracao.carregar()
X = CONFIG["capacidade"]["x_nominal"]
MS = 1_000_000


def lista(cenario: str, n: str = "1") -> list[list[float]]:
    return chegadas.lista_do_teste(CONFIG, cenario, n, X)


def contar(chegadas_: list[list[float]], tipo: int, inicio_s: float, fim_s: float) -> int:
    return sum(t == tipo and inicio_s * 1000 <= ms < fim_s * 1000 for ms, t in chegadas_)


# --- sementes (REQ-G05) ---

def test_req_g05_semente_sao_os_primeiros_8_bytes_do_sha256():
    resumo = hashlib.sha256(b"20261228|pagamentos|2|SA1").digest()
    assert chegadas.semente(20261228, "pagamentos", "2", "SA1") == int.from_bytes(resumo[:8], "big")
    sem_cenario = hashlib.sha256(b"20261228|consultas|prep1|-").digest()
    assert chegadas.semente(20261228, "consultas", "prep1") == int.from_bytes(sem_cenario[:8], "big")


def test_req_g05_sinal_depende_de_quem_le_a_semente():
    python = [chegadas.semente(1, f, str(n)) for f in ("pagamentos", "consultas") for n in range(50)]
    java = [chegadas.semente(1, f, str(n)) for f in ("tempoC", "falhaC") for n in range(50)]
    assert all(0 <= s < 2**64 for s in python) and max(python) >= 2**63
    assert all(-(2**63) <= s < 2**63 for s in java) and min(java) < 0


def test_req_g05_fluxo_desconhecido_e_erro():
    with pytest.raises(ValueError, match="fluxo"):
        chegadas.semente(1, "pagamento", "1", "S0")


def test_req_g05_mesmas_chegadas_para_todas_as_combinacoes(tmp_path):
    """A combinacao nem entra na geracao. Dois testes de SA1 na rodada 2 gravam o mesmo arquivo."""
    for combinacao in ("base", "adm+blk"):
        chegadas.gravar_lista(lista("SA1", "2"), tmp_path / combinacao)
    assert (tmp_path / "base").read_bytes() == (tmp_path / "adm+blk").read_bytes()
    assert lista("SA1", "2") != lista("SA1", "3")
    assert lista("SA1", "2")[:100] != lista("S0", "2")[:100]


# --- lista (REQ-A01, REQ-A03) ---

def test_req_a01_trechos_sao_o_aquecimento_e_as_fases():
    assert chegadas.trechos_do_cenario(CONFIG, "SA2", 283) == [
        (-30, 0, pytest.approx(226.4)), (0, 30, 424.5), (30, 150, pytest.approx(226.4))]


def test_req_a01_segue_a_formula_com_uma_so_sequencia():
    """Refaz a conta da SPEC a mao, com dois trechos: a sequencia de U nao recomeca no segundo."""
    sorteio = random.Random(7)
    esperado = []
    for inicio, fim, taxa in ((-2.0, 0.0, 10.0), (0.0, 3.0, 20.0)):
        t = inicio
        while (t := t - math.log(1 - sorteio.random()) / taxa) < fim:
            esperado.append([round(t * 1000, 3), 0])
    gerada = chegadas.gerar_lista([(-2, 0, 10), (0, 3, 20)], consultas_por_s=5,
                                  semente_pagamentos=7, semente_consultas=8)
    assert [c for c in gerada if c[1] == 0] == esperado
    assert any(c[1] == 1 for c in gerada)


@pytest.mark.parametrize("cenario", CONFIG["cenarios"])
def test_req_a01_a_lista_e_ordenada_e_nenhuma_chegada_sai_da_carga(cenario):
    gerada = lista(cenario)
    fim_ms = CONFIG["cenarios"][cenario]["fases"][-1][1] * 1000
    assert gerada == sorted(gerada)
    assert -30_000 <= gerada[0][0] and gerada[-1][0] < fim_ms
    assert all(ms == round(ms, 3) for ms, _ in gerada)


@pytest.mark.parametrize("cenario", ["S0", "SA1", "SA2", "SC1", "L200"])
def test_req_a01_a03_contagem_por_trecho_a_3_desvios_de_poisson(cenario):
    gerada = lista(cenario)
    for inicio, fim, taxa in chegadas.trechos_do_cenario(CONFIG, cenario, X):
        for tipo, por_s in ((chegadas.PAGAMENTO, taxa), (chegadas.CONSULTA, CONFIG["gerador"]["consultas_por_s"])):
            esperado = por_s * (fim - inicio)
            assert abs(contar(gerada, tipo, inicio, fim) - esperado) <= 3 * math.sqrt(esperado)


def test_req_a01_contagens_de_muitas_sementes_tem_media_e_variancia_de_poisson():
    contagens = [len(chegadas.gerar_lista([(0, 10, 50)], 0, s, 0)) for s in range(1000)]
    assert statistics.mean(contagens) == pytest.approx(500, abs=3 * math.sqrt(500 / 1000))
    assert statistics.variance(contagens) == pytest.approx(500, rel=0.15)


def test_req_a01_intervalos_tem_media_e_variacao_de_exponencial():
    instantes = [ms for ms, tipo in lista("L200") if tipo == 0 and ms >= 0]
    intervalos = [b - a for a, b in zip(instantes, instantes[1:])]
    media = statistics.mean(intervalos)
    assert media == pytest.approx(1000 / (2 * X), rel=0.05)
    assert statistics.pstdev(intervalos) / media == pytest.approx(1, rel=0.05)


def test_req_a01_arquivo_tem_o_formato_que_o_k6_le(tmp_path):
    chegadas.gravar_lista([[-1.5, 0], [0.123, 1]], tmp_path / "chegadas.json")
    assert json.loads((tmp_path / "chegadas.json").read_text()) == [[-1.5, 0], [0.123, 1]]


def test_req_a02_usuarios_virtuais():
    """A conta da SPEC 3.2: 566 pagamentos/s mais 20 consultas/s pedem 3.623."""
    assert chegadas.usuarios_virtuais(CONFIG, chegadas.trechos_do_cenario(CONFIG, "L200", 283)) == 3623
    # Em L050 a maior taxa e a do aquecimento: 5,5 x (226,4 + 20) + 400 = 1755,2
    assert chegadas.usuarios_virtuais(CONFIG, chegadas.trechos_do_cenario(CONFIG, "L050", 283)) == 1756


# --- saida (REQ-A05, REQ-A06) ---

def test_req_a05_prefixo_do_id_de_pagamento():
    assert chegadas.prefixo("r1.adm_blk.SC1", 2) == "r1.adm_blk.SC1-t2"


@pytest.mark.parametrize("http, erro, espera_ms, esperado", [
    (200, 0, 100, "RESPOSTA"),
    (429, 1429, 5, "RESPOSTA"),
    (500, 1500, 5001, "RESPOSTA"),        # veio resposta: vale ela, mesmo tarde
    (0, 1050, 4999.9, "DESISTIU"),        # o k6 disse que o prazo acabou
    (0, 1000, 5000, "DESISTIU"),          # outro codigo, mas o prazo ja tinha passado
    (0, 1000, 4999.999, "ERRO_CONEXAO"),
    (0, 1212, 1, "ERRO_CONEXAO"),         # conexao recusada
])
def test_req_a06_cada_caso_de_resultado(http, erro, espera_ms, esperado):
    assert chegadas.resultado(http, erro, espera_ms, 5000) == esperado


def converter(linhas: list[str], lista_: list, trechos: list, deslocamento_ns: int):
    return chegadas.converter_saida(linhas, lista_, trechos, "e.base.S0-t1", 5000, deslocamento_ns)


def test_req_a06_conversao_para_as_colunas_da_spec():
    trechos = [(-1, 0, 1), (0, 1, 1), (1, 2, 1)]
    lista_ = [[-500.0, 0], [0.0, 1], [999.999, 0], [1000.0, 0]]
    # Instante 0 no relogio de parede: 1.800.000.000.000 ms. Deslocamento: 1.799.999.999.000 ms.
    # Logo, o instante 0 e 1.000 ms no monotonico. As linhas chegam fora de ordem, como no k6.
    linhas = ["3,0,1800000001000.000,1800000001000,1800000006000,0,1050,,",
              "0,0,1799999999500.000,1799999999501,1799999999610,200,0,,",
              "1,1,1800000000000.000,1800000000000,1800000000003,200,0,,",
              "2,0,1800000000999.999,1800000001000,1800000001002,429,1429,SOBRECARGA,false"]
    pagamentos, consultas = converter(linhas, lista_, trechos, 1_799_999_999_000 * MS)
    colunas = "id_pagamento,fase,planejado_ns,enviado_ns,recebido_ns,http,codigo,cobrado,resultado".split(",")
    assert [list(p) for p in pagamentos] == [colunas] * 3
    assert [tuple(p.values()) for p in pagamentos] == [
        ("e.base.S0-t1-000000", "aquecimento", 500 * MS, 501 * MS, 610 * MS, 200, "", "", "RESPOSTA"),
        ("e.base.S0-t1-000002", "fase1", 1_999_999_000, 2000 * MS, 2002 * MS, 429, "SOBRECARGA", "false", "RESPOSTA"),
        ("e.base.S0-t1-000003", "fase2", 2000 * MS, 2000 * MS, 7000 * MS, 0, "", "", "DESISTIU")]
    assert consultas == [{"seq": 1, "fase": "fase1", "planejado_ns": 1000 * MS, "enviado_ns": 1000 * MS,
                          "recebido_ns": 1003 * MS, "http": 200, "resultado": "RESPOSTA"}]


def test_req_a06_csv_gravado_tem_cabecalho_e_e_compactado(tmp_path):
    chegadas.gravar_csv(tmp_path / "a.csv.gz", ["x", "y"], [{"x": 1, "y": ""}])
    with gzip.open(tmp_path / "a.csv.gz", "rt", encoding="utf-8", newline="") as arquivo:
        assert arquivo.read() == "x,y\n1,\n"


# --- relogio (REQ-A08) ---

def test_req_a08_t0_do_k6_sai_do_deslocamento():
    assert chegadas.t0_ms(5_000_000_000, 1_800_000_000_000_123_456) == "1800000005000.123"


def test_req_a08_conversao_nao_perde_precisao():
    """Em ponto flutuante, 1,8e18 ns so tem passo de 256 ns."""
    linha = "0,0,1800000000000.123,1800000000001,1800000000002,200,0,,"
    pagamentos, _ = converter([linha], [[0.123, 0]], [(0, 1, 1)], 1_799_999_999_999_000_001)
    assert pagamentos[0]["planejado_ns"] == 1_122_999


def test_req_a08_correcao_lenta_do_relogio_nao_altera_a_conversao():
    """Slew: o deslocamento anda 0,1 ms em 100 s. O erro fica abaixo disso."""
    deslocamentos = [1_800_000_000_000 * MS + i * 1000 for i in range(100)]
    relogio = chegadas.resumir_relogio(deslocamentos)
    assert abs(relogio["deslocamentoNs"] - deslocamentos[0]) < 0.1 * MS
    assert relogio["amplitudeMs"] == pytest.approx(0.099)


def test_req_a08_salto_do_relogio_fica_a_vista():
    """Salto de 120 ms aos 70 s de 100: a mediana ignora o salto, e a amplitude o denuncia (VAL11, fase 7)."""
    antes = 1_800_000_000_000 * MS
    deslocamentos = [antes] * 70 + [antes + 120 * MS] * 30
    relogio = chegadas.resumir_relogio(deslocamentos)
    assert relogio == {"deslocamentoNs": antes, "amplitudeMs": 120}

    # O pagamento planejado para 10 s sai certo. O de 80 s foi lido no relogio ja adiantado: 120 ms a mais.
    linhas = [f"0,0,{1_800_000_010_000}.000,{1_800_000_010_000},{1_800_000_010_100},200,0,,",
              f"1,0,{1_800_000_080_000}.000,{1_800_000_080_120},{1_800_000_080_220},200,0,,"]
    pagamentos, _ = converter(linhas, [[10_000.0, 0], [80_000.0, 0]], [(0, 100, 1)], relogio["deslocamentoNs"])
    assert [p["enviado_ns"] for p in pagamentos] == [10_000 * MS, 80_120 * MS]


# --- desalinhamento entre A e B (REQ-A08, passo 4) ---

def test_req_a08_desalinhamento_usa_so_o_aquecimento_com_resposta():
    def a(n: int, enviado_ms: float, recebido_ms: float, fase: str = "aquecimento", http: int = 200) -> dict:
        return {"id_pagamento": f"p{n}", "fase": fase, "http": http,
                "enviado_ns": int(enviado_ms * MS), "recebido_ns": int(recebido_ms * MS)}

    def b(n: int, entrada_ms: float, saida_ms: float) -> dict:
        return {"id_pagamento": f"p{n}", "tipo": "PAGAMENTO",
                "entrada_thread_ns": str(int(entrada_ms * MS)), "saida_ns": str(int(saida_ms * MS))}

    # O relogio de A esta 10 ms atras do de B; ida e volta levam 1 ms cada.
    pagamentos = [a(1, 0, 102), a(2, 50, 160), a(3, 100, 100, fase="fase1"), a(4, 200, 200, http=0)]
    requisicoes = [b(1, 11, 111), b(2, 65, 165), b(3, 100, 100), b(4, 200, 200),
                   {"id_pagamento": "", "tipo": "CONSULTA", "entrada_thread_ns": "0", "saida_ns": "0"}]
    assert chegadas.desalinhamento_ms(pagamentos, requisicoes) == 10


def test_req_a08_desalinhamento_sem_resposta_no_aquecimento_e_vazio():
    assert chegadas.desalinhamento_ms([], []) is None
