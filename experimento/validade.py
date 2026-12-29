"""Diz se um teste vale (SPEC 8.6). Nunca olha y nem r: teste nao e refeito porque o resultado pareceu estranho."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from analise import metricas, reconciliacao
from analise.metricas import MS, S, Janela, janela_ns, na_janela
from experimento import chegadas, configuracao, criterios

Resposta = tuple[bool, Any]  # passou?, valor medido


@dataclass(frozen=True)
class _Teste:
    dados: dict[str, pd.DataFrame]
    manifesto: dict[str, Any]
    config: dict[str, Any]  # ja com as trocas da combinacao
    trechos: list[chegadas.Trecho]
    carga: Janela   # do comeco do aquecimento ao fim da carga
    coorte: Janela  # a janela medida
    fim_do_aquecimento: Janela
    com_b: bool = True


def julgar(dados: dict[str, pd.DataFrame], manifesto: dict[str, Any], config: dict[str, Any],
           janela_val03_s: float = criterios.VAL03_JANELA_S) -> dict[str, Any]:
    """O campo `validade` do manifesto. dados: o que metricas.ler_teste devolve."""
    _, config = configuracao.combinacao(config, manifesto["combinacao"])
    trechos = chegadas.trechos_do_cenario(config, manifesto["cenario"], manifesto["xReqS"])
    t0_ns = manifesto["t0Ns"]
    t = _Teste(dados, manifesto, config, trechos,
               carga=janela_ns(t0_ns, trechos[0][0], trechos[-1][1]),
               coorte=janela_ns(t0_ns, *config["cenarios"][manifesto["cenario"]]["coorte"]),
               fim_do_aquecimento=janela_ns(t0_ns, -janela_val03_s, 0))
    return _aplicar(CRITERIOS, t) | {"alertas": _alertas(t)}


def julgar_em_c(dados: dict[str, pd.DataFrame], manifesto: dict[str, Any], config: dict[str, Any],
                trechos: list[chegadas.Trecho]) -> dict[str, Any]:
    """O mesmo, para o k6 direto em C, sem B (REQ-P05). O ultimo trecho e a janela medida."""
    t0_ns = manifesto["t0Ns"]
    inicio, fim, _ = trechos[-1]
    t = _Teste(dados, manifesto, config, trechos, carga=janela_ns(t0_ns, trechos[0][0], fim),
               coorte=janela_ns(t0_ns, inicio, fim), fim_do_aquecimento=janela_ns(t0_ns, 0, 0), com_b=False)
    return _aplicar(CRITERIOS_EM_C, t) | {"alertas": []}


def _aplicar(criterios_: tuple[Callable[[_Teste], Resposta], ...], t: _Teste) -> dict[str, Any]:
    julgados = {}
    for criterio in criterios_:
        ok, valor = criterio(t)
        julgados[criterio.__name__.strip("_").upper()] = {"ok": bool(ok), "valor": _para_json(valor)}
    return {"valido": all(c["ok"] for c in julgados.values()), "criterios": julgados}


def _para_json(valor: Any) -> Any:
    """Arredonda, e troca por None o que nao pode ser medido (o NaN nao cabe em JSON)."""
    if isinstance(valor, dict):
        return {nome: _para_json(v) for nome, v in valor.items()}
    if isinstance(valor, list):
        return [_para_json(v) for v in valor]
    if isinstance(valor, float):
        return None if math.isnan(valor) else round(valor, 6)
    return valor


# Toda comparacao esta escrita como "medido <= limite": medida que falta e NaN, a conta da falso e o teste reprova.

def _val01(t: _Teste) -> Resposta:
    """Todo envio planejado tem um registro, e so um."""
    sementes = t.manifesto["sementes"]
    lista = chegadas.gerar_lista(t.trechos, t.config["gerador"]["consultas_por_s"],
                                 sementes["pagamentos"], sementes["consultas"])
    prefixo = chegadas.prefixo(t.manifesto["idTeste"], t.manifesto["tentativa"])
    pagamentos = [chegadas.id_pagamento(prefixo, i) for i, (_, tipo) in enumerate(lista) if tipo == chegadas.PAGAMENTO]
    consultas = [i for i, (_, tipo) in enumerate(lista) if tipo == chegadas.CONSULTA]
    a, q = t.dados["a_pagamentos"], t.dados["a_consultas"]
    ok = sorted(a["id_pagamento"]) == pagamentos and sorted(q["seq"]) == consultas
    return ok, {"planejados": len(lista), "registrados": len(a) + len(q)}


def _val02(t: _Teste) -> Resposta:
    """O gerador enviou na hora."""
    a = na_janela(t.dados["a_pagamentos"], t.coorte)
    atraso_ms = (a["enviado_ns"] - a["planejado_ns"]) / MS
    p99, maximo = float(atraso_ms.quantile(0.99)), float(atraso_ms.max())
    return (p99 <= criterios.VAL02_ATRASO_P99_MS and maximo <= criterios.VAL02_ATRASO_MAX_MS,
            {"p99Ms": p99, "maxMs": maximo})


def _val03(t: _Teste) -> Resposta:
    """Antes da falha, tudo ia bem."""
    a = na_janela(t.dados["a_pagamentos"], t.fim_do_aquecimento)
    sucesso = float((metricas.categorias(a, t.config["metrica"]["slo_ms"]) == "SUCESSO").mean())
    return sucesso >= criterios.VAL03_SUCESSO_MIN, sucesso


def _val04(t: _Teste) -> Resposta:
    """B e C partiram do zero, e B com os parametros pedidos."""
    repouso = {"circuito": "FECHADO", "linhasNoBanco": 1}  # o resto e 0 ou false
    residuos = [f"{lado}.{campo}={valor}" for lado, estado in t.manifesto["estadoInicial"].items()
                for campo, valor in estado.items() if valor != repouso.get(campo, 0)]
    esperada = configuracao.config_esperada_de_b(t.config, configuracao.combinacao(t.config, t.manifesto["combinacao"])[0])
    if t.manifesto["configB"] != esperada:
        residuos.append("configB")
    return not residuos, residuos


def _trechos_de_c(t: _Teste) -> list[tuple[pd.DataFrame, float, float]]:
    """Chamadas fora da drenagem, por trecho do estado de C em que o atendimento comecou, com o erro e a media nominais.

    So os trechos com chamadas bastantes para julgar.
    """
    chamadas = t.dados["c_chamadas"]
    chamadas = chamadas[chamadas["drenagem"] == 0]
    saudavel_ms = t.config["adquirente"]["media_ms"]
    trechos, desde = [], 0
    for trecho in t.manifesto["agendaC"]["trechos"]:
        trechos += [((desde, trecho["inicioNs"]), 0.0, saudavel_ms),
                    ((trecho["inicioNs"], trecho["fimNs"]), trecho["erro"], trecho["mediaMs"])]
        desde = trecho["fimNs"]
    trechos.append(((desde, 2**63 - 1), 0.0, saudavel_ms))
    separadas = [(na_janela(chamadas, janela, "inicio_ns"), erro, media) for janela, erro, media in trechos]
    return [s for s in separadas if len(s[0]) >= criterios.VAL05_VAL06_CHAMADAS_MIN]


def _val05(t: _Teste) -> Resposta:
    """C falhou na taxa pedida."""
    valores = []
    for chamadas, p, _ in _trechos_de_c(t):
        n = len(chamadas)
        limite = max(criterios.VAL05_ERRO_MIN, criterios.VAL05_VAL06_DESVIOS * math.sqrt(p * (1 - p) / n))
        valores.append({"n": n, "nominal": p, "medido": float(chamadas["falhou"].mean()), "limite": limite})
    return all(abs(v["medido"] - v["nominal"]) <= v["limite"] for v in valores), valores


def _val06(t: _Teste) -> Resposta:
    """C atendeu no tempo pedido."""
    valores = []
    for chamadas, _, media_ms in _trechos_de_c(t):
        n = len(chamadas)
        medido = float((chamadas["fim_ns"] - chamadas["inicio_ns"]).mean() / MS)
        limite = max(criterios.VAL06_TEMPO_MIN,
                     criterios.VAL05_VAL06_DESVIOS * t.config["adquirente"]["cv"] / math.sqrt(n))
        valores.append({"n": n, "nominalMs": media_ms, "medidoMs": medido, "limite": limite})
    return all(abs(v["medidoMs"] / v["nominalMs"] - 1) <= v["limite"] for v in valores), valores


def _val07(t: _Teste) -> Resposta:
    """B e C acabaram o que tinham."""
    drenagem_s = t.manifesto["duracaoS"]["drenagem"]
    return drenagem_s <= t.config["tempos_s"]["drenagem_max"], drenagem_s


def _val08(t: _Teste) -> Resposta:
    """Nenhum limite escondido em B: nem o pool HTTP nem o do banco seguraram pagamentos."""
    amostras = na_janela(t.dados["b_amostras"], t.carga, "t_ns")
    http = float((amostras["poolHttpEsperando"] > 0).mean())
    banco = float((amostras["poolBancoEsperando"] > 0).mean())
    return http <= 0 and banco <= criterios.VAL08_ESPERA_BANCO_MAX, {"poolHttp": http, "poolBanco": banco}


def _val09(t: _Teste) -> Resposta:
    """Quase toda chamada de B chegou a C. Pelo codigo final nao se veria a tentativa que o retry refez."""
    tentativas = int(t.dados["b_requisicoes"]["tentativas"].sum())
    fracao = (tentativas - len(t.dados["c_chamadas"])) / max(1, tentativas)
    return fracao <= criterios.VAL09_INACESSIVEL_MAX, fracao


def _val10(t: _Teste) -> Resposta:
    """A, B, C e banco contam a mesma historia."""
    a = t.dados["a_pagamentos"]
    contagem = metricas.categorias(a, t.config["metrica"]["slo_ms"]).value_counts()
    valores = reconciliacao.divergencias(t.dados)
    valores["semCategoria"] = int(a["id_pagamento"].nunique() - contagem.sum())
    return not any(valores.values()), valores


def _val11(t: _Teste) -> Resposta:
    """O relogio nao saltou, e A e B contam o mesmo tempo (REQ-A08)."""
    recursos = t.dados["recursos"].drop_duplicates("t_ns")
    deslocamento = recursos["deslocamento_ns"]
    amplitude_ms = float((deslocamento.max() - deslocamento.min()) / MS)
    lacuna_s = float(recursos["t_ns"].diff().max() / S)
    ok = amplitude_ms <= criterios.VAL11_RELOGIO_MAX_MS and lacuna_s <= criterios.VAL11_LACUNA_MAX_S
    if not t.com_b:
        return ok, {"amplitudeMs": amplitude_ms, "maiorLacunaS": lacuna_s}
    desalinhamento_ms = t.manifesto["relogio"]["desalinhamentoMs"]
    ok = (ok and desalinhamento_ms is not None and abs(desalinhamento_ms) <= criterios.VAL11_RELOGIO_MAX_MS)
    return ok, {"amplitudeMs": amplitude_ms, "desalinhamentoMs": desalinhamento_ms, "maiorLacunaS": lacuna_s}


def _val12(t: _Teste) -> Resposta:
    """Os conteineres ficaram inteiros, e C nunca congelou."""
    conteineres = t.manifesto["conteineres"]
    lacuna_ms = float(t.dados["c_amostras"]["t_ns"].diff().max() / MS)
    return (not any(conteineres.values()) and lacuna_ms <= criterios.VAL12_LACUNA_MAX_MS,
            {**conteineres, "maiorLacunaMs": lacuna_ms})


def _cpu_media(t: _Teste, parte: str) -> float:
    recursos = na_janela(t.dados["recursos"], t.coorte, "t_ns")
    return float(recursos.loc[recursos["processo"] == parte, "cpu_pct_da_cota"].mean())


def _val13(t: _Teste) -> Resposta:
    """Sobrou CPU para o gerador e para C."""
    medias = {parte: _cpu_media(t, parte) for parte in ("gerador", "adquirente")}
    return all(m < criterios.VAL13_CPU_MAX_PCT for m in medias.values()), medias


def _val14(t: _Teste) -> Resposta:
    """Little: as threads ocupadas que B amostra sao as que os registros dele explicam."""
    inicio, fim = t.coorte
    b = t.dados["b_requisicoes"]
    em_thread_ns = (b["saida_ns"].clip(upper=fim) - b["entrada_thread_ns"].clip(lower=inicio)).clip(lower=0)
    dos_registros = float(em_thread_ns.sum() / (fim - inicio))
    amostrado = float(na_janela(t.dados["b_amostras"], t.coorte, "t_ns")["threadsOcupadas"].mean())
    limite = max(criterios.VAL14_DIFERENCA_MAX * dos_registros, criterios.VAL14_DIFERENCA_MAX_THREADS)
    return abs(amostrado - dos_registros) <= limite, {"amostrado": amostrado, "dosRegistros": dos_registros}


CRITERIOS = (_val01, _val02, _val03, _val04, _val05, _val06, _val07, _val08, _val09, _val10, _val11, _val12, _val13,
             _val14)
CRITERIOS_EM_C = (_val01, _val02, _val11, _val12, _val13)


def _alertas(t: _Teste) -> list[str]:
    """Nao invalidam: podem ser efeito da combinacao."""
    cpu_b = _cpu_media(t, "gateway")
    return [f"CPU de B: {cpu_b:.0f}% da cota na janela"] if cpu_b > criterios.VAL13_CPU_MAX_PCT else []
