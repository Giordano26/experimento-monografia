"""As tabelas 1 a 6 (SPEC 9.9). Cada funcao devolve os numeros, para o CSV, e o texto em Markdown."""

import math
from collections.abc import Callable, Sequence
from typing import Any

import pandas as pd

from analise import classificacao
from analise.calculos import Resultados
from analise.classificacao import SC4_COM_50, Classe, Linha
from analise.medidas import Medidas, avaliar
from analise.recomendacao import CENARIOS, COM_RECUPERACAO, COMBINACOES, ORIGENS
from experimento import configuracao
from experimento.plano import BATERIAS
from experimento.relatorio import numero, tabela

Feita = tuple[pd.DataFrame, str]
VAZIO = "–"
COM_CB_50 = [nome for nome in configuracao.COMPLEMENTARES if "cb@50" in nome]
COLUNAS_DO_RESUMO = ["cenario", "combinacao", "n", "rodadas", "media", "min", "max"]


def _n(valor: float | None, casas: int = 2) -> str:
    return VAZIO if valor is None or math.isnan(valor) else numero(valor, casas)


def _com_faixa(linha: dict[str, Any] | None, casas: int = 2) -> str:
    return VAZIO if linha is None else (
        f"{_n(linha['media'], casas)} ({_n(linha['min'], casas)}–{_n(linha['max'], casas)})")


def _matriz(r: Resultados, metrica: str, cenarios: Sequence[str],
            celula: Callable[[dict[str, Any] | None], str]) -> Feita:
    """As 16 combinacoes nas linhas e os cenarios nas colunas. A ultima linha diz o n."""
    linhas = [linha for s in cenarios for linha in r.medidas.resumo(metrica, s, COMBINACOES)]
    por_celula = {(linha["cenario"], linha["combinacao"]): linha for linha in linhas}
    corpo = [[c, *(celula(por_celula.get((s, c))) for s in cenarios)] for c in COMBINACOES]
    corpo.append(["*n*", *(len(r.medidas.comuns(s, COMBINACOES)) for s in cenarios)])
    return pd.DataFrame(linhas, columns=COLUNAS_DO_RESUMO), tabela(["Combinação", *cenarios], corpo)


def tab1(r: Resultados) -> Feita:
    def celula(linha: dict[str, Any] | None) -> str:
        return VAZIO if linha is None else f"{_n(linha['media'])} ({_n(linha['max'] - linha['min'])})"
    y, texto_y = _matriz(r, "y", CENARIOS, celula)
    vazao, texto_vazao = _matriz(r, "vazao_de_c", ("S0", "SC1"), lambda linha: _com_faixa(linha, 0))
    dados = pd.concat([y.assign(medida="y"), vazao.assign(medida="vazao_de_c")], ignore_index=True)
    dados["amplitude"] = dados["max"] - dados["min"]
    return dados, (f"Média de y e, entre parênteses, a amplitude (máximo − mínimo).\n\n{texto_y}\n\n"
                   f"Vazão de C, em atendimentos terminados por segundo: média (mínimo–máximo).\n\n{texto_vazao}")


