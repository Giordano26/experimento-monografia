"""Metricas da SPEC 9.1 e 9.2, com linhas escritas a mao."""

import pandas as pd
import pytest

import sintetico
from analise import metricas
from campanha_sintetica import CONFIG
from experimento import chegadas

MS = 1_000_000
T0 = 5_000_000_000_000


def consulta(planejado_ms: float, espera_ms: float, http: int = 200, atraso_ms: float = 0) -> dict:
    planejado = T0 + int(planejado_ms * MS)
    return {"seq": 0, "fase": "fase1", "planejado_ns": planejado, "enviado_ns": planejado + int(atraso_ms * MS),
            "recebido_ns": planejado + int(espera_ms * MS), "http": http, "resultado": "RESPOSTA"}


def no_prazo(*linhas: dict) -> float:
    return metricas.consultas_no_prazo(pd.DataFrame(linhas), (T0, T0 + 10_000 * MS), slo_ms=1000)


def test_req_m02_so_conta_200_em_ate_1_s():
    assert no_prazo(consulta(0, 3), consulta(1, 1000), consulta(2, 1000.001), consulta(3, 3, http=429),
                    consulta(4, 5000, http=0)) == pytest.approx(2 / 5)


def test_req_m02_o_prazo_conta_do_planejado_e_nao_do_envio():
    assert no_prazo(consulta(0, 1100, atraso_ms=200)) == 0


def test_req_m01_req_m02_a_janela_e_pelo_instante_planejado():
    # Fora: uma do aquecimento e uma no instante final. Dentro: a que termina depois da janela.
    assert no_prazo(consulta(-1, 3, http=429), consulta(10_000, 3, http=429), consulta(9_999, 500)) == 1


def test_req_m02_le_o_arquivo_a_consultas(tmp_path):
    arquivo = tmp_path / "a_consultas.csv.gz"
    chegadas.gravar_csv(arquivo, chegadas.COLUNAS_CONSULTAS, [consulta(0, 3), consulta(1, 3, http=503)])
    assert metricas.consultas_no_prazo(pd.read_csv(arquivo), (T0, T0 + MS * 10), slo_ms=1000) == 0.5


# --- categorias (SPEC 9.1) ---

def pagamento(planejado_ms: float = 0, espera_ms: float = 100, http: int = 200, codigo: str = "") -> dict:
    planejado = T0 + int(planejado_ms * MS)
    return {"planejado_ns": planejado, "enviado_ns": planejado, "recebido_ns": planejado + int(espera_ms * MS),
            "http": http, "codigo": codigo}


@pytest.mark.parametrize("linha, categoria", [
    (pagamento(espera_ms=1000), "SUCESSO"),
    (pagamento(espera_ms=1000.001), "SUCESSO_TARDIO"),
    (pagamento(http=429, codigo="SOBRECARGA"), "RECUSA_ADMISSAO"),
    (pagamento(http=503, codigo="BULKHEAD_CHEIO"), "RECUSA_BULKHEAD"),
    (pagamento(http=503, codigo="CIRCUITO_ABERTO"), "RECUSA_CIRCUITO"),
    (pagamento(http=502, codigo="FALHA_EXTERNA"), "FALHA_INFORMADA"),
    (pagamento(http=502, codigo="C_INACESSIVEL"), "FALHA_INFORMADA"),
    (pagamento(http=202), "DESCONHECIDO"),
    (pagamento(http=0, espera_ms=5000), "SEM_RESPOSTA"),
    (pagamento(http=0, espera_ms=3), "SEM_RESPOSTA"),
    (pagamento(http=500), "SEM_RESPOSTA"),
    (pagamento(http=503, codigo="ILEGIVEL"), "SEM_RESPOSTA"),
])
def test_spec_9_1_cada_categoria(linha, categoria):
    assert list(metricas.categorias(pd.DataFrame([linha]), slo_ms=1000)) == [categoria]


def test_spec_9_1_a_latencia_conta_do_planejado():
    linha = pagamento(espera_ms=1100) | {"enviado_ns": T0 + 200 * MS}
    assert list(metricas.categorias(pd.DataFrame([linha]), slo_ms=1000)) == ["SUCESSO_TARDIO"]


# --- tempo de recuperacao ---

