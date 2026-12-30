"""As figuras 0 a 6 (SPEC 9.9). Cada funcao devolve a figura e os numeros que ela mostra.

Nenhuma diferenca aparece so na cor: ha hachura, marcador, texto ou um painel para cada caso (REQ-N10).
"""

from collections.abc import Iterable
from typing import Any

import matplotlib
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Patch, Rectangle

from analise import classificacao
from analise.calculos import Resultados
from analise.classificacao import SC4_COM_50, Classe
from analise.recomendacao import CENARIOS, COMBINACOES
from experimento.plano import BATERIAS

matplotlib.rcParams |= {"font.size": 8, "axes.titlesize": 8, "axes.spines.top": False, "axes.spines.right": False,
                        "axes.edgecolor": "#666666", "axes.grid.axis": "y", "grid.color": "#dddddd",
                        "grid.linewidth": 0.5, "hatch.linewidth": 0.6, "axes.axisbelow": True}
AZUL, LARANJA, CINZA = "#257de0", "#f47230", "#666666"
CONJUNTO = "+".join(classificacao.TECNICAS)
CATEGORIAS = {  # nome: (cor, hachura)
    "SUCESSO": ("#257de0", ""), "SUCESSO_TARDIO": ("#f47230", "////"), "RECUSA_ADMISSAO": ("#00b894", "...."),
    "RECUSA_BULKHEAD": ("#f2a600", "\\\\\\\\"), "RECUSA_CIRCUITO": ("#ee7fac", "xxxx"),
    "FALHA_INFORMADA": ("#008a17", "----"), "DESCONHECIDO": ("#6a4ce2", "||||"), "SEM_RESPOSTA": ("#ec4647", "++++")}
NOMES = {"SUCESSO": "sucesso no prazo", "SUCESSO_TARDIO": "sucesso tardio", "RECUSA_ADMISSAO": "recusa da admissão",
         "RECUSA_BULKHEAD": "recusa do bulkhead", "RECUSA_CIRCUITO": "recusa do circuit breaker",
         "FALHA_INFORMADA": "falha informada", "DESCONHECIDO": "desconhecido", "SEM_RESPOSTA": "sem resposta"}
CENARIOS_DA_FIG0 = ("S0", "SA1", "SC1", "SC2")
CENARIOS_DA_FIG4 = ("SA2", "SC1")
COMBINACOES_DA_FIG4 = ("base", "adm", "blk", "cb", CONJUNTO)

Feita = tuple[Figure, pd.DataFrame]


def nova(linhas: int, colunas: int, tamanho: tuple[float, float], **opcoes: Any) -> tuple[Figure, np.ndarray]:
    figura = Figure(figsize=tamanho, layout="constrained")
    eixos = figura.subplots(linhas, colunas, squeeze=False, **opcoes)
    for eixo in eixos.flat:
        for escala in (eixo.xaxis, eixo.yaxis):
            escala.set_major_formatter(lambda valor, _: f"{valor:g}".replace(".", ","))
    return figura, eixos


def marcar(figura: Figure, marca: str) -> None:
    """Escreve a marca atravessada na figura (REQ-N12)."""
    figura.text(0.5, 0.5, marca, fontsize=48, color="#000000", alpha=0.18, rotation=30, ha="center", va="center")


def _sem_dados(eixo: Axes) -> None:
    eixo.text(0.5, 0.5, "menos de 3 rodadas", transform=eixo.transAxes, ha="center", va="center", color=CINZA)


def _pontos(eixo: Axes, x: float, valores: Iterable[float], deitado: bool = False) -> None:
    """As repeticoes, uma a uma (REQ-N04). Vazadas, para se ver quando coincidem."""
    valores = list(valores)
    onde = x + np.linspace(-0.18, 0.18, len(valores))
    a, b = (valores, onde) if deitado else (onde, valores)
    eixo.plot(a, b, "o", markersize=3, markerfacecolor="white", markeredgecolor="black", markeredgewidth=0.6,
              clip_on=False, zorder=3)


