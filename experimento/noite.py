"""./exp bateria: confere, pede a confirmacao, roda, para quando mandam, faz o backup e o relatorio."""

import contextlib
import subprocess
import time
from collections.abc import Callable
from http.client import HTTPException
from pathlib import Path
from typing import Any

from experimento import (backup, bateria, conferencia, configuracao, execucao, liberacao, maquina, plano, relatorio,
                         travas)
from experimento.bateria import Fim, Resultado
from experimento.campanha import Campanha
from experimento.execucao import Teste, TesteInterrompido
from experimento.liberacao import Projeto
from experimento.maquina import Item
from experimento.progresso import Painel

NADA_RODOU = (Fim.JA_TERMINADA, Fim.CEDO)
COM_REFERENCIA_FINAL = (Fim.TERMINOU, Fim.LIMITE)  # nos outros, a noite nao acabou ou ha algo a corrigir
SEM_DEFEITO = (Fim.TERMINOU, Fim.JA_TERMINADA, Fim.LIMITE, Fim.PAUSADA)
# ValueError e KeyError ficam de fora: indicam defeito de codigo, e repetir o esconderia.
FALHAS_PASSAGEIRAS = (RuntimeError, subprocess.CalledProcessError, HTTPException)
DEIXA_CONTEINERES = (Fim.NAO_RODE, Fim.INTERROMPIDA, Fim.INVALIDOS, Fim.INVARIANTE)  # os logs ajudam a achar a causa


def comando(qual: int | str, limite_horas: float | None) -> int:
    config = configuracao.carregar()
    pasta = configuracao.pasta_da_campanha(config)
    painel = Painel(f"Bateria {qual}", config, rodape="Ctrl+C: para depois do teste atual",
                    limite_s=3600 * (limite_horas or config["limites"]["bateria_horas"]))

    def executar(teste: Teste, pasta_do_teste: Path) -> None:
        x = configuracao.x_em_uso(config, pasta / liberacao.CALIBRACAO)
        try:
            execucao.executar(teste, config, x, pasta_do_teste, hash_configuracao=liberacao.liberada(pasta)["hash"],
                              painel=painel)
        except FALHAS_PASSAGEIRAS as erro:
            raise TesteInterrompido(f"{type(erro).__name__}: {erro}") from erro

    resultado = rodar(config, pasta, qual, limite_horas, lambda: liberacao.ler_projeto(config),
                      travas.ler_do_terminal, executar, lambda: execucao.derrubar(config),
                      lambda: maquina.conferir(config), painel=painel)
    return 0 if resultado.fim in SEM_DEFEITO else 1


def rodar(config: dict[str, Any], pasta: Path, qual: int | str, limite_horas: float | None,
          ler_projeto: Callable[[], Projeto], ler: Callable[[str], str], executar: Callable[[Teste, Path], Any],
          derrubar: Callable[[], None], conferir_maquina: Callable[[], list[Item]],
          medir: conferencia.Medir = conferencia.medir_do_disco, painel: Painel | None = None) -> Resultado:
    painel = painel or Painel()
    travas.esquecer_pausa()  # um pedido antigo nao vale para esta chamada

    def bloqueio() -> str | None:
        return liberacao.bloqueio(pasta, config, ler_projeto())

    if motivo := bloqueio():
        raise travas.Recusa(motivo)
    limite_horas = limite_horas or config["limites"]["bateria_horas"]
    travas.confirmar("rodar", f"Bateria {qual}, por ate {limite_horas:g} h. Nao use o computador enquanto roda.", ler)

    campanha = Campanha(pasta, config["limites"]["max_refacoes"])
    calibracao = liberacao.preparacao_concluida(pasta)
    da_noite = conferencia.Conferencia(campanha, config, qual, calibracao["referencias"], executar, medir, painel)
    comeco = time.monotonic()
    with painel, travas.CtrlC(painel.avisar) as ctrl_c:

        def parar() -> tuple[Fim, str] | None:
            """Chamada antes de cada teste."""
            if ctrl_c.pedido or travas.pausa_pedida():
                return Fim.PAUSADA, (f"A bateria {qual} pausou, como voce pediu. "
                                     f"Para continuar, rode ./exp bateria {qual}.")
            if motivo := bloqueio():
                return Fim.BLOQUEADA, motivo
            return None

        try:
            resultado = bateria.rodar(campanha, qual, plano.gerar(config), config, executar, derrubar,
                                      calibracao["duracaoS"], limite_horas * 3600, lambda: time.monotonic() - comeco,
                                      parar, lambda: da_noite.no_inicio(bloqueio, conferir_maquina, parar), painel)
        except KeyboardInterrupt:
            no_meio = "".join(f" {nome} sera refeito, e isso nao conta como tentativa."
                              for nome in campanha.em_andamento())
            resultado = Resultado(Fim.ABORTADA, f"A bateria {qual} foi abortada.{no_meio}\n"
                                                f"Para continuar, rode ./exp bateria {qual}.")
            campanha.registrar("fim", bateria=qual, motivo=resultado.fim, mensagem=resultado.mensagem)
        if resultado.fim in COM_REFERENCIA_FINAL and not (ctrl_c.pedido or travas.pausa_pedida()):
            resultado = da_noite.no_fim() or resultado
        if resultado.fim not in NADA_RODOU + DEIXA_CONTEINERES:
            painel.fase("limpeza")
            try:
                derrubar()
            except TesteInterrompido as erro:
                print(f"ATENCAO: nao consegui remover os conteineres: {erro}", flush=True)

    if resultado.fim not in NADA_RODOU:
        backup.fazer(campanha, config)
    print(f"\n{resultado.mensagem}\n./exp status mostra a situacao e o proximo passo.", flush=True)
    if resultado.fim not in NADA_RODOU:
        with contextlib.suppress(travas.Recusa):  # defeito de outra noite: esta bateria nem comecou
            print(f"Relatorio: {relatorio.gravar(campanha, config, qual, medir)}", flush=True)
    return resultado
