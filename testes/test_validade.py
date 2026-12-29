"""VAL01 a VAL14 (SPEC 8.6): cada criterio com um caso que passa e um que falha. Dados de sintetico.py."""

import json

import pytest

import sintetico
from analise import metricas
from experimento import chegadas, validade
from sintetico import CONFIG, MS, S, T0

TODOS = [f"VAL{i:02d}" for i in range(1, 15)]


@pytest.fixture(scope="module")
def modelos() -> dict:
    return {cenario: sintetico.montar(cenario) for cenario in ("S0", "SC4")}


@pytest.fixture
def s0(modelos):
    return sintetico.copiar(modelos["S0"])


@pytest.fixture
def sc4(modelos):
    return sintetico.copiar(modelos["SC4"])


def reprovados(teste) -> list[str]:
    v = validade.julgar(*teste, CONFIG)
    assert list(v["criterios"]) == TODOS
    json.dumps(v, allow_nan=False)  # tem de caber no manifesto
    ruins = [nome for nome, c in v["criterios"].items() if not c["ok"]]
    assert v["valido"] == (not ruins)
    return ruins


def do_aquecimento(tabela, coluna: str, ultimos_s: float):
    return (tabela[coluna] >= T0 - ultimos_s * S) & (tabela[coluna] < T0)


@pytest.mark.parametrize("cenario", ["S0", "SA2", "SC1", "SC2", "SC3", "SC4"])
def test_val01_a_val14_teste_sem_defeito_e_valido(cenario):
    assert reprovados(sintetico.montar(cenario)) == []


def test_val04_vale_para_combinacao_com_tecnicas_e_com_troca():
    assert reprovados(sintetico.montar("SC4", "adm+blk+cb@50+rt")) == []


# --- VAL01 e VAL02: o gerador ---

def test_val01_envio_sem_registro_reprova(s0):
    dados, _ = s0
    dados["a_consultas"] = dados["a_consultas"].drop(index=7)
    assert reprovados(s0) == ["VAL01"]


def test_val01_registro_repetido_no_lugar_de_outro_reprova(s0):
    dados, _ = s0
    dados["a_consultas"].loc[7, "seq"] = dados["a_consultas"].loc[8, "seq"]
    assert reprovados(s0) == ["VAL01"]


@pytest.mark.parametrize("fracao, atraso_ms, esperado", [
    (1.00, 50, []), (0.02, 51, ["VAL02"]), (0.005, 999, []), (0.0001, 1001, ["VAL02"])])
def test_val02_atraso_de_envio_na_coorte(s0, fracao, atraso_ms, esperado):
    a = s0[0]["a_pagamentos"]
    coorte = a.index[a["planejado_ns"] >= T0]
    a.loc[coorte[:max(1, round(fracao * len(coorte)))], "enviado_ns"] += atraso_ms * MS
    assert reprovados(s0) == esperado


def test_val02_so_olha_a_coorte(s0):
    a = s0[0]["a_pagamentos"]
    a.loc[a["planejado_ns"] < T0, "enviado_ns"] += 2000 * MS
    assert reprovados(s0) == []


# --- VAL03 e VAL04: o comeco ---

@pytest.mark.parametrize("um_a_cada, ultimos_s, esperado", [(60, 15, []), (40, 15, ["VAL03"])])
def test_val03_sucesso_no_fim_do_aquecimento(s0, um_a_cada, ultimos_s, esperado):
    a = s0[0]["a_pagamentos"]
    a.loc[a.index[do_aquecimento(a, "planejado_ns", ultimos_s)][::um_a_cada], "recebido_ns"] += 2 * S
    assert reprovados(s0) == esperado


def test_val03_o_comeco_do_aquecimento_nao_conta(s0):
    a = s0[0]["a_pagamentos"]
    a.loc[a["planejado_ns"] < T0 - 15 * S, "recebido_ns"] += 2 * S
    assert reprovados(s0) == []


def test_val03_a_janela_do_ensaio_e_a_que_se_pede(s0):
    a = s0[0]["a_pagamentos"]
    a.loc[do_aquecimento(a, "planejado_ns", 15) & ~do_aquecimento(a, "planejado_ns", 5), "recebido_ns"] += 2 * S
    assert reprovados(s0) == ["VAL03"]
    assert validade.julgar(*s0, CONFIG, janela_val03_s=5)["valido"]