def _faixa_no_tempo(tempo: pd.DataFrame, coluna: str) -> pd.DataFrame:
    grupos = tempo.groupby(["cenario", "combinacao", "t_s"], sort=False)[coluna]
    return grupos.agg(n="count", media="mean", min="min", max="max").reset_index()


def _desenhar_no_tempo(eixo: Axes, faixa: pd.DataFrame) -> None:
    eixo.fill_between(faixa["t_s"], faixa["min"], faixa["max"], color=AZUL, alpha=0.25, linewidth=0)
    eixo.plot(faixa["t_s"], faixa["media"], color=AZUL, linewidth=1.5)


def fig0(r: Resultados, tempo: pd.DataFrame) -> Feita:
    figura, eixos = nova(4, 3, (6.3, 6.6), width_ratios=[3, 3, 1.5], sharex="col", sharey="col")
    da_base = tempo[(tempo["combinacao"] == "base") & tempo["cenario"].isin(CENARIOS_DA_FIG0)]
    numeros = []
    threads_max = r.config["gateway"]["threads_max"]
    for i, cenario in enumerate(CENARIOS_DA_FIG0):
        no_tempo, na_fila, em_c = eixos[i]
        w = r.medidas.resumo("w_c_ms", cenario, ["base"])
        for eixo, coluna, nome in ((no_tempo, "threads", "threads ocupadas"), (na_fila, "fila", "fila")):
            faixa = _faixa_no_tempo(da_base[da_base["cenario"] == cenario], coluna)
            if faixa.empty:
                _sem_dados(eixo)
            else:
                _desenhar_no_tempo(eixo, faixa)
            eixo.set_title(f"{cenario}: {nome}", loc="left")
            numeros.append(faixa.assign(medida=coluna))
        no_tempo.axhline(threads_max, color=CINZA, linewidth=0.8, linestyle="--")
        if w:
            em_c.bar(0, w[0]["media"], width=0.6, color="#cfe0f7", edgecolor=AZUL)
            _pontos(em_c, 0, r.medidas.valores("w_c_ms", cenario, ["base"])["base"])
            numeros.append(pd.DataFrame(w).assign(medida="w_c_ms"))
        em_c.set_title(f"{cenario}: W[c] (ms)", loc="left")
        em_c.set_xticks([])
        em_c.set_xlim(-0.6, 0.6)
    for eixo in eixos.flat:
        eixo.grid(axis="y")
        eixo.set_ylim(bottom=0)
    eixos[0, 0].annotate(f"limite: {threads_max}", (1, threads_max), xycoords=("axes fraction", "data"),
                         xytext=(0, -2), textcoords="offset points", ha="right", va="top", fontsize=7, color=CINZA)
    for eixo in eixos[-1, :2]:
        eixo.set_xlabel("segundos desde o início da medição")
    colunas = ["cenario", "medida", "t_s", "n", "media", "min", "max"]
    return figura, pd.concat(numeros, ignore_index=True).reindex(columns=colunas)


