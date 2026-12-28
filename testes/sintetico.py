"""Um teste inteiro inventado, com tudo certo, para os testes de validade, reconciliacao e metricas.

Cada pagamento chega a B 1 ms depois do envio, chama C uma vez e e atendido no tempo medio do trecho.
Quem usa estraga uma copia e confere o que muda.
"""

import copy
from typing import Any

import numpy as np
import pandas as pd

from experimento import chegadas, configuracao

MS = 1_000_000
S = 1_000_000_000
T0 = 5_000 * S
CONFIG = configuracao.carregar()
X = CONFIG["capacidade"]["x_nominal"]

Dados = dict[str, pd.DataFrame]


def montar(cenario: str = "S0", combinacao: str = "base") -> tuple[Dados, dict[str, Any]]:
    """Os 8 arquivos e o manifesto de um teste valido."""
    profiles, config = configuracao.combinacao(CONFIG, combinacao)
    trechos = chegadas.trechos_do_cenario(config, cenario, X)
    lista = chegadas.lista_do_teste(config, cenario, "1", X)
    id_teste = configuracao.id_teste("r1", combinacao, cenario)
    ms, tipo = np.array(lista).T
    planejado = T0 + np.round(ms * MS).astype("int64")
    fase = np.select([(ms >= i * 1000) & (ms < f * 1000) for i, f, _ in trechos],
                     ["aquecimento"] + [f"fase{i}" for i in range(1, len(trechos))], default="?")
    seq = np.arange(len(lista))
    p = tipo == chegadas.PAGAMENTO
    ids = np.array([f"{id_teste}-t1-{i:06d}" for i in seq[p]])

    # C: o trecho da agenda diz o tempo e, em intervalos regulares, quem falha
    c_cfg = config["cenarios"][cenario].get("c")
    chegada_c = planejado[p] + 2 * MS
    lento = np.zeros(p.sum(), dtype=bool)
    falhou = np.zeros(p.sum(), dtype=int)
    media, rede, agenda = np.full(p.sum(), 105.0), np.zeros(p.sum()), []
    if c_cfg:
        inicio, fim = T0 + c_cfg["de"] * S, T0 + c_cfg["ate"] * S
        lento = (chegada_c >= inicio) & (chegada_c < fim)
        media[lento], rede[lento] = c_cfg["media_ms"], c_cfg["rede_ms"]
        n = np.arange(lento.sum())
        falhou[lento] = np.floor((n + 1) * c_cfg["erro"]) > np.floor(n * c_cfg["erro"])
        agenda = [{"inicioNs": inicio, "fimNs": fim, "mediaMs": c_cfg["media_ms"], "redeMs": c_cfg["rede_ms"],
                   "erro": c_cfg["erro"]}]
    fim_c = chegada_c + (media * MS).astype("int64")
    saida_b = fim_c + (rede * MS).astype("int64") + MS

    a = pd.DataFrame({"id_pagamento": ids, "fase": fase[p], "planejado_ns": planejado[p], "enviado_ns": planejado[p],
                      "recebido_ns": saida_b + MS, "http": np.where(falhou, 502, 200),
                      "codigo": np.where(falhou, "FALHA_EXTERNA", ""), "cobrado": np.where(falhou, "false", ""),
                      "resultado": "RESPOSTA"})
    consultas = pd.DataFrame({"seq": seq[~p], "fase": fase[~p], "planejado_ns": planejado[~p],
                              "enviado_ns": planejado[~p], "recebido_ns": planejado[~p] + 3 * MS, "http": 200,
                              "resultado": "RESPOSTA"})
    b = pd.DataFrame({"id_pagamento": ids, "tipo": "PAGAMENTO", "entrada_thread_ns": a["planejado_ns"] + MS,
                      "admitido_ns": np.nan, "saida_ns": saida_b, "http": a["http"], "codigo": a["codigo"],
                      "tentativas": 1, "tempo_c_us": (saida_b - chegada_c) // 1000})
    b_consultas = pd.DataFrame({"id_pagamento": "", "tipo": "CONSULTA",
                                "entrada_thread_ns": consultas["planejado_ns"] + MS, "admitido_ns": np.nan,
                                "saida_ns": consultas["planejado_ns"] + 2 * MS, "http": 200, "codigo": "",
                                "tentativas": 0, "tempo_c_us": 0})
    b = pd.concat([b, b_consultas], ignore_index=True)
    banco = pd.DataFrame({"id_pagamento": ["consulta-fixa", *ids], "valor_centavos": 1000,
                          "estado": ["AUTORIZADO", *np.where(falhou, "NAO_COBRADO", "AUTORIZADO")],
                          "codigo": ["", *a["codigo"]], "tentativas": [0, *np.ones(len(ids), dtype=int)],
                          "recebido_ns": [T0 - 40 * S, *a["planejado_ns"] + MS],
                          "finalizado_ns": [T0 - 40 * S, *saida_b]})
    c = pd.DataFrame({"seq": np.arange(len(ids)), "id_pagamento": ids, "chegada_ns": chegada_c,
                      "inicio_ns": chegada_c, "fim_ns": fim_c, "falhou": falhou, "cobrou": 1 - falhou, "drenagem": 0})

    comeco, fim = T0 - 35 * S, T0 + (trechos[-1][1] + 7) * S
    t = np.arange(comeco, fim, 100 * MS)
    ocupadas = (np.searchsorted(np.sort(b["entrada_thread_ns"]), t, "right")
                - np.searchsorted(np.sort(b["saida_ns"]), t, "right"))
    zeros = ["filaTomcat", "admissaoEmUso", "admissaoEsperando", "bulkheadEmUso", "chamadasNaJanela", "poolHttpEmUso",
             "poolHttpEsperando", "poolBancoEmUso", "poolBancoEsperando", "registros"]
    b_amostras = pd.DataFrame({"t_ns": t, "emAndamento": ocupadas, "threadsOcupadas": ocupadas, "circuito": "FECHADO",
                               "linhasNoBanco": np.nan} | dict.fromkeys(zeros, 0))
    c_amostras = pd.DataFrame({"t_ns": t, "em_atendimento": 0, "na_fila": 0, "aguardando_rede": 0})
    segundos = np.arange(comeco, fim, S)
    recursos = pd.concat([pd.DataFrame({"t_ns": segundos, "processo": parte, "cpu_pct_da_cota": 30.0,
                                        "memoria_mb": 500.0, "deslocamento_ns": 10**18})
                          for parte in ("gateway", "adquirente", "gerador", "postgres")], ignore_index=True)

    fluxos = ("pagamentos", "consultas")
    manifesto = {
        "idTeste": id_teste, "tentativa": 1, "combinacao": combinacao, "cenario": cenario, "xReqS": X, "t0Ns": T0,
        "sementes": {f: chegadas.semente(config["semente"], f, "1", cenario) for f in fluxos},
        "configB": configuracao.config_esperada_de_b(config, profiles),
        "agendaC": {"trechos": agenda},
        "estadoInicial": {
            "b": dict.fromkeys([*zeros, "emAndamento", "threadsOcupadas"], 0) | {"circuito": "FECHADO",
                                                                                "linhasNoBanco": 1},
            "c": {"emAtendimento": 0, "naFila": 0, "aguardandoRede": 0, "registros": 0, "agendaAtiva": False,
                  "drenando": False}},
        "conteineres": {"reiniciaram": [], "semMemoria": []},
        "relogio": {"deslocamentoNs": 10**18, "amplitudeMs": 0.0, "desalinhamentoMs": 0.5},
        "duracaoS": {"carga": 30 + trechos[-1][1] + 6, "drenagem": 1.0}}
    return {"a_pagamentos": a, "a_consultas": consultas, "b_requisicoes": b, "b_amostras": b_amostras,
            "b_banco": banco, "c_chamadas": c, "c_amostras": c_amostras, "recursos": recursos}, manifesto


def copiar(teste: tuple[Dados, dict]) -> tuple[Dados, dict]:
    dados, manifesto = teste
    return {nome: tabela.copy() for nome, tabela in dados.items()}, copy.deepcopy(manifesto)