@pytest.mark.parametrize("lado, campo, valor", [
    ("b", "filaTomcat", 1), ("b", "circuito", "ABERTO"), ("b", "linhasNoBanco", 2), ("b", "linhasNoBanco", 0),
    ("c", "registros", 3), ("c", "agendaAtiva", True), ("c", "drenando", True)])
def test_val04_residuo_no_estado_inicial_reprova(s0, lado, campo, valor):
    s0[1]["estadoInicial"][lado][campo] = valor
    assert reprovados(s0) == ["VAL04"]


def test_val04_config_diferente_reprova(s0):
    s0[1]["configB"]["pool_http"] = 25
    assert reprovados(s0) == ["VAL04"]


# --- VAL05 a VAL07: C e a drenagem ---

def errar_mais(teste, quantos: int) -> None:
    c = teste[0]["c_chamadas"]
    c.loc[c.index[(c["falhou"] == 0) & (c["inicio_ns"] >= T0)][:quantos], "falhou"] = 1


@pytest.mark.parametrize("cenario, a_mais, esperado", [
    ("S0", 0.019, []), ("S0", 0.021, ["VAL05"]), ("SC4", 0.019, []), ("SC4", 0.021, ["VAL05"])])
def test_val05_taxa_de_erro_por_trecho(modelos, cenario, a_mais, esperado):
    # Com ~27 mil chamadas, 3 desvios dao menos que 2 pontos: vale o piso de 0,02.
    teste = sintetico.copiar(modelos[cenario])
    c = teste[0]["c_chamadas"]
    na_carga = ((c["inicio_ns"] >= T0) & (c["inicio_ns"] < T0 + 120 * S)).sum()
    if cenario == "S0":  # sem agenda, ha um trecho so: o teste inteiro
        na_carga = len(c)
    errar_mais(teste, round(a_mais * na_carga))
    assert reprovados(teste) == esperado


def test_val05_com_poucas_chamadas_a_tolerancia_cresce(sc4):
    # 150 chamadas a 40%: 3 desvios = 12 pontos. 50% passa e 55% nao.
    c = sc4[0]["c_chamadas"]
    trecho = c.index[c["inicio_ns"] >= T0]
    c.loc[trecho[150:], "drenagem"] = 1
    c.loc[trecho[:150], "falhou"] = [1] * 75 + [0] * 75
    assert reprovados(sc4) == []
    c.loc[trecho[:150], "falhou"] = [1] * 83 + [0] * 67
    assert reprovados(sc4) == ["VAL05"]


def test_val05_val06_nao_olham_a_drenagem_nem_trecho_com_menos_de_100(sc4):
    c = sc4[0]["c_chamadas"]
    trecho = c.index[c["inicio_ns"] >= T0]
    c.loc[trecho, "falhou"] = 0
    c.loc[trecho, "fim_ns"] = c["inicio_ns"] + MS
    assert reprovados(sc4) == ["VAL05", "VAL06"]
    c.loc[trecho[99:], "drenagem"] = 1
    assert reprovados(sc4) == []


def test_val05_vale_o_trecho_em_que_o_atendimento_comecou(sc4):
    c = sc4[0]["c_chamadas"]
    que_falharam = (c["falhou"] == 1).to_numpy().nonzero()[0][:200]
    c.loc[c.index[que_falharam], "chegada_ns"] = T0 - S  # chegaram com C saudavel e esperaram na fila
    assert reprovados(sc4) == []


@pytest.mark.parametrize("fator, esperado", [(1.029, []), (1.031, ["VAL06"]), (0.969, ["VAL06"])])
def test_val06_tempo_medio_de_atendimento(s0, fator, esperado):
    c = s0[0]["c_chamadas"]
    c["fim_ns"] = c["inicio_ns"] + round(105 * fator * MS)
    assert reprovados(s0) == esperado


@pytest.mark.parametrize("drenagem_s, esperado", [(120, []), (120.2, ["VAL07"])])
def test_val07_drenagem(s0, drenagem_s, esperado):
    s0[1]["duracaoS"]["drenagem"] = drenagem_s
    assert reprovados(s0) == esperado


# --- VAL08 e VAL09: limites escondidos ---

def test_val08_uma_espera_pelo_pool_http_na_carga_reprova(s0):
    amostras = s0[0]["b_amostras"]
    amostras.loc[amostras["t_ns"] >= T0 + 120 * S, ["poolHttpEsperando", "poolBancoEsperando"]] = 5
    assert reprovados(s0) == [], "a drenagem nao conta"
    amostras.loc[amostras.index[amostras["t_ns"] >= T0][0], "poolHttpEsperando"] = 1
    assert reprovados(s0) == ["VAL08"]


