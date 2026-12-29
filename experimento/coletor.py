"""Uso de CPU e memoria de cada conteiner e deslocamento do relogio, uma vez por segundo (SPEC 7.4, `recursos`)."""

import subprocess
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

COLUNAS = ["t_ns", "processo", "cpu_pct_da_cota", "memoria_mb", "deslocamento_ns"]
INTERVALO_S = 1
SEMPRE_NO_AR = ("gateway", "adquirente", "postgres")
GERADOR = "gerador"  # nasce depois do coletor e acaba antes dele


def deslocamento_ns() -> int:
    """Quanto o relogio de parede esta a frente do monotonico (REQ-A08, passo 1)."""
    return time.time_ns() - time.monotonic_ns()


def cpus(faixa: str) -> set[int]:
    """"0-3" -> {0, 1, 2, 3}; "8" -> {8}."""
    inicio, _, fim = faixa.partition("-")
    return set(range(int(inicio), int(fim or inicio) + 1))


def mortes_por_memoria(eventos: str) -> int:
    """O contador oom_kill do memory.events, que comeca em zero com o conteiner."""
    return int(dict(linha.split() for linha in eventos.splitlines())["oom_kill"])


def ids_dos_conteineres(projeto: str, parte: str) -> list[str]:
    """Os conteineres em execucao desta parte. Nao ha mais de um, salvo defeito."""
    return subprocess.run(
        ["docker", "ps", "-q", "--no-trunc", "--filter", f"label=com.docker.compose.project={projeto}",
         "--filter", f"label=com.docker.compose.service={parte}"],
        capture_output=True, text=True, check=True, start_new_session=True).stdout.split()


class Coletor:
    """Usar com `with`: le os cgroups em uma thread propria, do inicio ao fim do bloco."""

    def __init__(self, config: dict[str, Any], projeto: str, no_ar: Sequence[str] = SEMPRE_NO_AR) -> None:
        """no_ar: as partes que ja estao rodando e ficam ate o fim."""
        self.linhas: list[dict] = []
        self.deslocamentos: list[int] = []
        self.sem_memoria: set[str] = set()  # partes em que o Linux matou um processo por falta de memoria (VAL12)
        self._projeto, self._no_ar = projeto, no_ar
        self._nucleos = {parte: len(cpus(config["recursos"][parte]["cpus"])) for parte in (*no_ar, GERADOR)}
        self._pastas: dict[str, Path] = {}
        self._anterior: dict[str, tuple[int, int]] = {}  # t_ns e uso acumulado, em us
        self._erro: Exception | None = None
        self._fim = threading.Event()
        self._thread = threading.Thread(target=self._repetir, name="coletor", daemon=True)

    def __enter__(self) -> "Coletor":
        for parte in self._no_ar:
            if not self._achar(parte):
                raise RuntimeError(f"O conteiner {parte} nao esta no ar, ou o cgroup dele nao foi achado.")
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._fim.set()
        self._thread.join()

    def conferir(self) -> None:
        """Chamar depois do bloco: um erro na thread nao pode passar em silencio."""
        if self._erro is not None:
            raise RuntimeError("O coletor de recursos parou no meio do teste.") from self._erro

    def _achar(self, parte: str) -> bool:
        for id_ in ids_dos_conteineres(self._projeto, parte):
            pasta = Path(f"/sys/fs/cgroup/system.slice/docker-{id_}.scope")
            if pasta.exists():
                self._pastas[parte] = pasta
        return parte in self._pastas

    def _repetir(self) -> None:
        proxima = time.monotonic()
        try:
            while not self._fim.is_set():
                self._amostrar()
                proxima += INTERVALO_S
                self._fim.wait(max(0.0, proxima - time.monotonic()))
        except Exception as erro:  # guardado para conferir()
            self._erro = erro

    def _amostrar(self) -> None:
        t_ns, deslocamento = time.monotonic_ns(), deslocamento_ns()
        self.deslocamentos.append(deslocamento)
        if GERADOR not in self._pastas:
            self._achar(GERADOR)
        for parte, pasta in self._pastas.items():
            try:
                lido_ns = time.monotonic_ns()
                uso_us = int((pasta / "cpu.stat").read_text().split()[1])  # primeira linha: usage_usec N
                memoria = int((pasta / "memory.current").read_text())
                if mortes_por_memoria((pasta / "memory.events").read_text()) > 0:
                    self.sem_memoria.add(parte)
            except OSError:  # o conteiner acabou
                continue
            cpu = ""
            if parte in self._anterior:
                antes_ns, antes_us = self._anterior[parte]
                cpu = round(100_000 * (uso_us - antes_us) / (lido_ns - antes_ns) / self._nucleos[parte], 2)
            self._anterior[parte] = lido_ns, uso_us
            self.linhas.append({"t_ns": t_ns, "processo": parte, "cpu_pct_da_cota": cpu,
                                "memoria_mb": round(memoria / 1024**2, 1), "deslocamento_ns": deslocamento})
