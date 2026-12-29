"""Le o estado do computador e diz se da para medir nele (SPEC 11.3, passo 1). Nao mede nada do experimento."""

import json
import os
import platform
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from experimento import configuracao, criterios
from experimento.coletor import cpus

SCRIPTS = configuracao.RAIZ / "scripts"
TEMPORIZADORES = ("apt-daily.timer", "apt-daily-upgrade.timer")
SUSPENSAO = {"suspensao": "STANDBYIDLE", "hibernacao": "HIBERNATEIDLE"}  # apelidos do powercfg
AMOSTRA_S = 10  # a mesma de scripts/windows.ps1
LIMITE_LEITURA_S = 90
GB_EM_KB = 1024**2


@dataclass(frozen=True)
class Item:
    nome: str
    valor: str
    esperado: str
    ok: bool
    o_que_fazer: str = ""


@dataclass(frozen=True)
class Amostra:
    """O WSL durante AMOSTRA_S segundos."""
    cpu_ociosa_pct: float
    erro_do_ritmo: float  # quanto o relogio monotonico anda diferente do contador da CPU. 0 e o certo
    salto_ms: float       # quanto o relogio de parede andou a mais ou a menos que o monotonico


class Leituras:
    """O que se le do computador, sem julgar. Qualquer erro sobe."""

    def windows(self) -> dict[str, Any]:
        """tomada, reinicioPendente, memoriaLivreKb e cpuOciosaPct."""
        texto = (SCRIPTS / "windows.ps1").read_text(encoding="utf-8")
        return json.loads(_saida(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", texto]))

    def suspende_em_s(self, qual: str) -> int:
        """Segundos ate suspender ou hibernar, na tomada. 0: nunca."""
        return segundos_na_tomada(_saida(["powercfg.exe", "/query", "SCHEME_CURRENT", "SUB_SLEEP", SUSPENSAO[qual]]))

    def temporizador(self, nome: str) -> dict[str, str]:
        """ActiveState e UnitFileState."""
        linhas = _saida(["systemctl", "show", "-p", "ActiveState,UnitFileState", nome]).split()
        return dict(linha.split("=", 1) for linha in linhas)

    def disco_livre_gb(self, pasta: Path) -> float:
        while not pasta.exists():
            pasta = pasta.parent
        return shutil.disk_usage(pasta).free / 1024**3

    def memoria_do_wsl_kb(self) -> dict[str, int]:
        linhas = Path("/proc/meminfo").read_text().splitlines()
        return {nome: int(valor.split()[0]) for nome, valor in (linha.split(":") for linha in linhas)}

    def cpus_do_wsl(self) -> int:
        return len(os.sched_getaffinity(0))

    def sysctl(self, nome: str) -> str:
        return " ".join(Path("/proc/sys", *nome.split(".")).read_text().split())

    def acerto_de_hora(self) -> str:
        return _saida(["timedatectl", "show", "-p", "NTP", "--value"]).strip()

    def conteineres(self) -> list[str]:
        return _saida(["docker", "ps", "--format", "{{.Names}}"]).split()

    def amostra(self) -> Amostra:
        cpu_antes, relogios_antes = _tempos_de_cpu(), _relogios()
        time.sleep(AMOSTRA_S)
        cpu, relogios = _tempos_de_cpu(), _relogios()
        ociosa, total = (depois - antes for depois, antes in zip(cpu, cpu_antes))
        monotonico, contador, parede = (depois - antes for depois, antes in zip(relogios, relogios_antes))
        return Amostra(100 * ociosa / total, monotonico / contador - 1, (parede - monotonico) / 1e6)


def segundos_na_tomada(texto: str) -> int:
    """O powercfg fala a lingua do Windows. Os dois ultimos numeros sao sempre o da tomada e o da bateria."""
    return int(re.findall(r"0x([0-9a-fA-F]{8})\b", texto)[-2], 16)


def ajustes_pedidos() -> dict[str, str]:
    """Os ajustes de REQ-I05, do arquivo que o autor copia para /etc/sysctl.d/."""
    linhas = (SCRIPTS / "99-experimento.conf").read_text(encoding="utf-8").splitlines()
    pares = (linha.split("=") for linha in linhas if linha.strip() and not linha.startswith("#"))
    return {nome.strip(): " ".join(valor.split()) for nome, valor in pares}


def conferir(config: dict[str, Any], ler: Leituras | None = None) -> list[Item]:
    """Todos os itens, mesmo que os primeiros falhem. O que nao puder ser lido conta como falha."""
    ler = ler or Leituras()
    limites = config["conferencia"]
    windows, amostra = _uma_vez(ler.windows), _uma_vez(ler.amostra)
    itens: list[Item] = []

    def item(nome: str, esperado: str, medir: Callable[[], tuple[bool, str]], conserto: str, a_mao: str) -> None:
        try:
            ok, valor = medir()
        except Exception as erro:  # qualquer que seja, o item nao foi lido
            motivo = " ".join(str(erro).split())[:200] or type(erro).__name__
            itens.append(Item(nome, f"nao consegui ler ({motivo})", esperado, False,
                              f"Confira a mao: {a_mao} O programa so segue quando conseguir ler."))
        else:
            itens.append(Item(nome, valor, esperado, ok, "" if ok else conserto))

    def tomada() -> tuple[bool, str]:
        lido = windows()["tomada"]
        if lido not in ("Online", "Offline"):
            raise ValueError(f"o Windows respondeu {lido}")
        return lido == "Online", "na tomada" if lido == "Online" else "na bateria"

    item("Energia", "na tomada", tomada, "Ligue o computador na tomada.",
         "o icone de energia do Windows mostra se esta na tomada.")

    for nome, comando in (("suspensao", "standby"), ("hibernacao", "hibernate")):
        def suspende(nome: str = nome) -> tuple[bool, str]:
            segundos = ler.suspende_em_s(nome)
            return segundos == 0, "nunca" if segundos == 0 else f"depois de {segundos / 60:g} min"
        item(f"Windows: {nome} na tomada", "nunca", suspende,
             f"No PowerShell como administrador: powercfg /change {comando}-timeout-ac 0",
             f"no PowerShell, powercfg /query SCHEME_CURRENT SUB_SLEEP {SUSPENSAO[nome]}; "
             "o penultimo numero tem de ser 0x00000000.")

    def reinicio() -> tuple[bool, str]:
        pendente = windows()["reinicioPendente"]
        return pendente is False, "pendente" if pendente else "nenhum"
    item("Windows: reinicio pendente", "nenhum", reinicio, "Reinicie o Windows e espere 5 min.",
         "Configuracoes, Windows Update. Se houver reinicio pendente, reinicie.")

    minimo_gb = limites["windows_memoria_livre_gb"]
    def memoria_do_windows() -> tuple[bool, str]:
        livre = windows()["memoriaLivreKb"] / GB_EM_KB
        return livre >= minimo_gb, f"{livre:.1f} GB"
    item("Windows: memoria livre", f"pelo menos {minimo_gb} GB", memoria_do_windows,
         "Feche jogos, navegador e outros programas.", "Gerenciador de Tarefas, Desempenho, Memoria, Disponivel.")

    ociosa_min = limites["cpu_ocioso_min_pct"]
    for nome, cpu in (("Windows", lambda: windows()["cpuOciosaPct"]), ("WSL", lambda: amostra().cpu_ociosa_pct)):
        def ociosa(cpu: Callable[[], float] = cpu) -> tuple[bool, str]:
            return cpu() >= ociosa_min, f"{cpu():.0f}%"
        item(f"{nome}: CPU ociosa", f"pelo menos {ociosa_min}%", ociosa,
             "Feche o que estiver rodando e espere alguns minutos.",
             "Gerenciador de Tarefas, Desempenho, CPU." if nome == "Windows" else "no Ubuntu, top; veja o valor de id.")

    nucleos = max(max(cpus(parte["cpus"])) for parte in config["recursos"].values()) + 1
    def cpus_do_wsl() -> tuple[bool, str]:
        lido = ler.cpus_do_wsl()
        return lido >= nucleos, str(lido)
    wslconfig = "Confira o .wslconfig (COMECE_AQUI.md, 1.1) e rode wsl --shutdown no PowerShell."
    item("WSL: CPUs", f"pelo menos {nucleos}", cpus_do_wsl, wslconfig, "no Ubuntu, nproc.")

    soma_mb = sum(configuracao.em_mb(parte["memoria"]) for parte in config["recursos"].values() if "memoria" in parte)
    def memoria_do_wsl() -> tuple[bool, str]:
        disponivel = ler.memoria_do_wsl_kb()["MemAvailable"] / 1024
        return disponivel >= soma_mb, f"{disponivel:.0f} MB"
    item("WSL: memoria disponivel", f"pelo menos {soma_mb:.0f} MB (soma dos conteineres)", memoria_do_wsl,
         f"Feche o que estiver aberto no Ubuntu. {wslconfig}", "no Ubuntu, free -m, coluna available.")

    def swap() -> tuple[bool, str]:
        total = ler.memoria_do_wsl_kb()["SwapTotal"]
        return total == 0, f"{total / 1024:.0f} MB"
    item("WSL: swap", "0 MB", swap, wslconfig, "no Ubuntu, free -m, linha Swap.")

    disco_gb = limites["disco_livre_gb"]
    for nome, pasta in (("dos dados", configuracao.CAMPANHAS), ("do backup", Path(config["backup"]["destino"]))):
        def disco(pasta: Path = pasta) -> tuple[bool, str]:
            livre = ler.disco_livre_gb(pasta)
            return livre >= disco_gb, f"{livre:.0f} GB"
        item(f"Disco {nome}: espaco livre", f"pelo menos {disco_gb} GB", disco,
             "Libere espaco no C:. Nao apague a pasta campanha.", f"no Ubuntu, df -h, no disco de {pasta}.")

    for nome in TEMPORIZADORES:
        def temporizador(nome: str = nome) -> tuple[bool, str]:
            lido = ler.temporizador(nome)
            parado = lido["ActiveState"] == "inactive" and lido["UnitFileState"] in ("disabled", "masked")
            return parado, "desligado" if parado else f"{lido['ActiveState']}, {lido['UnitFileState']}"
        item(f"Ubuntu: {nome}", "desligado", temporizador,
             f"No Ubuntu: sudo systemctl disable --now {' '.join(TEMPORIZADORES)}",
             f"no Ubuntu, systemctl status {nome}.")

    for nome, pedido in ajustes_pedidos().items():
        def ajuste(nome: str = nome, pedido: str = pedido) -> tuple[bool, str]:
            lido = ler.sysctl(nome)
            return lido == pedido, lido
        item(nome, pedido, ajuste,
             "No Ubuntu, na pasta do projeto: sudo cp scripts/99-experimento.conf /etc/sysctl.d/ && "
             "sudo sysctl --system", f"no Ubuntu, sysctl {nome}.")

    def conteineres() -> tuple[bool, str]:
        nomes = ler.conteineres()
        return not nomes, ", ".join(nomes) or "nenhum"
    item("Docker: conteineres rodando", "nenhum", conteineres, "No Ubuntu, pare cada um: docker stop NOME",
         "no Ubuntu, docker ps. Se o Docker nao responder: sudo systemctl start docker.")

    def acerto_de_hora() -> tuple[bool, str]:
        lido = ler.acerto_de_hora()
        return lido == "no", "desligado" if lido == "no" else lido
    relogio = "No Ubuntu: sudo timedatectl set-ntp false. Depois, wsl --shutdown no PowerShell."
    item("Relogio: acerto de hora do Ubuntu", "desligado", acerto_de_hora, relogio, "no Ubuntu, timedatectl.")

    ritmo_max, salto_max = criterios.CONFERENCIA_RITMO_MAX, criterios.VAL11_RELOGIO_MAX_MS
    def ritmo() -> tuple[bool, str]:
        lido = amostra()
        ok = abs(lido.erro_do_ritmo) <= ritmo_max and abs(lido.salto_ms) <= salto_max
        return ok, f"ritmo {100 * abs(lido.erro_do_ritmo):.3f}%, salto {abs(lido.salto_ms):.1f} ms"
    item("Relogio: ritmo e saltos", f"ritmo ate {100 * ritmo_max:g}%, salto ate {salto_max} ms", ritmo, relogio,
         "compare 60 s do Ubuntu (time sleep 60) com um cronometro.")
    return itens


def versoes() -> dict[str, str]:
    """O que o relatorio da preparacao diz da maquina, alem do que e conferido. Nada que identifique o autor."""
    def achar(arquivo: str, padrao: str) -> str:
        return re.search(padrao, Path(arquivo).read_text(encoding="utf-8"), re.M).group(1)

    return {
        "CPU": achar("/proc/cpuinfo", r"^model name\s*: (.*)$"),
        "WSL: memoria total": f"{int(achar('/proc/meminfo', r'^MemTotal: *([0-9]+)')) / GB_EM_KB:.1f} GB",
        "Ubuntu": achar("/etc/os-release", r'^PRETTY_NAME="(.*)"$'),
        "Nucleo do Linux": platform.release(),
        "Docker Engine": _saida(["docker", "version", "--format", "{{.Server.Version}}"]).strip(),
        "Docker Compose": _saida(["docker", "compose", "version", "--short"]).strip(),
        "Python": platform.python_version()}


def mostrar(itens: list[Item]) -> None:
    largura = max(len(i.nome) for i in itens)
    for i in itens:
        print(f"{'ok   ' if i.ok else 'FALHA'} {i.nome:{largura}}  {i.valor}"
              + ("" if i.ok else f"  (esperado: {i.esperado})"), flush=True)


def faltas(itens: list[Item]) -> str:
    """O que reprovou e como corrigir. Vazio se esta tudo certo."""
    return "\n".join(f"- {i.nome}: {i.valor}. {i.o_que_fazer}" for i in itens if not i.ok)


def _uma_vez(ler: Callable[[], Any]) -> Callable[[], Any]:
    """Le na primeira chamada e repete o resultado, ou o erro, nas outras."""
    guardado: list[tuple[Any, Exception | None]] = []

    def lido() -> Any:
        if not guardado:
            try:
                guardado.append((ler(), None))
            except Exception as erro:
                guardado.append((None, erro))
        valor, erro = guardado[0]
        if erro is not None:
            raise erro
        return valor
    return lido


def _saida(comando: list[str]) -> str:
    # errors: o powercfg.exe nao escreve em UTF-8
    r = subprocess.run(comando, capture_output=True, text=True, errors="replace", timeout=LIMITE_LEITURA_S,
                       stdin=subprocess.DEVNULL, start_new_session=True)
    if r.returncode != 0:
        raise RuntimeError(f"{comando[0]} saiu com o codigo {r.returncode}: {r.stderr.strip()}")
    return r.stdout


def _tempos_de_cpu() -> tuple[int, int]:
    """Ocioso e total de /proc/stat: user nice system idle iowait irq softirq steal."""
    tempos = [int(v) for v in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    return tempos[3] + tempos[4], sum(tempos)


def _relogios() -> tuple[int, int, int]:
    """O defeito do WSL mudava o ritmo do MONOTONIC, mas nao o do MONOTONIC_RAW, que nenhum acerto altera."""
    return time.monotonic_ns(), time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW), time.time_ns()
