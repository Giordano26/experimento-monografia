"""Que testes a preparacao faz e o que se tira deles (SPEC 11.1 e REQ-P01). So calcula, a partir do disco."""

import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from analise import metricas
from experimento import conferencia, configuracao, criterios
from experimento.campanha import Campanha, Tentativa
from experimento.execucao import Teste, TesteEmC

COMBINACOES = criterios.PREPARACAO_COMBINACOES
REPETICOES = [f"prep{i}" for i in range(1, criterios.PREPARACAO_REPETICOES + 1)]
TESTE_DA_QUEDA = Teste(uso="prep-queda", n=REPETICOES[0], combinacao="base", cenario="S0")
EVENTO_QUEDA = "queda_provocada"  # no diario da preparacao

Lidas = Mapping[str, list[Tentativa]]  # por id do teste
Medir = Callable[[Tentativa, dict[str, Any]], Mapping[str, Any]]


def campanha_da_preparacao(pasta: Path, config: dict[str, Any]) -> Campanha:
    """Pasta e diario proprios: nenhum teste daqui entra na analise (REQ-P02)."""
    return Campanha(pasta / "preparacao", config["limites"]["max_refacoes"])


# --- os testes ---

def testes_do_gerador(config: dict[str, Any]) -> list[TesteEmC]:
    """Passo 2."""
    taxa = criterios.PREPARACAO_GERADOR_MULTIPLO * config["capacidade"]["x_nominal"]
    return [TesteEmC("gerador", "gerador", ((0, criterios.PREPARACAO_GERADOR_S, taxa),),
                     config["gerador"]["consultas_por_s"], drenando=True)]


def testes_de_capacidade(config: dict[str, Any]) -> list[TesteEmC]:
    """Passo 3."""
    taxa = criterios.PREPARACAO_X_MULTIPLO * config["capacidade"]["x_nominal"]
    trechos = ((-criterios.PREPARACAO_X_AQUECIMENTO_S, 0, taxa), (0, criterios.PREPARACAO_X_S, taxa))
    return [TesteEmC(f"prep-x{i}", n, trechos, 0, drenando=False) for i, n in enumerate(REPETICOES, start=1)]


def testes_do_ensaio() -> list[Teste]:
    """Passo 4."""
    return [Teste(uso="prep", n=REPETICOES[0], combinacao=c, cenario=s)
            for c in COMBINACOES for s in configuracao.CENARIOS_DA_MATRIZ]


def testes_de_variacao(grupo: tuple[str, str]) -> list[Teste]:
    """Passo 5, um dos grupos."""
    combinacao, cenario = grupo
    return [Teste(uso=f"prep-v{i}", n=n, combinacao=combinacao, cenario=cenario)
            for i, n in enumerate(REPETICOES, start=1)]


def todos_os_testes(config: dict[str, Any]) -> list[Teste | TesteEmC]:
    return [*testes_do_gerador(config), *testes_de_capacidade(config), *testes_do_ensaio(),
            *(t for grupo in criterios.PREPARACAO_GRUPOS for t in testes_de_variacao(grupo)), TESTE_DA_QUEDA]


def obrigatorios(config: dict[str, Any]) -> list[str]:
    """Sem um valor valido de cada um destes, a preparacao fica incompleta (REQ-P05)."""
    latencia = Teste(uso="prep", n=REPETICOES[0], combinacao=conferencia.LATENCIA[0], cenario=conferencia.LATENCIA[1])
    return [t.id for t in (*testes_de_capacidade(config), latencia,
                           *(t for grupo in criterios.PREPARACAO_GRUPOS for t in testes_de_variacao(grupo)))]


def previsto_em_c_s(teste: TesteEmC, config: dict[str, Any]) -> float:
    """Quanto deve durar, para o painel. Como em 8.1, sem o que e de B."""
    tempos, previsao = config["tempos_s"], config["previsao_s"]
    return (previsao["zeragem"] + teste.trechos[-1][1] - teste.trechos[0][0] + tempos["espera_desistencia"]
            + previsao["drenagem"] + previsao["exportacao"])


# --- o que se tira deles ---

def ler(campanha: Campanha, config: dict[str, Any]) -> dict[str, list[Tentativa]]:
    return {t.id: campanha.tentativas(t.id) for t in todos_os_testes(config)}