@pytest.mark.parametrize("amostras_com_espera, esperado", [(15, []), (16, ["VAL08"])])
def test_val08_espera_pelo_pool_do_banco_em_ate_1_por_cento(s0, amostras_com_espera, esperado):
    amostras = s0[0]["b_amostras"]  # 150 s de carga = 1.500 amostras
    amostras.loc[amostras.index[amostras["t_ns"] >= T0][:amostras_com_espera], "poolBancoEsperando"] = 1
    assert reprovados(s0) == esperado


@pytest.mark.parametrize("fracao, esperado", [(0.0009, []), (0.0012, ["VAL09"])])
def test_val09_chamadas_que_nao_chegaram_a_c(s0, fracao, esperado):
    c = s0[0]["c_chamadas"]
    s0[0]["c_chamadas"] = c.iloc[round(fracao * len(c)):]
    assert reprovados(s0) == esperado


def test_val09_conta_a_tentativa_que_o_retry_escondeu(s0):
    # B tentou duas vezes, a segunda deu certo: o codigo final nao mostra a que nao chegou a C.
    dados, _ = s0
    pagos = dados["b_requisicoes"].index[dados["b_requisicoes"]["tipo"] == "PAGAMENTO"][:100]
    dados["b_requisicoes"].loc[pagos, "tentativas"] = 2
    dados["b_banco"].loc[1:100, "tentativas"] = 2
    assert reprovados(s0) == ["VAL09"]


# --- VAL10: reconciliacao ---

def test_val10_banco_diferente_do_registro_de_b_reprova(s0):
    s0[0]["b_banco"].loc[5, "estado"] = "DESCONHECIDO"
    assert reprovados(s0) == ["VAL10"]


def test_val10_recebido_sobrando_reprova(s0):
    s0[0]["b_banco"].loc[5, "estado"] = "RECEBIDO"
    assert reprovados(s0) == ["VAL10"]


def test_val10_pagamento_so_em_b_reprova(s0):
    s0[0]["a_pagamentos"] = s0[0]["a_pagamentos"].iloc[1:]
    assert reprovados(s0) == ["VAL01", "VAL10"]


def test_val10_cobranca_de_pagamento_desconhecido_reprova(s0):
    s0[0]["c_chamadas"].loc[0, "id_pagamento"] = "intruso"
    assert reprovados(s0) == ["VAL10"]


# --- VAL11: relogio ---

@pytest.mark.parametrize("salto_ms, esperado", [(50, []), (120, ["VAL11"])])
def test_val11_req_a08_salto_no_deslocamento(s0, salto_ms, esperado):
    recursos = s0[0]["recursos"]
    recursos.loc[recursos["t_ns"] >= T0 + 60 * S, "deslocamento_ns"] += salto_ms * MS
    assert reprovados(s0) == esperado


@pytest.mark.parametrize("desalinhamento, esperado", [(-50, []), (51, ["VAL11"]), (-51, ["VAL11"]), (None, ["VAL11"])])
def test_val11_req_a08_desalinhamento_entre_a_e_b(s0, desalinhamento, esperado):
    s0[1]["relogio"]["desalinhamentoMs"] = desalinhamento
    assert reprovados(s0) == esperado


@pytest.mark.parametrize("perdidas, esperado", [(1, []), (2, ["VAL11"])])
def test_val11_lacuna_nas_amostras_de_recursos(s0, perdidas, esperado):
    recursos = s0[0]["recursos"]  # uma amostra por segundo: sem 1, lacuna de 2 s; sem 2, de 3 s
    faltam = (recursos["t_ns"] > T0) & (recursos["t_ns"] <= T0 + perdidas * S)
    s0[0]["recursos"] = recursos[~faltam]
    assert reprovados(s0) == esperado


# --- VAL12 a VAL14: maquina e instrumentacao ---

@pytest.mark.parametrize("problema", ["reiniciaram", "semMemoria"])
def test_val12_conteiner_que_reiniciou_ou_estourou_a_memoria(s0, problema):
    s0[1]["conteineres"][problema] = ["postgres"]
    assert reprovados(s0) == ["VAL12"]


@pytest.mark.parametrize("perdidas, esperado", [(5, []), (6, ["VAL12"])])
def test_val12_lacuna_nas_amostras_de_c(s0, perdidas, esperado):
    s0[0]["c_amostras"] = s0[0]["c_amostras"].drop(index=range(500, 500 + perdidas))
    assert reprovados(s0) == esperado