def recuperacao(sucesso_por_grupo: list[float]) -> float | None:
    """20 pagamentos em cada grupo de 5 s; a fracao dada tem sucesso no prazo."""
    linhas = [pagamento(g * 5000 + i * 250, http=200 if i < round(fracao * 20) else 202)
              for g, fracao in enumerate(sucesso_por_grupo) for i in range(20)]
    # Antes do fim da falha tudo ia bem: nao pode contar.
    linhas += [pagamento(-250 * i) for i in range(1, 60)]
    fim = T0 + len(sucesso_por_grupo) * 5000 * MS
    return metricas.tempo_de_recuperacao_s(pd.DataFrame(linhas), (T0, fim), slo_ms=1000)


def test_spec_9_2_recuperacao_imediata():
    assert recuperacao([1, 1, 1, 0, 0]) == 0
    assert recuperacao([0.95, 0.95, 0.95]) == 0


def test_spec_9_2_recuperacao_tardia():
    assert recuperacao([0, 0.5, 1, 1, 1]) == 10
    assert recuperacao([1, 1, 0.9, 1, 1, 1]) == 15  # dois bons, um ruim: ainda nao tinha voltado


def test_spec_9_2_sem_volta_e_censurado_e_nunca_numero():
    assert recuperacao([0, 0, 0, 0]) is None
    assert recuperacao([0, 0, 1, 1]) is None  # faltou o terceiro grupo


# --- todas juntas ---

def test_req_m01_metricas_de_um_teste_sem_falha():
    dados, manifesto = sintetico.montar("S0")
    m = metricas.calcular(dados, manifesto, sintetico.CONFIG)
    ofertadas = metricas.na_janela(dados["a_pagamentos"], (sintetico.T0, sintetico.T0 + 120 * sintetico.S))
    assert m["ofertadas"] == len(ofertadas) and m["categorias"] == {"SUCESSO": 1.0}
    assert (m["y"], m["r"], m["consultas_no_prazo"], m["pool_cheio"], m["amplificacao"]) == (1, 0, 1, 0, 1)
    assert m["vazao_util"] == pytest.approx(len(ofertadas) / 120)
    assert m["pressao"] == pytest.approx(0.8, rel=0.02)
    assert m["latencia_p50_ms"] == m["latencia_p99_ms"] == 109
    assert m["w_c_ms"] == 106
    assert "tempo_de_recuperacao_s" not in m  # S0 nao tem fim de falha


def test_req_m01_so_a_coorte_conta():
    dados, manifesto = sintetico.montar("SC1")
    a = dados["a_pagamentos"]
    volta = a["planejado_ns"] >= sintetico.T0 + 120 * sintetico.S
    a.loc[volta | (a["planejado_ns"] < sintetico.T0), ["http", "codigo"]] = [202, ""]
    m = metricas.calcular(dados, manifesto, sintetico.CONFIG)
    assert (m["y"], m["r"]) == (1, 0)
    assert m["tempo_de_recuperacao_s"] is None  # a volta, sim, olha para depois da coorte


def test_spec_9_2_pressao_e_amplificacao_contam_as_repeticoes_e_nao_a_drenagem():
    dados, manifesto = sintetico.montar("SC4")
    c = dados["c_chamadas"]
    antes = metricas.calcular(dados, manifesto, sintetico.CONFIG)
    repetidas = c[(c["falhou"] == 1)]
    dados["c_chamadas"] = pd.concat([c, repetidas, repetidas.assign(drenagem=1)])
    depois = metricas.calcular(dados, manifesto, sintetico.CONFIG)
    assert antes["amplificacao"] == 1 and depois["amplificacao"] == pytest.approx(1.4, abs=0.001)
    assert depois["pressao"] == pytest.approx(1.4 * antes["pressao"], rel=0.001)


def test_af2_vazao_de_c_conta_o_que_terminou_na_janela_e_nao_a_drenagem():
    dados, manifesto = sintetico.montar("S0")
    c = dados["c_chamadas"]
    fim = sintetico.T0 + 120 * sintetico.S
    na_janela = int(((c["fim_ns"] >= sintetico.T0) & (c["fim_ns"] < fim)).sum())
    antes = metricas.calcular(dados, manifesto, sintetico.CONFIG)["vazao_de_c"]
    assert antes == pytest.approx(na_janela / 120) == pytest.approx(0.8 * 283, rel=0.02)

    uma = c[(c["chegada_ns"] >= sintetico.T0) & (c["fim_ns"] < fim)].head(1)
    dados["c_chamadas"] = pd.concat([c, uma.assign(drenagem=1), uma.assign(fim_ns=fim)])
    assert metricas.calcular(dados, manifesto, sintetico.CONFIG)["vazao_de_c"] == antes