def fig1(r: Resultados, _: pd.DataFrame) -> Feita:
    """So as rodadas 1 a 4: os pontos da curva sao complementares (REQ-N08)."""
    figura, eixos = nova(1, 1, (6.3, 3.6))
    eixo, linhas = eixos[0, 0], []
    medidas = r.medidas.so(BATERIAS)
    for cenario in ("S0", "SA1", *(c for c in r.config["cenarios"] if c.startswith("L"))):
        carga = r.config["cenarios"][cenario]["fases"][0][2]
        sufixo = "@curva" if cenario.startswith("L") else ""
        for linha in medidas.resumo("y", cenario, ["base" + sufixo, CONJUNTO + sufixo]):
            linhas.append(linha | {"combinacao": linha["combinacao"].removesuffix("@curva"), "carga": carga,
                                   "ideal": min(1, 1 / carga)})
    colunas = ["combinacao", "carga", "cenario", "n", "media", "min", "max", "ideal"]
    curva = pd.DataFrame(linhas, columns=colunas).sort_values(["combinacao", "carga"], kind="stable")
    cargas = np.linspace(0.5, 2.0, 151)
    eixo.plot(cargas, np.minimum(1, 1 / cargas), color=CINZA, linestyle="--", linewidth=1,
              label="ideal: só o excedente se perde")
    for combinacao, nome, cor, marcador, traco in (("base", "base", LARANJA, "s", "-"),
                                                   (CONJUNTO, "conjunto", AZUL, "o", "-.")):
        dela = curva[curva["combinacao"] == combinacao]
        if dela.empty:
            continue
        eixo.fill_between(dela["carga"], dela["min"], dela["max"], color=cor, alpha=0.25, linewidth=0)
        eixo.plot(dela["carga"], dela["media"], color=cor, linestyle=traco, marker=marcador,
                  markersize=8 if marcador == "s" else 5,  # o maior fica por baixo, e se veem os dois
                  markeredgecolor="white", linewidth=1.5, label=nome)
    if curva.empty:
        _sem_dados(eixo)
    eixo.set_xlabel("carga ofertada (múltiplo de x)")
    eixo.set_ylabel("y: fração com sucesso no prazo")
    eixo.set_ylim(0, 1.05)
    eixo.grid(axis="y")
    eixo.legend(frameon=False, loc="lower left")
    return figura, curva


def fig2(r: Resultados, _: pd.DataFrame) -> Feita:
    figura, eixos = nova(4, 2, (6.3, 9.2), sharex=True, sharey=True)
    linhas = []
    por_teste = r.tabela[["cenario", "combinacao", "rodada"]].join(
        pd.DataFrame(r.tabela["categorias"].tolist(), index=r.tabela.index).reindex(columns=list(CATEGORIAS)).fillna(0))
    for eixo, cenario in zip(eixos.flat, CENARIOS):
        eixo.set_title(cenario, loc="left")
        rodadas = [linha["rodadas"] for linha in r.medidas.resumo("y", cenario, COMBINACOES)][:1]
        if not rodadas:
            _sem_dados(eixo)
            continue
        usadas = [int(n) for n in rodadas[0].split()]
        do_cenario = por_teste[(por_teste["cenario"] == cenario) & por_teste["rodada"].isin(usadas)]
        medias = do_cenario.groupby("combinacao")[list(CATEGORIAS)].mean().loc[COMBINACOES]
        esquerda = np.zeros(len(medias))
        for categoria, (cor, hachura) in CATEGORIAS.items():
            eixo.barh(range(len(medias)), medias[categoria], left=esquerda, height=0.78, color=cor, hatch=hachura,
                      edgecolor="white", linewidth=0.4)
            esquerda += medias[categoria].to_numpy()
        for combinacao, valores in medias.iterrows():
            linhas.append({"cenario": cenario, "combinacao": combinacao, "n": len(usadas)} | valores.to_dict())
    for eixo in eixos.flat:
        eixo.tick_params(axis="y", labelsize=6.5)
    eixos[0, 0].set_yticks(range(len(COMBINACOES)), COMBINACOES)
    eixos[0, 0].set_ylim(len(COMBINACOES) - 0.5, -0.5)
    eixos[0, 0].set_xlim(0, 1)
    for eixo in (eixos[3, 0], eixos[2, 1]):
        eixo.set_xlabel("fração dos pagamentos ofertados")
        eixo.tick_params(labelbottom=True)
    legenda = eixos[3, 1]
    legenda.axis("off")
    legenda.legend(handles=[Patch(facecolor=cor, hatch=hachura, edgecolor="white", label=NOMES[c])
                            for c, (cor, hachura) in CATEGORIAS.items()],
                   loc="center", frameon=False, handlelength=3, handleheight=1.6)
    return figura, pd.DataFrame(linhas, columns=["cenario", "combinacao", "n", *CATEGORIAS])


TONS = {Classe.COMPLEMENTARES: ("#bcd6f6", ""), Classe.CONFLITO: ("#fbd3bf", "//"), Classe.PREJUIZO: ("#fbd3bf", "//"),
        Classe.REDUNDANTES: ("#e4e4e4", ""), Classe.DOMINANCIA: ("#e4e4e4", ""), Classe.COMPENSACAO: ("#e4e4e4", "")}