def usar_cpu(teste, parte: str, pct: float, a_partir_s: float = 0) -> None:
    r = teste[0]["recursos"]
    r.loc[(r["processo"] == parte) & (r["t_ns"] >= T0 + a_partir_s * S), "cpu_pct_da_cota"] = pct


@pytest.mark.parametrize("parte", ["gerador", "adquirente"])
def test_val13_cpu_media_na_janela(s0, parte):
    usar_cpu(s0, parte, 84.9)
    assert reprovados(s0) == []
    usar_cpu(s0, parte, 85)
    assert reprovados(s0) == ["VAL13"]


def test_val13_so_olha_a_janela(s0):
    usar_cpu(s0, "gerador", 100, a_partir_s=120)
    assert reprovados(s0) == []


def test_val13_cpu_de_b_so_gera_alerta(s0):
    assert validade.julgar(*s0, CONFIG)["alertas"] == []
    usar_cpu(s0, "gateway", 95)
    v = validade.julgar(*s0, CONFIG)
    assert v["valido"] and len(v["alertas"]) == 1 and "CPU" in v["alertas"][0]


@pytest.mark.parametrize("threads_a_mais, esperado", [(1, []), (3, ["VAL14"]), (-3, ["VAL14"])])
def test_val14_little_com_piso_de_2_threads(s0, threads_a_mais, esperado):
    s0[0]["b_amostras"]["threadsOcupadas"] += threads_a_mais  # L de ~25 threads: 5% seriam 1,2
    assert reprovados(s0) == esperado


def test_val14_little_acima_de_40_threads_vale_5_por_cento():
    teste = sintetico.montar("SC2")  # L de ~160 threads: 5% sao 8
    teste[0]["b_amostras"]["threadsOcupadas"] += 6
    assert reprovados(teste) == []
    teste[0]["b_amostras"]["threadsOcupadas"] += 6
    assert reprovados(teste) == ["VAL14"]


# --- o que nao pode acontecer ---

def test_spec_8_6_validade_nao_depende_de_y_nem_de_r(s0, modelos):
    a = s0[0]["a_pagamentos"]
    na_coorte = a["planejado_ns"] >= T0
    a.loc[na_coorte, ["http", "resultado"]] = [0, "DESISTIU"]
    a.loc[na_coorte, "recebido_ns"] = a["planejado_ns"] + 5 * S
    antes, depois = (metricas.calcular(*t, CONFIG) for t in (modelos["S0"], s0))
    assert (antes["y"], antes["r"], depois["y"], depois["r"]) == (1, 0, 0, 1)
    assert validade.julgar(*s0, CONFIG) == validade.julgar(*modelos["S0"], CONFIG)


def test_arquivo_sem_linhas_reprova_e_nao_quebra(s0):
    for nome in ("a_pagamentos", "b_amostras", "c_amostras", "recursos"):
        s0[0][nome] = s0[0][nome].iloc[:0]
    assert {"VAL01", "VAL02", "VAL03", "VAL08", "VAL10", "VAL11", "VAL12", "VAL13", "VAL14"} <= set(reprovados(s0))


# --- sem B (REQ-P05) ---

def reprovados_em_c(teste) -> list[str]:
    dados, manifesto = teste
    manifesto["relogio"].pop("desalinhamentoMs", None)
    trechos = chegadas.trechos_do_cenario(CONFIG, "S0", manifesto["xReqS"])
    v = validade.julgar_em_c(dados, manifesto, CONFIG, trechos)
    assert list(v["criterios"]) == ["VAL01", "VAL02", "VAL11", "VAL12", "VAL13"]
    return [nome for nome, c in v["criterios"].items() if not c["ok"]]


def test_req_p05_nos_passos_sem_b_so_valem_os_criterios_da_spec(s0):
    assert reprovados_em_c(s0) == []


def test_req_p05_sem_b_o_salto_do_relogio_ainda_reprova(s0):
    recursos = s0[0]["recursos"]
    recursos.loc[recursos["t_ns"] >= T0 + 60 * S, "deslocamento_ns"] += 120 * MS
    assert reprovados_em_c(s0) == ["VAL11"]


def test_req_p05_sem_b_envio_que_falta_e_atraso_reprovam(s0):
    dados, _ = s0
    dados["a_pagamentos"] = dados["a_pagamentos"].drop(index=3)
    dados["a_pagamentos"]["enviado_ns"] += 60 * MS
    assert reprovados_em_c(s0) == ["VAL01", "VAL02"]