def tab2(r: Resultados) -> Feita:
    """A comparacao entre 30% e 50% usa so as rodadas 1 a 4 dos dois lados (REQ-N08)."""
    r14 = r.medidas.so(BATERIAS)
    com_30 = [r.config["complementares"][c]["base"] for c in COM_CB_50]
    blocos = [(r.medidas, "SC3", COMBINACOES), (r.medidas, "SC4", COMBINACOES), (r14, "SC4", com_30 + COM_CB_50)]
    linhas, por_bloco = [], []
    for medidas, cenario, combinacoes in blocos:
        pressao = medidas.resumo("pressao", cenario, combinacoes)
        amplificacao = medidas.resumo("amplificacao", cenario, combinacoes)
        por_bloco.append({p["combinacao"]: [_com_faixa(p), _com_faixa(a)] for p, a in zip(pressao, amplificacao)})
        linhas += [{c: p[c] for c in COLUNAS_DO_RESUMO[:4]}
                   | {f"{nome}_{k}": m[k] for nome, m in (("pressao", p), ("amplificacao", a))
                      for k in ("media", "min", "max")} for p, a in zip(pressao, amplificacao)]
    sc3, sc4, limiares = por_bloco
    vazia = [VAZIO, VAZIO]
    texto = "Média (mínimo–máximo).\n\n" + tabela(
        ["Combinação", "SC3: pressão", "SC3: amplificação", "SC4: pressão", "SC4: amplificação"],
        [[c, *sc3.get(c, vazia), *sc4.get(c, vazia)] for c in COMBINACOES])
    texto += "\n\nSC4 com os dois limiares do circuit breaker, só com as rodadas 1 a 4:\n\n" + tabela(
        ["Combinação", "30%: pressão", "30%: amplificação", "50%: pressão", "50%: amplificação"],
        [[a, *limiares.get(a, vazia), *limiares.get(b, vazia)] for a, b in zip(com_30, COM_CB_50)])
    return pd.DataFrame(linhas), texto


def tab3(r: Resultados) -> Feita:
    """So as rodadas 1 a 4, dos dois lados (REQ-N08)."""
    medidas = r.medidas.so(BATERIAS)
    admissoes = ["adm", "adm@60", "adm@80"]
    grupos = [("SC1", [*admissoes, *(f"{a}+blk" for a in admissoes)]),
              ("SC4", [nome for c in COM_CB_50 for nome in (r.config["complementares"][c]["base"], c)])]
    linhas = []
    for cenario, combinacoes in grupos:
        latencias = medidas.resumo("latencia_p50_ms", cenario, combinacoes)
        for y, p50 in zip(medidas.resumo("y", cenario, combinacoes), latencias):
            nome = y["combinacao"]
            linhas.append(y | {"parametro": _parametro(r, cenario, nome), "latencia_p50_ms": p50["media"],
                               "classe_do_par": _classe_do_par(r, medidas, cenario, nome)})
    dados = pd.DataFrame(linhas, columns=["cenario", "parametro", *COLUNAS_DO_RESUMO[1:], "latencia_p50_ms",
                                          "classe_do_par"])
    texto = "Só as rodadas 1 a 4. y: média (mínimo–máximo).\n\n" + tabela(
        ["Cenário", "Parâmetro", "Combinação", "n", "y", "p50 dos sucessos (ms)", "Classe do par"],
        [[li["cenario"], li["parametro"], li["combinacao"], li["n"], _com_faixa(li), _n(li["latencia_p50_ms"], 0),
          li["classe_do_par"] or VAZIO] for li in linhas])
    return dados, texto


def _parametro(r: Resultados, cenario: str, nome: str) -> str:
    if cenario == "SC1":
        _, config = configuracao.combinacao(r.config, nome)
        return f"admissão: limite {config['gateway']['admissao']['limite']}"
    linha = SC4_COM_50 if "cb@50" in nome else Linha("SC4")
    nota = linha.limiar_e_erro(r.config).removeprefix("com limiar ")
    return f"circuit breaker: limiar {linha.limiar_pct(r.config)}%, {nota}"


def _classe_do_par(r: Resultados, medidas: Medidas, cenario: str, nome: str) -> str:
    """Nas rodadas 1 a 4. Vazio se nao for um par."""
    i, _, j = nome.partition("+")
    if not j or "+" in j:
        return ""

    def conta(m: Medidas) -> Classe:
        y = m.medias("y", cenario, ["base", i, j, nome])
        return classificacao.classe(y["base"], y[i], y[j], y[nome], r.delta)

    avaliacao = avaliar(medidas, conta)
    if avaliacao.com_todas is None:
        return classificacao.NAO_CLASSIFICADO
    return str(avaliacao.com_todas) if avaliacao.estavel else (
        f"{classificacao.INCONCLUSIVO} (com todas: {avaliacao.com_todas}; {avaliacao.texto()})")


