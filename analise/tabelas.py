"""Escreve em CSV o que a analise calcula (SPEC 9.3 a 9.8). As figuras e as tabelas do texto sao da fase 14."""

import json
from pathlib import Path
from typing import Any

import pandas as pd

from analise import classificacao, hipoteses, recomendacao
from analise import medidas as leitura
from analise.medidas import Medidas
from experimento import configuracao
from experimento.campanha import Campanha


def gerar(campanha: Campanha, config: dict[str, Any], destino: Path,
          medir: leitura.Medir = leitura.medir_do_disco) -> list[Path]:
    """Um CSV por assunto. O delta e o x sao os travados na calibracao (REQ-N01)."""
    arquivo = campanha.pasta / "calibracao.json"
    x = configuracao.x_em_uso(config, arquivo)
    delta = json.loads(arquivo.read_text(encoding="utf-8"))["delta"]
    tabela = leitura.carregar(campanha, config, medir)
    medidas = Medidas(tabela)
    saidas = {
        "medidas": _para_escrever(tabela),
        "efeitos": classificacao.efeitos(medidas, delta, config),
        "pares": classificacao.pares(medidas, delta, config),
        "contribuicoes": classificacao.contribuicoes(medidas, delta, config),
        "hipoteses": hipoteses.avaliar(medidas, delta, x, config),
        "combinacoes": recomendacao.combinacoes(medidas, delta),
        "recomendacoes": recomendacao.recomendacoes(medidas, delta)}
    destino.mkdir(parents=True, exist_ok=True)
    return [_gravar(destino / f"{nome}.csv", linhas) for nome, linhas in saidas.items()]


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


def _gravar(arquivo: Path, linhas: Any) -> Path:
    pd.DataFrame(linhas).to_csv(arquivo, index=False, float_format="%.6f", encoding="utf-8", lineterminator="\n")
    return arquivo
