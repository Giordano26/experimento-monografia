"""O que rodar em seguida e quando parar (SPEC 8.5). Quem executa cada teste vem de fora."""

import contextlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from experimento import criterios
from experimento.campanha import Campanha, Situacao, Tentativa
from experimento.execucao import Teste, TesteInterrompido
from experimento.plano import BATERIAS, Planejado
from experimento.progresso import Painel

EXTRA = "extra"


class Fim(StrEnum):
    """Por que `rodar` voltou."""
    TERMINOU = "TERMINOU"
    JA_TERMINADA = "JA_TERMINADA"
    CEDO = "CEDO"                  # extra antes das quatro (REQ-E09)
    LIMITE = "LIMITE"              # REQ-E08
    INVALIDOS = "INVALIDOS"        # REQ-E13
    INVARIANTE = "INVARIANTE"      # REQ-M04
    INTERROMPIDA = "INTERROMPIDA"  # B, C, k6 ou disco falhou
    PAUSADA = "PAUSADA"            # REQ-E10
    ABORTADA = "ABORTADA"          # REQ-E10, Ctrl+C duas vezes
    NAO_RODE = "NAO_RODE"          # a conferencia do inicio da noite reprovou (SPEC 11.3)
    BLOQUEADA = "BLOQUEADA"        # REQ-X03, no meio da noite


@dataclass(frozen=True)
class Resultado:
    fim: Fim
    mensagem: str


Parar = Callable[[], tuple[Fim, str] | None]


def rodar(campanha: Campanha, qual: int | str, plano: Sequence[Planejado], config: dict[str, Any],
          executar: Callable[[Teste, Path], Any], derrubar: Callable[[], None], preparacao: Mapping[str, float],
          limite_s: float, decorrido_s: Callable[[], float], parar: Parar = lambda: None,
          conferir: Parar = lambda: None, painel: Painel | None = None) -> Resultado:
    """Comeca ou continua a bateria `qual` (1 a 4, ou "extra").

    executar: grava o teste e o manifesto na pasta dada. derrubar: remove os conteineres.
    preparacao: duracao medida de cada cenario, sem reinicio, e a de "reinicio". Pode faltar.
    decorrido_s: segundos desde a chamada do comando.
    parar: chamada antes de cada teste. Se devolver algo, a bateria acaba ali.
    conferir: chamada uma vez, antes do primeiro teste e so se houver o que rodar. Igual a `parar`.
    """
    try:
        resultado = _rodar(campanha, qual, plano, config, executar, derrubar, preparacao, limite_s, decorrido_s,
                           parar, conferir, painel or Painel())
    except (TesteInterrompido, OSError) as erro:
        no_meio = "".join(f"{nome} sera refeito, e isso nao conta como tentativa.\n"
                          for nome in campanha.em_andamento())
        resultado = Resultado(Fim.INTERROMPIDA, (
            f"A bateria {qual} parou por um erro:\n{erro}\n{no_meio}"
            f"Corrija a causa (se for disco cheio, libere espaco) e rode ./exp bateria {qual} de novo."))
    if resultado.fim not in (Fim.JA_TERMINADA, Fim.CEDO):
        with contextlib.suppress(OSError):  # com o disco cheio, a mensagem ainda tem de chegar a tela
            campanha.registrar("fim", bateria=qual, motivo=resultado.fim, mensagem=resultado.mensagem)
    return resultado


