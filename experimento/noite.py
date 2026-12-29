"""./exp bateria: confere a liberacao, pede a confirmacao, roda, para quando mandam e faz o backup."""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from experimento import backup, bateria, configuracao, execucao, liberacao, plano, travas
from experimento.bateria import Fim, Resultado
from experimento.campanha import Campanha
from experimento.execucao import Teste, TesteInterrompido
from experimento.liberacao import Projeto

NADA_RODOU = (Fim.JA_TERMINADA, Fim.CEDO)
SEM_DEFEITO = (Fim.TERMINOU, Fim.JA_TERMINADA, Fim.LIMITE, Fim.PAUSADA)
DEIXA_CONTEINERES = (Fim.INTERROMPIDA, Fim.INVALIDOS, Fim.INVARIANTE)  # os logs ajudam a achar a causa


def comando(qual: int | str, limite_horas: float | None) -> int:
    config = configuracao.carregar()
    pasta = configuracao.pasta_da_campanha(config)

    def executar(teste: Teste, pasta_do_teste: Path) -> None:
        x = configuracao.x_em_uso(config, pasta / liberacao.CALIBRACAO)
        execucao.executar(teste, config, x, pasta_do_teste, hash_configuracao=liberacao.liberada(pasta)["hash"])

    resultado = rodar(config, pasta, qual, limite_horas, lambda: liberacao.ler_projeto(config),
                      travas.ler_do_terminal, executar, lambda: execucao.derrubar(config))
    return 0 if resultado.fim in SEM_DEFEITO else 1


def rodar(config: dict[str, Any], pasta: Path, qual: int | str, limite_horas: float | None,
          ler_projeto: Callable[[], Projeto], ler: Callable[[str], str], executar: Callable[[Teste, Path], Any],
          derrubar: Callable[[], None]) -> Resultado:
    travas.esquecer_pausa()  # um pedido antigo nao vale para esta chamada
    if motivo := liberacao.bloqueio(pasta, config, ler_projeto()):
        raise travas.Recusa(motivo)
    limite_horas = limite_horas or config["limites"]["bateria_horas"]
    travas.confirmar("rodar", f"Bateria {qual}, por ate {limite_horas:g} h. Nao use o computador enquanto roda.", ler)

    campanha = Campanha(pasta, config["limites"]["max_refacoes"])
    duracoes = liberacao.preparacao_concluida(pasta)["duracaoS"]
    comeco = time.monotonic()
    with travas.CtrlC() as ctrl_c:

        def parar() -> tuple[Fim, str] | None:
            """Chamada antes de cada teste."""
            if ctrl_c.pedido or travas.pausa_pedida():
                return Fim.PAUSADA, (f"A bateria {qual} pausou, como voce pediu. "
                                     f"Para continuar, rode ./exp bateria {qual}.")
            if motivo := liberacao.bloqueio(pasta, config, ler_projeto()):
                return Fim.BLOQUEADA, motivo
            return None

        try:
            resultado = bateria.rodar(campanha, qual, plano.gerar(config), config, executar, derrubar, duracoes,
                                      limite_horas * 3600, lambda: time.monotonic() - comeco, parar)
        except KeyboardInterrupt:
            no_meio = "".join(f" {nome} sera refeito, e isso nao conta como tentativa."
                              for nome in campanha.em_andamento())
            resultado = Resultado(Fim.ABORTADA, f"A bateria {qual} foi abortada.{no_meio}\n"
                                                f"Para continuar, rode ./exp bateria {qual}.")
            campanha.registrar("fim", bateria=qual, motivo=resultado.fim, mensagem=resultado.mensagem)
        if resultado.fim not in NADA_RODOU + DEIXA_CONTEINERES:
            try:
                derrubar()
            except TesteInterrompido as erro:
                print(f"ATENCAO: nao consegui remover os conteineres: {erro}", flush=True)

    if resultado.fim not in NADA_RODOU:
        backup.fazer(campanha, config)
    print(f"\n{resultado.mensagem}\n./exp status mostra a situacao e o proximo passo.", flush=True)
    return resultado
