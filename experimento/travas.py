"""O que impede de comecar ou manda parar: terminal, confirmacao, instancia unica, pausa e Ctrl+C."""

import contextlib
import fcntl
import os
import signal
import sys
from collections.abc import Callable, Iterator
from typing import Any

from experimento import configuracao

TRAVA = configuracao.RAIZ / ".trava"
PAUSA = configuracao.RAIZ / ".pausar"


class Recusa(Exception):
    """O comando nao pode rodar agora. A mensagem diz o motivo e o que fazer."""


# --- terminal e confirmacao (REQ-X04) ---

def exigir_terminal(comando: str) -> None:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Recusa(f"./exp {comando} so roda em um terminal interativo. "
                     "Proximo passo: o autor abre o Ubuntu e digita o comando.")


def ler_do_terminal(pergunta: str) -> str:
    exigir_terminal("com confirmacao")
    return input(pergunta)


def confirmar(palavra: str, aviso: str, ler: Callable[[str], str] = ler_do_terminal) -> None:
    """Segue so se a pessoa digitar a palavra exata."""
    try:
        resposta = ler(f"{aviso}\nPara confirmar, digite {palavra}: ")
    except EOFError:
        resposta = ""
    if resposta.strip() != palavra:
        raise Recusa(f"Nada foi feito: a confirmacao e a palavra {palavra}.")


# --- instancia unica (REQ-E11) ---

@contextlib.contextmanager
def instancia_unica(comando: str) -> Iterator[None]:
    """O Linux solta a trava quando o processo acaba, mesmo com SIGKILL."""
    with TRAVA.open("a+", encoding="utf-8") as arquivo:
        try:
            fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Recusa(f"Ja esta rodando: ./exp {rodando()}. "
                         "Proximo passo: espere terminar. ./exp status mostra onde esta.") from None
        arquivo.truncate(0)
        arquivo.write(comando)
        arquivo.flush()
        yield


def rodando() -> str | None:
    """O comando que tem a trava agora."""
    if not TRAVA.exists():
        return None
    with TRAVA.open(encoding="utf-8") as arquivo:
        try:
            fcntl.flock(arquivo, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return arquivo.read()
    return None


# --- parar (REQ-E10) ---

def pedir_pausa() -> None:
    PAUSA.touch()


def pausa_pedida() -> bool:
    return PAUSA.exists()


def esquecer_pausa() -> None:
    PAUSA.unlink(missing_ok=True)


class CtrlC:
    """Usar com `with`. O primeiro Ctrl+C so anota o pedido; o segundo levanta KeyboardInterrupt."""

    def __init__(self, avisar: Callable[[str], bool] = lambda _: False) -> None:
        """avisar: o do painel. Se devolver False, o aviso vai direto para o terminal."""
        self._vezes, self._avisar = 0, avisar

    @property
    def pedido(self) -> bool:
        return self._vezes > 0

    def __enter__(self) -> "CtrlC":
        self._antes = signal.signal(signal.SIGINT, self._tratar)
        return self

    def __exit__(self, *_: object) -> None:
        signal.signal(signal.SIGINT, self._antes)

    def _tratar(self, *_: Any) -> None:
        self._vezes += 1
        if self._vezes == 1:
            self._dizer("Vou parar depois do teste atual (ate ~6 min). "
                        "Para parar ja, Ctrl+C de novo: o teste atual sera refeito.")
        elif self._vezes == 2:  # as seguintes nao interrompem a limpeza
            self._dizer("Parando agora. Espere a limpeza.")
            raise KeyboardInterrupt

    def _dizer(self, texto: str) -> None:
        if not self._avisar(texto):
            os.write(2, f"\n{texto}\n".encode())  # print pode falhar se o sinal chegar no meio de outro print
