"""Tudo o que a analise calcula (SPEC 9.3 a 9.8), uma vez so. Figuras, tabelas e apendice leem daqui."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from analise import classificacao, hipoteses, recomendacao
from analise import medidas as leitura
from analise.medidas import Medidas
from experimento import configuracao
from experimento.campanha import Campanha, Tentativa
from experimento.progresso import Painel

Linhas = list[dict[str, Any]]


@dataclass(frozen=True)
class Resultados:
    config: dict[str, Any]
    x: float
    delta: float
    tabela: pd.DataFrame  # uma linha por teste valido
    medidas: Medidas
    efeitos: Linhas
    pares: Linhas
    contribuicoes: Linhas
    hipoteses: Linhas
    combinacoes: Linhas
    recomendacoes: Linhas

    def para_csv(self) -> dict[str, Any]:
        """O conteudo de cada CSV, pelo nome dele."""
        return {"medidas": _para_escrever(self.tabela), "efeitos": self.efeitos, "pares": self.pares,
                "contribuicoes": self.contribuicoes, "hipoteses": self.hipoteses, "combinacoes": self.combinacoes,
                "recomendacoes": self.recomendacoes}


def calcular(campanha: Campanha, lidas: Mapping[str, Sequence[Tentativa]], config: dict[str, Any],
             medir: leitura.Medir = leitura.medir_do_disco, painel: Painel | None = None) -> Resultados:
    """lidas: as tentativas de cada teste. O delta e o x sao os travados na calibracao (REQ-N01)."""
    arquivo = campanha.pasta / "calibracao.json"
    x = configuracao.x_em_uso(config, arquivo)
    delta = json.loads(arquivo.read_text(encoding="utf-8"))["delta"]
    tabela = leitura.carregar(lidas, config, medir, painel)
    medidas = Medidas(tabela)
    return Resultados(
        config, x, delta, tabela, medidas,
        efeitos=classificacao.efeitos(medidas, delta, config),
        pares=classificacao.pares(medidas, delta, config),
        contribuicoes=classificacao.contribuicoes(medidas, delta, config),
        hipoteses=hipoteses.avaliar(medidas, delta, x, config),
        combinacoes=recomendacao.combinacoes(medidas, delta),
        recomendacoes=recomendacao.recomendacoes(medidas, delta))


def _para_escrever(tabela: pd.DataFrame) -> pd.DataFrame:
    """Separa "nao voltou" de "este cenario nao tem volta"; as categorias, uma por coluna."""
    tabela = tabela.copy()
    if "categorias" in tabela:
        categorias = pd.DataFrame(tabela.pop("categorias").tolist(), index=tabela.index).fillna(0.0)
        tabela = tabela.join(categorias[sorted(categorias)])
    com_volta = tabela["cenario"].isin(recomendacao.COM_RECUPERACAO)
    volta = tabela["tempo_de_recuperacao_s"].astype(object)
    tabela["tempo_de_recuperacao_s"] = volta.mask(com_volta & volta.isna(), "não voltou")
    return tabela


def gravar_csv(arquivo: Path, linhas: Any, marca: str = "") -> Path:
    """marca: "PARCIAL" vira a primeira coluna (REQ-N12)."""
    dados = pd.DataFrame(linhas)
    if marca:
        dados.insert(0, "marca", marca)
    dados.to_csv(arquivo, index=False, float_format="%.6f", encoding="utf-8", lineterminator="\n")
    return arquivo