def fig3(r: Resultados, _: pd.DataFrame) -> Feita:
    """SC4 aparece duas vezes, com o mesmo destaque: limiar de 30% e de 50%."""
    pares = pd.DataFrame(r.pares)
    linhas = list(dict.fromkeys(zip(pares["cenario"], pares["limiar_cb_pct"], pares["limiar_e_erro"])))
    colunas = list(dict.fromkeys(pares["par"]))
    figura, eixos = nova(1, 1, (6.3, 5.2))
    eixo = eixos[0, 0]
    for p in r.pares:
        i = linhas.index((p["cenario"], p["limiar_cb_pct"], p["limiar_e_erro"]))
        j = colunas.index(p["par"])
        inconclusivo = p["classe"] == classificacao.INCONCLUSIVO
        cor, hachura = TONS.get(p["classe"], ("white", ""))
        eixo.add_patch(Rectangle((j, i), 1, 1, facecolor=cor, hatch=hachura, edgecolor="white", linewidth=2))
        eixo.text(j + 0.5, i + (0.2 if inconclusivo else 0.36), p["classe"], ha="center", va="center", fontsize=6.3,
                  bbox={"facecolor": cor, "edgecolor": "none", "pad": 0.8})
        if p["contraste_media"] is not None:
            detalhe = f"I = {_n(p['contraste_media'])}"
            if inconclusivo:
                detalhe = f"com todas:\n{p['classe_com_todas']}\n{detalhe}"
            eixo.text(j + 0.5, i + (0.64 if inconclusivo else 0.7), detalhe, ha="center", va="center", fontsize=6,
                      bbox={"facecolor": cor, "edgecolor": "none", "pad": 0.8})
    rotulos = [cenario if cenario != "SC4" else f"SC4, limiar {limiar}%\n({nota.removeprefix('com limiar ')})"
               for cenario, limiar, nota in linhas]
    eixo.set_yticks(np.arange(len(linhas)) + 0.5, rotulos)
    eixo.set_xticks(np.arange(len(colunas)) + 0.5, colunas)
    eixo.set_xlim(0, len(colunas))
    eixo.set_ylim(len(linhas), 0)
    eixo.xaxis.tick_top()
    eixo.tick_params(length=0)
    eixo.spines[:].set_visible(False)
    figura.legend(handles=[Patch(facecolor="#bcd6f6", label="juntas rendem mais"),
                           Patch(facecolor="#e4e4e4", label="o par vale o que vale uma delas"),
                           Patch(facecolor="#fbd3bf", hatch="//", edgecolor="white", label="perda"),
                           Patch(facecolor="white", edgecolor=CINZA, label="sem efeito ou sem conclusão")],
                  loc="outside lower center", ncols=4, frameon=False, fontsize=7)
    return figura, pares


def fig4(r: Resultados, tempo: pd.DataFrame) -> Feita:
    """Um painel por combinacao: varias curvas coincidem e se esconderiam umas atras das outras."""
    figura, eixos = nova(len(COMBINACOES_DA_FIG4), 2, (6.3, 7.2), sharex="col", sharey=True)
    numeros = []
    for j, cenario in enumerate(CENARIOS_DA_FIG4):
        fim_da_falha = r.config["cenarios"][cenario]["recuperacao_de"]
        rodadas = r.medidas.comuns(cenario, COMBINACOES_DA_FIG4)
        do_cenario = tempo[(tempo["cenario"] == cenario) & tempo["rodada"].isin(rodadas)]
        for i, combinacao in enumerate(COMBINACOES_DA_FIG4):
            eixo = eixos[i, j]
            faixa = _faixa_no_tempo(do_cenario[do_cenario["combinacao"] == combinacao], "sucesso")
            if faixa.empty:
                _sem_dados(eixo)
            else:
                _desenhar_no_tempo(eixo, faixa)
            eixo.axvline(fim_da_falha, color=CINZA, linewidth=0.8, linestyle="--")
            eixo.set_title(f"{cenario}: {'conjunto' if combinacao == CONJUNTO else combinacao}", loc="left")
            eixo.set_ylim(0, 1.05)
            eixo.grid(axis="y")
            numeros.append(faixa)
        eixos[0, j].annotate("fim da falha", (fim_da_falha, 1), xycoords=("data", "axes fraction"), xytext=(2, 1),
                             textcoords="offset points", fontsize=7, color=CINZA)
        eixos[-1, j].set_xlabel("segundos desde o início da falha")
    figura.supylabel("fração com sucesso no prazo, em grupos de 5 s", fontsize=8)
    return figura, pd.concat(numeros, ignore_index=True)


