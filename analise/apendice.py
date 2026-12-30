"""Apendice: validade, FALHOU, refacoes, efeito de noite e de ordem (SPEC 9.9)."""

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence

import pandas as pd

from analise.calculos import Resultados
from analise.medidas import Medir, dif
from experimento import criterios, liberacao, plano
from experimento.campanha import Campanha, Situacao, Tentativa
from experimento.plano import BATERIAS, RODADA_DIVIDIDA, Planejado
from experimento.relatorio import numero, tabela

Lidas = Mapping[str, Sequence[Tentativa]]
MOMENTOS = {"ini": "início", "fim": "fim"}


def fazer(campanha: Campanha, lidas: Lidas, r: Resultados, medir: Medir) -> tuple[dict[str, pd.DataFrame], str]:
    """Os CSVs, pelo nome, e o texto."""
    testes = plano.gerar(r.config)
    celulas, invalidos = _celulas(campanha, testes, lidas), _invalidos(testes, lidas)
    noite, ordem = _noite(campanha, r, medir), _ordem(testes, r.tabela)
    falhou = [t.id for t in testes if campanha.situacao(lidas[t.id]) is Situacao.FALHOU]
    com_problema = celulas[(celulas["invalidos"] > 0) | (celulas["falhou"] > 0)]
    partes = [
        "## Configuração",
        _texto_da_configuracao(campanha, r),
        "## Validade e refações",
        f"Planejados: {len(testes)}. Válidos: {celulas['validos'].sum()}. Refeitos: {celulas['refeitos'].sum()}. "
        f"FALHOU: {len(falhou)}{' (' + ', '.join(falhou) + ')' if falhou else ''}. "
        f"Tentativas inválidas: {len(invalidos)}.",
        "Combinações e cenários com teste inválido:\n\n" + tabela(
            ["Combinação", "Cenário", "Válidos", "Refeitos", "FALHOU", "Tentativas inválidas"],
            com_problema.values.tolist()) if len(com_problema) else "Nenhum teste inválido.",
        "Critérios que reprovaram:\n\n" + tabela(["Critério", "Tentativas"], sorted(Counter(
            c for li in invalidos["criterios"] for c in li.split()).items())) if len(invalidos) else "",
        "## Efeito de noite",
        _texto_da_noite(noite, r.delta),
        "## Efeito de ordem",
        "Resíduo de y: valor − média daquela combinação e cenário. Só a matriz. "
        "O quarto é o do plano; as refações, feitas no fim da noite, estão à parte.\n\n" + tabela(
            ["Fator", "Nível", "n", "Média", "Mínimo", "Máximo"],
            [[li["fator"], li["nivel"], li["n"], *(_residuo(li[f"residuo_{k}"]) for k in ("medio", "min", "max"))]
             for li in ordem.to_dict("records")])]
    csvs = {"apendice_celulas": celulas, "apendice_invalidos": invalidos, "apendice_noite": noite,
            "apendice_ordem": ordem}
    return csvs, "\n\n".join(p for p in partes if p)


def _texto_da_configuracao(campanha: Campanha, r: Resultados) -> str:
    texto = f"x = {numero(r.x, 0)} pagamentos/s. δ = {numero(r.delta, 2)}."
    if liberada := liberacao.liberada(campanha.pasta):
        texto += f" Commit liberado: `{liberada['commit']}`. Hash da configuração: `{liberada['hash']}`."
    return texto


def _celulas(campanha: Campanha, testes: Sequence[Planejado], lidas: Lidas) -> pd.DataFrame:
    contagem: dict[tuple[str, str], Counter] = {}
    for t in testes:
        c = contagem.setdefault((t.combinacao, t.cenario), Counter())
        situacao, contam = campanha.situacao(lidas[t.id]), [a for a in lidas[t.id] if a.conta]
        c["validos"] += situacao is Situacao.VALIDO
        c["refeitos"] += len(contam) > 1
        c["falhou"] += situacao is Situacao.FALHOU
        c["invalidos"] += sum(not a.valida for a in contam)
    nomes = ("validos", "refeitos", "falhou", "invalidos")
    return pd.DataFrame([{"combinacao": k[0], "cenario": k[1]} | {n: c[n] for n in nomes}
                         for k, c in contagem.items()])


def _invalidos(testes: Sequence[Planejado], lidas: Lidas) -> pd.DataFrame:
    linhas = [{"teste": t.id, "combinacao": t.combinacao, "cenario": t.cenario, "tentativa": a.numero,
               "criterios": " ".join(n for n, c in a.manifesto["validade"]["criterios"].items() if not c["ok"])}
              for t in testes for a in lidas[t.id] if a.conta and not a.valida]
    return pd.DataFrame(linhas, columns=["teste", "combinacao", "cenario", "tentativa", "criterios"])