def tab4(r: Resultados) -> Feita:
    dados, texto = _matriz(r, "consultas_no_prazo", ("SA1", "SC1", "SC2"), _com_faixa)
    return dados, f"Fração das consultas com resposta no prazo: média (mínimo–máximo).\n\n{texto}"


# --- Tab. 5 ---

COLUNAS_DA_TAB5 = ["Origem", "Situação", "Recomendada", "Serve em (n de N)", "Exceção e perda", "y (mín.–máx.)",
                   "y da base", "Maior arrependimento (também da base)", "r", "Consultas", "Recuperação", "Evitar",
                   "Por quê (classe e contribuição)", "Condição de calibração", "Confiança"]


def tab5(r: Resultados) -> Feita:
    celulas = {(c["cenario"], c["combinacao"]): c for c in r.combinacoes}
    linhas = []
    for rec in r.recomendacoes:
        if rec["situacao"] == "S0":
            continue
        cenarios = ORIGENS.get(rec["situacao"], (rec["situacao"],))
        escolhida = {s: celulas.get((s, rec["recomendada"])) for s in cenarios}
        if None in escolhida.values():  # nenhuma serve, ou faltam rodadas
            linhas.append(dict.fromkeys(COLUNAS_DA_TAB5, VAZIO) | {
                "Origem": rec["origem"], "Situação": rec["situacao"], "Recomendada": rec["recomendada"]})
            continue
        base = {s: celulas[s, "base"] for s in cenarios}

        def por_cenario(textos: dict[str, str]) -> str:
            textos = {s: t for s, t in textos.items() if t}
            return next(iter(textos.values()), VAZIO) if len(cenarios) == 1 else (
                "; ".join(f"{s}: {t}" for s, t in textos.items()) or VAZIO)

        excecoes = [f"{s}: perde {_n(c['arrependimento'])}" for s, c in escolhida.items() if c["serve"] == "não"]
        linhas.append(dict(zip(COLUNAS_DA_TAB5, [
            rec["origem"], rec["situacao"], rec["recomendada"], rec["serve_em"],
            f"exceto em {'; '.join(excecoes)}" if excecoes else "nenhuma",
            por_cenario({s: f"{_n(c['y_media'])} ({_n(c['y_min'])}–{_n(c['y_max'])})" for s, c in escolhida.items()}),
            por_cenario({s: _n(c["y_media"]) for s, c in base.items()}),
            f"{_n(rec['maior_arrependimento'])} em {rec['cenario_do_maior']} "
            f"(base: {_n(rec['maior_arrependimento_base'])} em {rec['cenario_do_maior_base']})",
            por_cenario({s: _n(c["r"]) for s, c in escolhida.items()}),
            por_cenario({s: _n(c["consultas_no_prazo"]) for s, c in escolhida.items()}),
            por_cenario({s: _volta(c) for s, c in escolhida.items() if s in COM_RECUPERACAO}),
            por_cenario({s: _evitar(r, celulas, s) for s in cenarios}),
            por_cenario({s: _por_que(r, celulas, s, rec["recomendada"]) for s in cenarios}),
            _calibracao(r, rec["recomendada"], cenarios),
            rec["confianca"] + (f" ({rec['alternativas']})" if rec["alternativas"] else "")])))
    dados = pd.DataFrame(linhas, columns=COLUNAS_DA_TAB5)
    return dados, ("Cobertura conta situações testadas. Não é probabilidade.\n\n"
                   + tabela(COLUNAS_DA_TAB5, dados.values.tolist()))


def _volta(celula: dict[str, Any]) -> str:
    volta = celula["recuperacao_s"]
    return "não voltou em 120 s" if volta == "não voltou" else f"{_n(volta, 0)} s"


def _evitar(r: Resultados, celulas: dict[tuple[str, str], dict[str, Any]], cenario: str) -> str:
    """As que ficam abaixo da base por mais de delta."""
    piores = [c for c in COMBINACOES if celulas[cenario, c]["abaixo_da_base"] == "sim"]
    ressalva = _ressalva(r, cenario) if any("cb" in c.split("+") for c in piores) else ""
    return ", ".join(piores) + ressalva


