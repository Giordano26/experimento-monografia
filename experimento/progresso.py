"""O painel do rodape: o que esta rodando, quanto falta e quanto da maquina esta em uso (REQ-X06).

So informa. Nunca mostra resultado (SPEC 11.4), e uma falha aqui nao para o teste.
"""

import contextlib
import os
import shutil
import sys
import threading
import time
from collections.abc import Iterable, Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

from experimento.coletor import cpus

INTERVALO_S = 1
LEITURA_VALE_NS = 3_000_000_000  # leitura mais velha que isso nao e "agora"
CHEIO_PCT = 85                   # so muda a cor; quem julga e VAL13
PARTES = (("gateway", "B (gateway)"), ("adquirente", "C (adquirente)"), ("gerador", "A (k6)"),
          ("postgres", "PostgreSQL"))
S = 1_000_000_000
GB = 1024**3
T = TypeVar("T")


class Painel:
    """Usar com `with`. Sem terminal, ou fora do `with`, so guarda o que lhe dizem e nada aparece."""

    def __init__(self, titulo: str = "", config: dict[str, Any] | None = None, previstos: Sequence[float] = (),
                 console: Console | None = None, conta: str = "Testes", rodape: str = "Ctrl+C para parar",
                 limite_s: float | None = None) -> None:
        """previstos: a duracao esperada de cada teste, em s, na ordem em que rodam.

        conta: o que a primeira barra conta. Se nao forem testes, os conteineres nao aparecem.
        limite_s: quando o comando para, haja ou nao o que rodar (REQ-E08).
        """
        self._titulo, self._config, self._previstos = titulo, config or {}, list(previstos)
        self._console, self._conta, self._rodape, self._limite_s = console, conta, rodape, limite_s
        self._total: int | None = None  # so de `cada`; nos testes, a conta sai de `_previstos`
        self._depois_s = 0.0
        self._na_fila = False
        self._aviso = ""
        self._comeco = time.monotonic()
        self._teste, self._comeco_do_teste = "", self._comeco
        self._feitos = self._invalidos = 0
        self._fases: list[tuple[str, int, int | None]] = []  # nome, inicio e fim em ns monotonicos
        self._recursos: Sequence[dict[str, Any]] = ()
        self._cpu_antes: tuple[int, int] | None = None
        self._disco: Any = None
        self._live: Live | None = None
        self._fim = threading.Event()
        self._thread = threading.Thread(target=self._repetir, name="painel", daemon=True)

    # --- o que o programa conta ---

    def fila(self, prontos: int, previstos: Sequence[float], depois_s: float = 0) -> None:
        """O que o disco diz agora: quantos ja acabaram e a duracao esperada de cada um que falta, o atual primeiro.

        depois_s: o que vem quando a fila acabar.
        """
        self._feitos, self._previstos, self._depois_s = prontos, list(previstos), depois_s

    def teste(self, descricao: str, na_fila: bool = True) -> None:
        """na_fila=False: a barra nao o conta."""
        self._teste, self._comeco_do_teste, self._na_fila = descricao, time.monotonic(), na_fila
        self._fases, self._recursos = [], ()

    def terminou(self, valido: bool) -> None:
        self._feitos += 1
        self._previstos = self._previstos[1:]
        self._invalidos += not valido
        self._na_fila = False

    def cada(self, nome: str, itens: Iterable[T]) -> Iterator[T]:
        """Os mesmos itens, contados na barra enquanto passam."""
        itens = list(itens)
        self.fase(nome)
        self._comeco_do_teste = time.monotonic()
        for feitos, item in enumerate(itens):
            self._feitos, self._total = feitos, len(itens)
            yield item
        self._feitos, self._total = len(itens), len(itens)

    def avisar(self, texto: str) -> bool:
        """Poe o texto no painel. False se ele nao esta na tela. So guarda: um tratador de sinal pode chamar."""
        self._aviso = texto
        return self._thread.is_alive()

    def fase(self, nome: str, dura_s: float | None = None) -> None:
        agora = time.monotonic_ns()
        self._fases = [(nome, agora, None if dura_s is None else agora + round(dura_s * S))]

    def carga(self, t0_ns: int, aquecimento_s: float, fim_s: float, volta_s: float | None, espera_s: float) -> None:
        """As fases que seguem o relogio do teste, de uma vez. volta_s: quando a falha acaba, se ha volta."""
        marcos = [("k6 subindo", None), ("aquecimento", -aquecimento_s), ("carga", 0)]
        if volta_s is not None:
            marcos.append(("carga, depois da falha", volta_s))
        marcos += [("espera das desistencias", fim_s), ("k6 terminando", fim_s + espera_s)]
        instantes = [time.monotonic_ns() if s is None else t0_ns + round(s * S) for _, s in marcos]
        self._fases = [(nome, inicio, fim) for (nome, _), inicio, fim in zip(marcos, instantes, [*instantes[1:], None])]

    def recursos(self, linhas: Sequence[dict[str, Any]]) -> None:
        """A lista que o coletor vai enchendo. O painel nao mede os conteineres: so le o fim dela."""
        self._recursos = linhas

    # --- a tela ---

    def __enter__(self) -> "Painel":
        self._comeco = self._comeco_do_teste = time.monotonic()
        with contextlib.suppress(Exception):
            console = self._console or Console()
            if console.is_terminal and not console.is_dumb_terminal:
                with contextlib.suppress(Exception):
                    self._disco = disco_do_windows(Path(self._config["backup"]["destino"]))
                self._live = Live(console=console, auto_refresh=False, transient=True, get_renderable=self._desenhar)
                self._live.start()
                self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._fim.set()
        if self._thread.is_alive():
            self._thread.join()
        if self._live is not None:
            with contextlib.suppress(Exception):
                self._live.stop()

    def _repetir(self) -> None:
        with contextlib.suppress(Exception):
            # A afinidade e de cada thread. Sem isto, o painel usaria as CPUs de A, B e C (SPEC 3.4).
            os.sched_setaffinity(0, cpus(self._config["recursos"]["orquestrador"]["cpus"]))
            while not self._fim.wait(INTERVALO_S):
                self._live.refresh()

    def _desenhar(self) -> Any:
        # `print` tambem passa por aqui, na thread do teste: nenhum erro pode sair.
        try:
            partes = Group(self._andamento(), Text(self._aviso, style="bold yellow"), self._uso())
            return Panel(partes, title=self._titulo, title_align="left", subtitle=self._rodape, subtitle_align="right",
                         border_style="cyan")
        except Exception as erro:
            return Text(f"(painel indisponivel: {type(erro).__name__})")

    def _andamento(self) -> Table:
        de_testes, agora = self._conta == "Testes", time.monotonic()
        faltam = len(self._previstos) if self._total is None else self._total - self._feitos
        total = self._feitos + faltam
        tabela = Table.grid(padding=(0, 2))
        tabela.add_column(style="bold")
        tabela.add_column(width=30)
        tabela.add_column()
        if total:
            tabela.add_row(self._conta, _barra(self._feitos, total), f"{self._feitos} de {total} prontos"
                           + (f", {self._invalidos} invalidos" if de_testes else "") + f"; faltam {faltam}")
        nome, inicio, fim = self._fase_atual()
        passou = (time.monotonic_ns() - inicio) / S
        if fim is None:
            tabela.add_row("Fase", Text(nome), f"ha {_relogio(passou)}")
        else:
            dura = (fim - inicio) / S
            tabela.add_row("Fase", _barra(min(passou, dura), dura),
                           f"{nome}: {_relogio(min(passou, dura))} de {_relogio(dura)}")
        falta = self._falta_s(agora)
        ate_o_limite = float("inf") if self._limite_s is None else self._limite_s - (agora - self._comeco)
        fim_previsto = datetime.now() + timedelta(seconds=min(falta, max(0, ate_o_limite)))
        if self._teste:
            tabela.add_row("Agora", Text(self._teste), f"neste teste ha {_relogio(agora - self._comeco_do_teste)}")
        tabela.add_row("Tempo", Text(f"{_relogio(agora - self._comeco)} desde o inicio"), "" if not falta else
                       f"faltam ~{_relogio(falta)} nesta etapa" if self._total else
                       f"faltam ~{_relogio(falta)}; para no limite, ~{fim_previsto:%H:%M}" if falta > ate_o_limite else
                       f"faltam ~{_relogio(falta)}; fim previsto ~{fim_previsto:%H:%M}")
        return tabela

    def _fase_atual(self) -> tuple[str, int, int | None]:
        agora = time.monotonic_ns()
        fases = self._fases or [("preparando", round(self._comeco_do_teste * S), None)]
        return next((f for f in reversed(fases) if f[1] <= agora), fases[0])

    def _falta_s(self, agora: float) -> float:
        if self._total:  # sem previsao: no ritmo ate aqui
            passou = agora - self._comeco_do_teste
            return passou * (self._total - self._feitos) / self._feitos if self._feitos else 0
        if not self._previstos:
            return self._depois_s
        no_atual = agora - self._comeco_do_teste if self._na_fila else 0
        return max(0, self._previstos[0] - no_atual) + sum(self._previstos[1:]) + self._depois_s

    def _uso(self) -> Table:
        tabela = Table(box=None, padding=(0, 1), header_style="bold")
        for titulo in ("Recursos", "CPU", "em uso", "sobra", "Memoria", "em uso", "sobra"):
            tabela.add_column(titulo, justify="right" if titulo in ("em uso", "sobra") else "left")
        recentes = self._leituras_recentes()
        for parte, nome in PARTES if self._conta == "Testes" else ():
            cota = self._config["recursos"][parte]
            nucleos, limite = len(cpus(cota["cpus"])), bytes_de(cota["memoria"])
            leitura = recentes.get(parte, {})
            pct, mb = leitura.get("cpu_pct_da_cota", ""), leitura.get("memoria_mb")
            tabela.add_row(nome, *_uso_de(None if pct == "" else pct * nucleos / 100, nucleos, _nucleos),
                           *_uso_de(None if mb is None else mb * 1024**2, limite, _gb))
        usados, total = self._cpu_da_maquina()
        memoria_usada, memoria_total = memoria_da_maquina(Path("/proc/meminfo").read_text())
        tabela.add_row("Maquina (WSL)", *_uso_de(usados, total, _nucleos), *_uso_de(memoria_usada, memoria_total, _gb),
                       style="bold")
        if self._disco:  # lido uma vez, ao abrir: nada le o C: durante um teste
            usado, total = self._disco.total - self._disco.free, self._disco.total
            tabela.add_row("Disco C: (no inicio)", "", "", "", *_uso_de(usado, total, _gb))
        return tabela

    def _leituras_recentes(self) -> dict[str, dict[str, Any]]:
        desde = time.monotonic_ns() - LEITURA_VALE_NS
        ultimas = self._recursos[-3 * len(PARTES):]
        return {linha["processo"]: linha for linha in ultimas if linha["t_ns"] >= desde}

    def _cpu_da_maquina(self) -> tuple[float | None, int]:
        nucleos = os.cpu_count() or 1
        antes, self._cpu_antes = self._cpu_antes, tempos_de_cpu(Path("/proc/stat").read_text())
        if antes is None or self._cpu_antes[1] <= antes[1]:
            return None, nucleos
        ocupado, total = self._cpu_antes[0] - antes[0], self._cpu_antes[1] - antes[1]
        return nucleos * ocupado / total, nucleos