def _rodar(campanha: Campanha, qual: int | str, plano: Sequence[Planejado], config: dict[str, Any],
           executar: Callable[[Teste, Path], Any], derrubar: Callable[[], None], preparacao: Mapping[str, float],
           limite_s: float, decorrido_s: Callable[[], float], parar: Parar, conferir: Parar,
           painel: Painel) -> Resultado:
    limites = config["limites"]
    # Cada entrada e lida do disco: todas aqui, e a de cada teste de novo depois que ele roda (REQ-E02).
    lidas = {t.id: campanha.tentativas(t.id) for t in plano}
    for id_teste, tentativas in lidas.items():
        for t in tentativas:
            if t.defeito:
                print(f"ATENCAO: {id_teste}, tentativa {t.numero}, nao conta: {t.defeito}. "
                      "A pasta fica como esta, e o teste e feito de novo se for preciso.", flush=True)
    for id_teste, tentativas in lidas.items():
        for t in tentativas:
            if t.violacoes:
                return violacao(id_teste, t)
    for t in campanha.conferencias():
        if t.violacoes:
            return violacao(t.manifesto["idTeste"], t)
    if qual == EXTRA:
        chamadas = {e.get("bateria") for e in campanha.diario() if e["evento"] == "inicio"}
        if faltam := [str(b) for b in BATERIAS if b not in chamadas]:
            return Resultado(Fim.CEDO, "A bateria extra so roda depois das quatro. "
                                       f"Ainda nao foi chamada: {', '.join(faltam)}. Rode ./exp bateria {faltam[0]}.")
    testes = [t for t in plano if qual == EXTRA or t.bateria == qual]

    def fila() -> list[Planejado]:
        """A proxima passada, na ordem do plano. Na bateria normal, refacoes so depois dos pendentes (REQ-E07)."""
        pendentes = [t for t in testes if campanha.situacao(lidas[t.id]) is Situacao.PENDENTE]
        refazer = [t for t in testes if campanha.situacao(lidas[t.id]) is Situacao.REFAZER]
        if qual == EXTRA:  # REQ-E09: tudo junto
            return sorted(pendentes + refazer, key=lambda t: t.ordem)
        return pendentes or refazer

    if not fila():
        return Resultado(Fim.JA_TERMINADA, f"A bateria {qual} ja terminou. {contagem(campanha, testes, lidas)} "
                                           "Nada foi feito.")
    def limpar() -> None:
        """Guarda o que ficou pela metade e remove os conteineres (REQ-E04)."""
        recolher(campanha)
        derrubar()

    def por_na_fila(atual: Planejado | None = None, previsto: float = 0) -> None:
        """Conta ao painel quantos acabaram e quanto deve levar cada um que falta."""
        situacoes = {t: campanha.situacao(lidas[t.id]) for t in testes}
        faltam = [t for t, s in situacoes.items() if s in (Situacao.PENDENTE, Situacao.REFAZER)]
        validos = [a.manifesto for tentativas in lidas.values() for a in tentativas if a.valida]
        por_tipo = {tipo: previsto_s(validos, preparacao, config, *tipo)
                    for tipo in {(t.cenario, t.reinicia or situacoes[t] is Situacao.REFAZER) for t in faltam}}
        depois = [por_tipo[t.cenario, t.reinicia or situacoes[t] is Situacao.REFAZER] for t in faltam if t != atual]
        painel.fila(len(testes) - len(faltam), ([previsto] if atual else []) + depois, limites["reserva_final_s"])

    campanha.registrar("inicio", bateria=qual)
    por_na_fila()
    painel.fase("limpeza")
    limpar()
    if parada := conferir():
        fim, texto = parada
        return Resultado(fim, f"{texto}\n{contagem(campanha, testes, lidas)}")

    anterior: Planejado | None = None
    posicao = 0
    invalidos: list[str] = []  # os seguidos, ate agora
    while passada := fila():
        for t in passada:
            refacao = campanha.situacao(lidas[t.id]) is Situacao.REFAZER
            mesmo_b = anterior is not None and (anterior.rodada, anterior.combinacao) == (t.rodada, t.combinacao)
            quedas = 0
            while True:  # repete so se o teste cair
                if parada := parar():
                    fim, texto = parada
                    return Resultado(fim, f"{texto}\n{contagem(campanha, testes, lidas)}")
                reinicia = t.reinicia or refacao or not mesmo_b or quedas > 0
                validos = [a.manifesto for tentativas in lidas.values() for a in tentativas if a.valida]
                previsto = previsto_s(validos, preparacao, config, t.cenario, reinicia)
                if decorrido_s() + previsto + limites["reserva_final_s"] > limite_s:
                    return Resultado(Fim.LIMITE, (
                        f"A bateria {qual} parou no limite de tempo: {t.id} levaria cerca de {previsto / 60:.0f} min. "
                        f"{contagem(campanha, testes, lidas)}\nPara continuar, rode ./exp bateria {qual} de novo, ou "
                        "deixe o resto para ./exp bateria extra."))

                posicao = 1 if reinicia else posicao + 1
                numero, pasta = campanha.abrir(t.id)
                print(f"[{t.ordem}] {t.id}, tentativa {numero}...", flush=True)
                por_na_fila(t, previsto)
                painel.teste(f"{t.combinacao} em {t.cenario}" + (f", tentativa {numero}" if numero > 1 else ""))
                teste = Teste(uso=t.uso, n=t.n, combinacao=t.combinacao, cenario=t.cenario, tentativa=numero,
                              reinicia=reinicia, bateria=t.bateria, rodada=t.rodada, ordem=t.ordem,
                              posicao_na_combinacao=posicao, teste_anterior=anterior.id if anterior else None)
                try:
                    executar(teste, pasta)
                    break
                except TesteInterrompido as erro:
                    quedas += 1
                    campanha.registrar("queda", teste=t.id, vez=quedas, erro=str(erro))
                    if quedas == criterios.QUEDAS_SEGUIDAS_PARA:  # os conteineres ficam, para se lerem os logs
                        raise TesteInterrompido(f"{t.id} caiu {quedas} vezes seguidas. A ultima: {erro}") from erro
                    print(f"    CAIU: {erro}\n    Recomeco do zero e faco o mesmo teste de novo.", flush=True)
                    limpar()
            feita = campanha.concluir(t.id, numero)
            if feita.defeito:
                raise OSError(f"{t.id} mudou no disco logo depois de gravado: {feita.defeito}")
            lidas[t.id] = campanha.tentativas(t.id)
            anterior = t
            painel.terminou(feita.valida)

            if feita.violacoes:
                return violacao(t.id, feita)
            if feita.valida:
                invalidos = []
                continue
            invalidos.append(f"{t.id}: {reprovados(feita)}")
            print(f"    INVALIDO: {reprovados(feita)}", flush=True)
            if len(invalidos) == limites["invalidos_seguidos_para"]:
                return Resultado(Fim.INVALIDOS, (
                    f"A bateria {qual} parou: {len(invalidos)} testes invalidos seguidos.\n" + "\n".join(invalidos)
                    + f"\nAche a causa antes de continuar com ./exp bateria {qual}."))
    return Resultado(Fim.TERMINOU, f"A bateria {qual} terminou. {contagem(campanha, testes, lidas)}")


