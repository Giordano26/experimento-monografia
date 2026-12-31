"""./exp analisar: refaz figuras, tabelas e apendice a partir de campanha/ (SPEC 9.9, REQ-N10 a N12, Q01)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from analise import apendice, calculos, figuras, medidas, metricas, tabelas
from analise.calculos import Resultados
from experimento import configuracao, liberacao, plano
from experimento.campanha import Campanha, Situacao, Tentativa
from experimento.progresso import Painel
from experimento.travas import Recusa

SAIDA = configuracao.RAIZ / "saida"
AFIRMACOES = tuple(f"AF{i}" for i in range(1, 19))  # SPEC 2.1
MARCA = "PARCIAL"

MedirNoTempo = Callable[[Tentativa, dict[str, Any]], pd.DataFrame]


class SemRastro(Exception):
    """Uma saida sem afirmacao, ou uma afirmacao sem saida (REQ-Q01)."""


@dataclass(frozen=True)
class Saida:
    nome: str
    titulo: str
    afirmacoes: tuple[str, ...]
    fazer: Callable[..., Any]
    nota: str = ""


FIGURAS = (
    Saida("fig0", "Fig. 0: threads ocupadas, fila e W[c] na base", ("AF11", "AF12"), figuras.fig0,
          "Grupos de 5 s. Linha: média; faixa: mínimo a máximo. Barra: média de W[c]; pontos: rodadas."),
    Saida("fig1", "Fig. 1: y conforme a carga ofertada", ("AF1", "AF13"), figuras.fig1,
          "Rodadas 1 a 4. Linha: média; faixa: mínimo a máximo."),
    Saida("fig2", "Fig. 2: distribuição das respostas", ("AF1", "AF2", "AF4", "AF6"), figuras.fig2,
          "Média das rodadas."),
    Saida("fig3", "Fig. 3: mapa dos pares", ("AF8", "AF9", "AF10", "AF16"), figuras.fig3,
          "I: contraste médio. A linha de SC4 com limiar de 50% usa as rodadas 1 a 4."),
    Saida("fig4", "Fig. 4: sucesso no tempo em SA2 e SC1", ("AF14",), figuras.fig4,
          "Linha: média; faixa: mínimo a máximo. Tracejado: fim da falha."),
    Saida("fig5", "Fig. 5: contribuição de cada técnica no conjunto", ("AF9",), figuras.fig5,
          "Barra: média; pontos: rodadas. Em SC4, `cb` aparece com os dois limiares."),
    Saida("fig6", "Fig. 6: cobranças sem confirmação", ("AF5",), figuras.fig6, "Barra: média; pontos: rodadas."))
TABELAS = (
    Saida("tab1", "Tab. 1: y por combinação e cenário", ("AF2", "AF3", "AF6", "AF15"), tabelas.tab1),
    Saida("tab2", "Tab. 2: pressão sobre C e amplificação", ("AF10",), tabelas.tab2),
    Saida("tab3", "Tab. 3: sensibilidade", ("AF13", "AF15", "AF16"), tabelas.tab3),
    Saida("tab4", "Tab. 4: consultas no prazo", ("AF7",), tabelas.tab4),
    Saida("tab5", "Tab. 5: recomendações por origem", ("AF17", "AF18"), tabelas.tab5),
    # A SPEC diz "todas". So a citada pelo nome conta, para a conferencia de REQ-Q01 nao passar sempre.
    Saida("tab6", "Tab. 6: hipóteses", ("AF17",), tabelas.tab6, "Todas as afirmações; H11 e H12: AF17."))
SAIDAS = (*FIGURAS, *TABELAS)


def _no_tempo_do_disco(tentativa: Tentativa, config: dict[str, Any]) -> pd.DataFrame:
    dados = metricas.ler_teste(tentativa.pasta, ("a_pagamentos", "b_amostras"))
    return metricas.no_tempo(dados, tentativa.manifesto, config)


def comando(parcial: bool) -> int:
    config = configuracao.carregar()
    campanha = Campanha(configuracao.pasta_da_campanha(config), config["limites"]["max_refacoes"])
    with Painel("Analisar", config, conta="Itens") as painel:
        pasta = rodar(campanha, config, SAIDA, parcial, painel=painel)
    print(f"Pronto: figuras, tabelas e apendice em {pasta}\nProximo passo: abra figuras.md, tabelas.md e apendice.md.")
    return 0


def rodar(campanha: Campanha, config: dict[str, Any], saida: Path, parcial: bool,
          medir: medidas.Medir = medidas.medir_do_disco, medir_no_tempo: MedirNoTempo = _no_tempo_do_disco,
          painel: Painel | None = None) -> Path:
    """Devolve a pasta escrita. Uma analise parcial nunca se mistura com a final."""
    painel = painel or Painel()
    if liberacao.preparacao_concluida(campanha.pasta) is None:
        raise Recusa("Ainda nao ha o que analisar: a preparacao nao terminou.\nProximo passo: ./exp status")
    print("Lendo e conferindo os testes da campanha...", flush=True)
    lidas = {t.id: campanha.tentativas(t.id) for t in painel.cada("leitura dos testes", plano.gerar(config))}
    faltam = sum(campanha.situacao(ts) in (Situacao.PENDENTE, Situacao.REFAZER) for ts in lidas.values())
    if faltam and not parcial:
        raise Recusa(f"A campanha nao terminou: faltam {faltam} testes. Nao decida nada com resultado pela metade.\n"
                     "Proximo passo: ./exp status. Se o tempo acabou: ./exp analisar --parcial (tudo sai marcado).")
    if not any(t.valida for ts in lidas.values() for t in ts):
        raise Recusa("Ainda nao ha teste valido.\nProximo passo: ./exp status")
    conferir_afirmacoes(SAIDAS)
    mudou = liberacao.mudou_para_a_analise(campanha.pasta)
    if mudou:
        print(f"ATENCAO: mudou depois da campanha: {', '.join(mudou)}. Estes resultados nao sao os da configuracao "
              "liberada.\nProximo passo: desfaca a mudanca e rode ./exp analisar de novo.", flush=True)
    if faltam:
        campanha.registrar("analise_parcial", faltam=faltam)
    marca = MARCA if faltam else ""
    pasta = saida / ("parcial" if faltam else "analise")
    pasta.mkdir(parents=True, exist_ok=True)

    r = calculos.calcular(campanha, lidas, config, medir, painel)
    tempo = _no_tempo(lidas, config, medir_no_tempo, painel)
    print("Escrevendo figuras e tabelas...", flush=True)
    _Escritor(pasta, marca, mudou, painel).escrever(r, tempo, *apendice.fazer(campanha, lidas, r, medir))
    return pasta


def conferir_afirmacoes(saidas: Sequence[Saida]) -> None:
    mudas = [s.titulo for s in saidas if not set(s.afirmacoes) & set(AFIRMACOES)]
    if mudas:
        raise SemRastro(f"Sem afirmacao: {'; '.join(mudas)}")
    orfas = [af for af in AFIRMACOES if not any(af in s.afirmacoes for s in saidas)]
    if orfas:
        raise SemRastro(f"Sem figura nem tabela: {', '.join(orfas)}")


def _no_tempo(lidas: Mapping[str, Sequence[Tentativa]], config: dict[str, Any], medir: MedirNoTempo,
              painel: Painel) -> pd.DataFrame:
    """So os testes que as figuras 0 e 4 mostram."""
    precisa = {("base", s) for s in figuras.CENARIOS_DA_FIG0}
    precisa |= {(c, s) for c in figuras.COMBINACOES_DA_FIG4 for s in figuras.CENARIOS_DA_FIG4}
    partes = [medir(feita, config).assign(cenario=t.cenario, combinacao=t.combinacao, rodada=t.rodada)
              for t in painel.cada("medidas no tempo", plano.gerar(config)) if (t.combinacao, t.cenario) in precisa
              and (feita := medidas.valida(lidas[t.id]))]
    colunas = ["cenario", "combinacao", "rodada", "t_s", "threads", "fila", "sucesso"]
    return pd.concat(partes, ignore_index=True)[colunas] if partes else pd.DataFrame(columns=colunas)


class _Escritor:
    def __init__(self, pasta: Path, marca: str, mudou: Sequence[str], painel: Painel) -> None:
        self._pasta, self._marca, self._painel = pasta, marca, painel
        self._aviso = (f"**ATENÇÃO: mudou depois da campanha: {', '.join(mudou)}. Estes resultados não são os da "
                       "configuração liberada.**\n\n") if mudou else ""

    def escrever(self, r: Resultados, tempo: pd.DataFrame, csvs_do_apendice: dict[str, pd.DataFrame],
                 texto_do_apendice: str) -> None:
        for nome, linhas in (r.para_csv() | csvs_do_apendice).items():
            self._csv(nome, linhas)
        self._md("apendice", "Apêndice", texto_do_apendice)

        secoes = []
        for s in self._painel.cada("figuras", FIGURAS):
            figura, numeros = s.fazer(r, tempo)
            if self._marca:
                figuras.marcar(figura, self._marca)
            for tipo in ("pdf", "png"):
                figura.savefig(self._arquivo(s.nome, tipo), dpi=300,
                               metadata={"Title": s.titulo} | ({"CreationDate": None} if tipo == "pdf" else {}))
            self._csv(s.nome, numeros)
            secoes.append(f"{_cabeca(s)}\n\n![{s.titulo}]({self._arquivo(s.nome, 'png').name})")
        self._md("figuras", "Figuras", "\n\n".join(secoes))

        secoes = []
        for s in self._painel.cada("tabelas", TABELAS):
            numeros, texto = s.fazer(r)
            self._csv(s.nome, numeros)
            secoes.append(f"{_cabeca(s)}\n\n{texto}")
        self._md("tabelas", "Tabelas", "\n\n".join(secoes))

    def _arquivo(self, nome: str, tipo: str) -> Path:
        return self._pasta / f"{self._marca + '_' if self._marca else ''}{nome}.{tipo}"

    def _csv(self, nome: str, linhas: Any) -> None:
        calculos.gravar_csv(self._arquivo(nome, "csv"), linhas, self._marca)

    def _md(self, nome: str, titulo: str, texto: str) -> None:
        marca = f"{self._marca}: " if self._marca else ""
        self._arquivo(nome, "md").write_text(f"# {marca}{titulo}\n\n{self._aviso}{texto}\n", encoding="utf-8")


def _cabeca(s: Saida) -> str:
    return f"## {s.titulo}\n\nAfirmações: {', '.join(s.afirmacoes)}." + (f" {s.nota}" if s.nota else "")