def disco_do_windows(pasta: Path) -> Any:
    """O espaco do C:, onde o disco do WSL cresce. O tamanho que o WSL informa e so um teto."""
    while not pasta.exists():
        pasta = pasta.parent
    return shutil.disk_usage(pasta)


def tempos_de_cpu(stat: str) -> tuple[int, int]:
    """O tempo ocupado e o total, de todas as CPUs, desde que o Linux subiu. `stat`: o conteudo de /proc/stat."""
    campos = [int(c) for c in stat.splitlines()[0].split()[1:9]]  # os dois ultimos ja estao somados em `user`
    return sum(campos) - campos[3] - campos[4], sum(campos)  # 3 e 4: parada e a espera de disco


def memoria_da_maquina(meminfo: str) -> tuple[int, int]:
    """A memoria que nao esta disponivel e a total, em bytes."""
    kb = {linha.split(":")[0]: int(linha.split()[1]) for linha in meminfo.splitlines()}
    return (kb["MemTotal"] - kb["MemAvailable"]) * 1024, kb["MemTotal"] * 1024


def bytes_de(tamanho: str) -> int:
    """"2g" -> 2 GiB; "1536m" -> 1,5 GiB."""
    return int(tamanho[:-1]) * {"m": 1024**2, "g": GB}[tamanho[-1]]


def _uso_de(usado: float | None, total: float, formato: Any) -> tuple[Any, str, str]:
    if usado is None:
        return Text("so na carga", style="dim"), "-", "-"
    return _barra(usado, total, 12, "red" if 100 * usado >= CHEIO_PCT * total else "green"), \
        f"{formato(usado)} de {formato(total)}", formato(max(0, total - usado))


def _barra(feito: float, total: float, largura: int = 30, cor: str = "cyan") -> ProgressBar:
    return ProgressBar(total=total or 1, completed=min(feito, total), width=largura, complete_style=cor,
                       finished_style=cor)


def _nucleos(n: float) -> str:
    return f"{n:.1f}".replace(".", ",")


def _gb(b: float) -> str:
    return f"{b / GB:.1f} GB".replace(".", ",")


def _relogio(s: float) -> str:
    minutos, segundos = divmod(int(max(0, s)), 60)
    horas, minutos = divmod(minutos, 60)
    return f"{horas}h{minutos:02}" if horas else f"{minutos}:{segundos:02}"