def valida(tentativas: Iterable[Tentativa]) -> Tentativa | None:
    return next((t for t in tentativas if t.valida), None)


def faltam(lidas: Lidas, ids: Iterable[str]) -> list[str]:
    return [id_ for id_ in ids if valida(lidas[id_]) is None]


def medidas_de_x(lidas: Lidas, config: dict[str, Any]) -> list[float]:
    """Conclusoes em C por segundo, com C saturado."""
    validas = [valida(lidas[t.id]) for t in testes_de_capacidade(config)]
    return [v.manifesto["medidas"]["conclusoes_por_s"] for v in validas if v]


def x_adotado(medidas: Sequence[float]) -> int:
    return math.floor(statistics.median(medidas))


def amplitude(valores: Sequence[float]) -> float:
    return round(max(valores) - min(valores), 6)  # 6 casas: REQ-N02


def delta(amplitudes: Iterable[float], config: dict[str, Any]) -> float:
    """REQ-N01."""
    para_cima = math.ceil(round(max(amplitudes) * 100, 4)) / 100
    return max(config["metrica"]["delta_minimo"], para_cima)


def duracoes_s(lidas: Lidas) -> dict[str, float]:
    """A maior duracao de cada cenario, sem o reinicio, e a maior de `reinicio` (REQ-E08)."""
    maiores: dict[str, float] = {}
    for m in _manifestos_com_b(lidas):
        etapas = m["duracaoS"]
        do_teste = sum(etapas.values()) - etapas["reinicio"]
        maiores[m["cenario"]] = max(do_teste, maiores.get(m["cenario"], 0))
        if m["reiniciouB"]:
            maiores["reinicio"] = max(etapas["reinicio"], maiores.get("reinicio", 0))
    return {nome: round(s, 3) for nome, s in maiores.items()}


def etapas_s(lidas: Lidas) -> dict[str, dict[str, float]]:
    """Mediana e maximo das etapas que o config.yml preve."""
    valores: dict[str, list[float]] = {}
    for m in _manifestos_com_b(lidas):
        for etapa in ("reinicio", "zeragem", "drenagem", "exportacao"):
            if etapa != "reinicio" or m["reiniciouB"]:
                valores.setdefault(etapa, []).append(m["duracaoS"][etapa])
    return {etapa: {"mediana": statistics.median(v), "maximo": max(v)} for etapa, v in valores.items()}


def _manifestos_com_b(lidas: Lidas) -> list[dict[str, Any]]:
    return [t.manifesto for ts in lidas.values() for t in ts if t.valida and "duracaoS" in t.manifesto]


def medir_do_disco(tentativa: Tentativa, config: dict[str, Any]) -> dict[str, Any]:
    """As metricas da SPEC 9.2 e o maior tamanho das filas de B e de C."""
    dados = metricas.ler_teste(tentativa.pasta)
    return metricas.calcular(dados, tentativa.manifesto, config) | {
        "fila_b_max": int(dados["b_amostras"]["filaTomcat"].max()),
        "fila_c_max": int(dados["c_amostras"]["na_fila"].max())}


def calcular(lidas: Lidas, config: dict[str, Any], medir: Medir) -> dict[str, Any]:
    """O que calibracao.json guarda das medidas (REQ-P01). So com todos os obrigatorios validos."""
    def medidas(teste: Teste) -> Mapping[str, Any]:
        return medir(valida(lidas[teste.id]), config)

    grupos = {grupo: [medidas(t) for t in testes_de_variacao(grupo)] for grupo in criterios.PREPARACAO_GRUPOS}
    amplitudes = {f"{c} em {s}": amplitude([m["y"] for m in ms]) for (c, s), ms in grupos.items()}
    base_s0 = next(t for t in testes_do_ensaio() if (t.combinacao, t.cenario) == conferencia.LATENCIA)
    return {
        "amplitudes": amplitudes, "delta": delta(amplitudes.values(), config),
        "referencias": {
            "latencia_p50_ms": medidas(base_s0)["latencia_p50_ms"],
            "vazao_util": statistics.median(m["vazao_util"] for m in grupos[conferencia.VAZAO])},
        "duracaoS": duracoes_s(lidas), "etapasS": etapas_s(lidas)}