def _ressalva(r: Resultados, cenario: str) -> str:
    """REQ-N14."""
    return f" [cb {Linha(cenario).limiar_e_erro(r.config)}]"


def _por_que(r: Resultados, celulas: dict[tuple[str, str], dict[str, Any]], cenario: str, recomendada: str) -> str:
    """So o que ja foi classificado: efeito sozinha, classe dos pares e contribuicao no conjunto. Nada interpretado."""
    limiar = Linha(cenario).limiar_pct(r.config)

    def do_cenario(linhas: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [li for li in linhas if li["cenario"] == cenario and li["limiar_cb_pct"] == limiar]

    tecnicas = [] if recomendada == "base" else recomendada.split("+")
    citadas = tecnicas or classificacao.TECNICAS
    partes = [f"{e['tecnica']} sozinha: {e['efeito']}" for e in do_cenario(r.efeitos) if e["tecnica"] in citadas]
    partes += [f"{p['par']}: {p['classe']}" for p in do_cenario(r.pares) if set(p["par"].split("+")) <= set(tecnicas)]
    partes += [f"{c['tecnica']} no conjunto: {c['contribuicao']}" for c in do_cenario(r.contribuicoes)
               if c["tecnica"] in tecnicas]
    texto = ", ".join(partes) + (_ressalva(r, cenario) if "cb" in citadas else "")
    if cenario == "SC1" and recomendada != "cb":  # pedido pela SPEC 9.8
        cb, base = celulas[cenario, "cb"], celulas[cenario, "base"]
        texto += (f". cb sozinho: y {_n(cb['y_media'])}; r {_n(cb['r'])} (base {_n(base['r'])}); "
                  f"consultas {_n(cb['consultas_no_prazo'])}; "
                  + (f"volta em {_volta(cb)}" if cb["recuperacao_s"] != "não voltou" else _volta(cb)))
    return texto


def _calibracao(r: Resultados, recomendada: str, cenarios: Sequence[str]) -> str:
    """Os parametros com que se mediu e, para um limite, o teto N < X.T (SPEC 7.3)."""
    b = r.config["gateway"]
    tetos = {s: _vazao_de_c(r, s) * b["timeout_resposta_ms"] / 1000 for s in cenarios}
    menor = min(tetos, key=lambda s: tetos[s])
    teto = f"tem de ser < {tetos[menor]:.0f} em {menor} (X·T)"
    condicoes = {"adm": f"adm: limite {b['admissao']['limite']}, {teto}",
                 "blk": f"blk: limite {b['bulkhead']['limite']}, {teto}",
                 "cb": f"cb: limiar {b['circuit_breaker']['limiar_pct']}%",
                 "rt": f"rt: {b['retry']['tentativas']} tentativas"}
    return "; ".join(condicoes[t] for t in recomendada.split("+") if t in condicoes) or "nenhuma técnica ligada"


def _vazao_de_c(r: Resultados, cenario: str) -> float:
    """x, ou o que sobra dele quando o cenario muda o tempo de atendimento."""
    normal_ms = r.config["adquirente"]["media_ms"]
    media_ms = r.config["cenarios"][cenario].get("c", {}).get("media_ms", normal_ms)
    return r.x if media_ms == normal_ms else r.config["adquirente"]["vagas"] / (media_ms / 1000)


def tab6(r: Resultados) -> Feita:
    colunas = {"id": "Hipótese", "hipotese": "Enunciado", "previsao": "Previsão [SIM]", "medido": "Medido", "n": "n",
               "veredito": "Veredito", "alternativas": "Ao retirar uma rodada"}
    dados = pd.DataFrame(r.hipoteses)[list(colunas)]
    linhas = [[str(v or VAZIO).replace("|", "\\|") for v in linha] for linha in dados.values.tolist()]
    texto = tabela(list(colunas.values()), linhas)
    return dados, f"A previsão vem de simulação e não é dado.\n\n{texto}"