def fig5(r: Resultados, _: pd.DataFrame) -> Feita:
    figura, eixos = nova(2, 2, (6.3, 5.0), sharey=True)
    contribuicoes = pd.DataFrame(r.contribuicoes)
    for eixo, tecnica in zip(eixos.flat, classificacao.TECNICAS):
        dela = [c for c in r.contribuicoes if c["tecnica"] == tecnica]
        rotulos = [c["cenario"] if c["cenario"] != "SC4" or tecnica != "cb" else f"SC4\n{c['limiar_cb_pct']}%"
                   for c in dela]
        for i, c in enumerate(dela):
            if c["c_media"] is None:
                eixo.text(i, 0, "n < 3", ha="center", va="center", fontsize=6, color=CINZA)
                continue
            linha = SC4_COM_50 if c["limiar_cb_pct"] == SC4_COM_50.limiar_pct(r.config) else \
                classificacao.Linha(c["cenario"])
            nomes = [linha.nome(*classificacao.TECNICAS), c["combinacao_sem"]]
            com, sem = linha.rodadas(r.medidas).valores("y", c["cenario"], nomes).values()
            eixo.bar(i, c["c_media"], width=0.6, color="#cfe0f7", edgecolor=AZUL, linewidth=0.8)
            _pontos(eixo, i, [a - b for a, b in zip(com, sem)])
        eixo.axhspan(-r.delta, r.delta, color="#eeeeee", zorder=0)
        eixo.axhline(0, color=CINZA, linewidth=0.8)
        eixo.set_xticks(range(len(dela)), rotulos, fontsize=7)
        eixo.set_title(tecnica + (" (SC4: com limiar abaixo\ne acima da taxa de erro)" if tecnica == "cb" else ""),
                       loc="left")
        eixo.grid(axis="y")
    figura.supylabel("contribuição no conjunto (diferença de y); faixa cinza: ±δ", fontsize=8)
    return figura, contribuicoes


def fig6(r: Resultados, _: pd.DataFrame) -> Feita:
    figura, eixos = nova(1, 3, (6.3, 3.8), sharex=True, sharey=True)
    linhas = []
    for eixo, cenario in zip(eixos.flat, ("SA1", "SA2", "SC1")):
        eixo.set_title(cenario, loc="left")
        eixo.grid(axis="x")
        resumo = r.medidas.resumo("r", cenario, COMBINACOES)
        linhas += resumo
        if not resumo:
            _sem_dados(eixo)
            continue
        valores = r.medidas.valores("r", cenario, COMBINACOES)
        for i, linha in enumerate(resumo):
            eixo.barh(i, linha["media"], height=0.7, color="#cfe0f7", edgecolor=AZUL, linewidth=0.8)
            _pontos(eixo, i, valores[linha["combinacao"]], deitado=True)
    eixos[0, 0].set_yticks(range(len(COMBINACOES)), COMBINACOES, fontsize=7)
    eixos[0, 0].set_ylim(len(COMBINACOES) - 0.5, -0.5)
    eixos[0, 0].set_xlim(0, 1)
    eixos[0, 1].set_xlabel("r: fração dos pagamentos com cobrança sem confirmação")
    return figura, pd.DataFrame(linhas, columns=["cenario", "combinacao", "n", "rodadas", "media", "min", "max"])


def _n(valor: float) -> str:
    return f"{valor + 0.0:+.2f}".replace(".", ",").replace("+0,00", "0,00").replace("-0,00", "0,00")