# --- REQ-N07 ---

def _noite(campanha: Campanha, r: Resultados, medir: Medir) -> pd.DataFrame:
    """y das referencias. Se a conferencia se repetiu na mesma bateria, vale a media dela."""
    ys: dict[tuple[str, str, str], dict[str, list[float]]] = {}
    for feita in campanha.conferencias():
        if feita.valida:
            m = feita.manifesto
            _, noite, momento = m["idTeste"].partition(".")[0].split("-")  # ref-b1-ini
            chave = (m["combinacao"], m["cenario"], momento)
            ys.setdefault(chave, {}).setdefault(noite.removeprefix("b"), []).append(medir(feita, r.config)["y"])
    noites = [*map(str, BATERIAS), "extra"]
    linhas = []
    for chave in sorted(ys, key=lambda c: (c[0], c[1], c[2] == "fim")):
        (combinacao, cenario, momento), por_noite = chave, ys[chave]
        medias = {n: statistics.fmean(v) for n, v in por_noite.items()}
        diferenca = dif(max(medias.values()), min(medias.values()))
        linhas.append({"combinacao": combinacao, "cenario": cenario, "momento": momento}
                      | {f"y_bateria_{n}": medias.get(n) for n in noites}
                      | {"diferenca": diferenca, "acima_de_delta": "sim" if diferenca > r.delta else "não"})
    return pd.DataFrame(linhas, columns=["combinacao", "cenario", "momento", *(f"y_bateria_{n}" for n in noites),
                                         "diferenca", "acima_de_delta"])


def _texto_da_noite(noite: pd.DataFrame, delta: float) -> str:
    if noite.empty:
        return "Nenhum teste de referência válido."

    def y(valor: float | None) -> str:
        return "–" if pd.isna(valor) else numero(valor, 3)

    noites = [c for c in noite if c.startswith("y_bateria_")]
    texto = "y dos testes de referência.\n\n" + tabela(
        ["Referência", *(c.removeprefix("y_").replace("_", " ") for c in noites), "Diferença entre noites"],
        [[f"{li['combinacao']} em {li['cenario']}, {MOMENTOS[li['momento']]}", *(y(li[c]) for c in noites),
          y(li["diferenca"])] for li in noite.to_dict("records")])
    acima = noite[noite["acima_de_delta"] == "sim"]
    if len(acima):
        quais = ", ".join(f"{li['combinacao']} em {li['cenario']}" for li in acima.to_dict("records"))
        return texto + f"\n\n**Diferença acima de δ ({numero(delta, 2)}): ameaça à validade.** {quais}."
    return texto + f"\n\nNenhuma diferença acima de δ ({numero(delta, 2)})."


# --- REQ-N09 ---

def _ordem(testes: Sequence[Planejado], medidas: pd.DataFrame) -> pd.DataFrame:
    quartos = _quartos(testes)
    da_matriz = medidas[medidas["teste"].isin(quartos)].copy()
    grupos = da_matriz.groupby(["combinacao", "cenario"])["y"]
    da_matriz["residuo"] = da_matriz["y"] - grupos.transform("mean")
    da_matriz = da_matriz[grupos.transform("size") >= criterios.RODADAS_MIN]
    niveis = {"quarto da noite": da_matriz["teste"].map(quartos).where(da_matriz["tentativa"] == 1, "refação"),
              "posição na combinação": da_matriz["posicao"].astype(str),
              "cenário anterior": da_matriz["anterior"]}
    linhas = [{"fator": fator, "nivel": nivel, "n": len(v), "residuo_medio": round(v.mean(), 6) + 0.0,
               "residuo_min": v.min(), "residuo_max": v.max()}
              for fator, nivel_de in niveis.items() for nivel, v in da_matriz.groupby(nivel_de)["residuo"]]
    return pd.DataFrame(linhas, columns=["fator", "nivel", "n", "residuo_medio", "residuo_min", "residuo_max"])


def _residuo(valor: float) -> str:
    return numero(round(valor, 3) + 0.0, 3)  # sem "-0,000"


def _quartos(testes: Sequence[Planejado]) -> dict[str, str]:
    """O quarto da noite de cada teste das rodadas 1 a 4, pela ordem do plano (SPEC 8.4)."""
    quartos = {}
    for b in BATERIAS:
        da_rodada = [t.id for t in testes if t.rodada == b]
        quartos |= {id_: str(1 + 4 * i // len(da_rodada)) for i, id_ in enumerate(da_rodada)}
    return quartos | {t.id: "rodada 5 (depois dos quartos)" for t in testes if t.rodada == RODADA_DIVIDIDA}