def test_spec_8_2_cobranca_na_drenagem_entra_em_r():
    dados, manifesto = sintetico.montar("S0")
    a = dados["a_pagamentos"]
    na_coorte = a["planejado_ns"] >= sintetico.T0
    a.loc[na_coorte, "http"] = 0
    dados["c_chamadas"]["drenagem"] = 1
    assert metricas.calcular(dados, manifesto, sintetico.CONFIG)["r"] == 1


def test_spec_9_2_pool_cheio_a_partir_de_190_threads():
    dados, manifesto = sintetico.montar("S0")
    amostras = dados["b_amostras"]
    amostras["threadsOcupadas"] = 189
    amostras.loc[(amostras["t_ns"] - sintetico.T0) // sintetico.S < 30, "threadsOcupadas"] = 190  # 30 dos 120 s
    assert metricas.calcular(dados, manifesto, sintetico.CONFIG)["pool_cheio"] == pytest.approx(0.25)


def test_spec_9_2_w_c_so_de_quem_chamou_c_e_saiu_antes_da_drenagem():
    dados, manifesto = sintetico.montar("S0")
    b = dados["b_requisicoes"]
    fim_da_carga = sintetico.T0 + 126 * sintetico.S
    da_coorte = b.index[(b["tipo"] == "PAGAMENTO") & (b["entrada_thread_ns"] > sintetico.T0)]
    b.loc[da_coorte[:100], ["tentativas", "tempo_c_us"]] = 0
    b.loc[da_coorte[100:200], ["saida_ns", "tempo_c_us"]] = [fim_da_carga + 1, 1000]
    assert metricas.calcular(dados, manifesto, sintetico.CONFIG)["w_c_ms"] == 106


def test_spec_7_4_ler_teste_devolve_os_oito_arquivos_com_vazio_como_texto(tmp_path):
    dados, _ = sintetico.montar("SC4")
    for nome, tabela in dados.items():
        tabela.to_csv(tmp_path / f"{nome}.csv.gz", index=False)
    lidos = metricas.ler_teste(tmp_path)
    assert set(lidos) == set(dados)
    for nome in ("a_pagamentos", "b_requisicoes", "b_banco", "c_chamadas"):
        pd.testing.assert_frame_equal(lidos[nome], dados[nome], check_dtype=False)


def test_spec_9_9_no_tempo_em_grupos_de_5_s_do_instante_0_ao_fim_da_carga():
    dados, manifesto = sintetico.montar("SC1", "base")
    b, a = dados["b_amostras"], dados["a_pagamentos"]
    b["threadsOcupadas"], b["filaTomcat"] = 7, 0
    b.loc[(b["t_ns"] >= sintetico.T0 + 10 * sintetico.S) & (b["t_ns"] < sintetico.T0 + 15 * sintetico.S), "filaTomcat"] = 40
    a.loc[(a["planejado_ns"] >= sintetico.T0 + 20 * sintetico.S) & (a["planejado_ns"] < sintetico.T0 + 25 * sintetico.S), "http"] = 202
    tempo = metricas.no_tempo(dados, manifesto, sintetico.CONFIG).set_index("t_s")
    assert list(tempo.index) == list(range(0, 240, 5))
    assert set(tempo["threads"]) == {7}
    assert tempo["fila"][tempo["fila"] > 0].to_dict() == {10: 40}
    assert tempo["sucesso"][tempo["sucesso"] < 1].to_dict() == {20: 0}


def test_spec_9_1_a_latencia_conta_do_instante_planejado():
    dados, manifesto = sintetico.montar("S0")
    antes = metricas.calcular(dados, manifesto, CONFIG)["latencia_p99_ms"]
    dados["a_pagamentos"]["enviado_ns"] += 40 * MS
    assert metricas.calcular(dados, manifesto, CONFIG)["latencia_p99_ms"] == antes