def recolher(campanha: Campanha) -> None:
    """Guarda em interrompidos/ o que ficou pela metade, avisa e anota (REQ-E04)."""
    for nome in campanha.recolher_interrompidos():
        print(f"{nome} foi interrompido. Os arquivos estao em interrompidos/, e o teste sera refeito.", flush=True)
        campanha.registrar("interrompido", pasta=nome)


def previsto_s(validos: Iterable[dict[str, Any]], preparacao: Mapping[str, float], config: dict[str, Any],
               cenario: str, reinicia: bool) -> float:
    """Quanto o teste deve durar (REQ-E08): a maior duracao na campanha; sem ela, a da preparacao; sem ela, a 8.1."""
    tempos, previsao = config["tempos_s"], config["previsao_s"]
    da_spec = (previsao["zeragem"] + tempos["aquecimento"] + config["cenarios"][cenario]["fases"][-1][1]
               + tempos["espera_desistencia"] + previsao["drenagem"] + previsao["exportacao"])
    validos = list(validos)
    duracoes = [sum(m["duracaoS"].values()) - m["duracaoS"]["reinicio"] for m in validos if m["cenario"] == cenario]
    previsto = max(duracoes, default=preparacao.get(cenario, da_spec))
    if reinicia:
        reinicios = [m["duracaoS"]["reinicio"] for m in validos if m["reiniciouB"]]
        previsto += max(reinicios, default=preparacao.get("reinicio", previsao["reinicio"]))
    return previsto


def violacao(id_teste: str, tentativa: Tentativa) -> Resultado:
    return Resultado(Fim.INVARIANTE, (
        f"DEFEITO DE CODIGO em {id_teste}, tentativa {tentativa.numero}: {tentativa.violacoes}.\n"
        "Nenhuma bateria roda nesta campanha enquanto isso nao for corrigido. Os arquivos estao em\n"
        f"{tentativa.pasta}"))


def reprovados(tentativa: Tentativa) -> str:
    return "; ".join(f"{nome} = {c['valor']}" for nome, c in tentativa.manifesto["validade"]["criterios"].items()
                     if not c["ok"])


def contagem(campanha: Campanha, testes: Sequence[Planejado], lidas: Mapping[str, list[Tentativa]]) -> str:
    por_situacao: dict[Situacao, list[str]] = {s: [] for s in Situacao}
    for t in testes:
        por_situacao[campanha.situacao(lidas[t.id])].append(t.id)
    texto = (f"{len(testes)} testes: {len(por_situacao[Situacao.VALIDO])} validos, "
             f"{len(por_situacao[Situacao.PENDENTE])} pendentes, {len(por_situacao[Situacao.REFAZER])} a refazer, "
             f"{len(por_situacao[Situacao.FALHOU])} falharam")
    return texto + (f" ({', '.join(por_situacao[Situacao.FALHOU])})." if por_situacao[Situacao.FALHOU] else ".")
