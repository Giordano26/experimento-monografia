"""A pasta da campanha: gravar um teste, dizer em que situacao ele esta, anotar o diario (SPEC 8.5).

Nada aqui apaga arquivo. O que nao serve e movido ou fica onde esta.
"""

import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

CONCLUIDO = "CONCLUIDO.json"


class Situacao(StrEnum):
    """REQ-E06."""
    PENDENTE = "PENDENTE"
    VALIDO = "VALIDO"
    REFAZER = "REFAZER"
    FALHOU = "FALHOU"


@dataclass(frozen=True)
class Tentativa:
    """Uma pasta tentativa-k, como esta no disco agora."""
    numero: int
    pasta: Path
    defeito: str | None               # por que os arquivos nao sao confiaveis; None se conferem
    manifesto: dict[str, Any] | None  # None se ha defeito

    @property
    def violacoes(self) -> dict[str, int]:
        """Invariantes violadas (REQ-M04). E defeito de codigo, e nao teste invalido."""
        return {n: v for n, v in self.manifesto["invariantes"].items() if v} if self.manifesto else {}

    @property
    def conta(self) -> bool:
        return self.manifesto is not None and not self.violacoes

    @property
    def valida(self) -> bool:
        return self.conta and self.manifesto["validade"]["valido"]


class Campanha:
    def __init__(self, pasta: Path, max_refacoes: int) -> None:
        self.pasta = pasta
        self._max_refacoes = max_refacoes
        self._em_andamento = pasta / "em_andamento"
        self._conferencias = pasta / "conferencias"

    # --- ler ---

    def tentativas(self, id_teste: str) -> list[Tentativa]:
        """Le do disco e confere os hashes (REQ-E02)."""
        return [_ler(self._pasta_da_tentativa(id_teste, n), n) for n in self._numeros(id_teste)]

    def conferencias(self) -> list[Tentativa]:
        """Os testes de referencia de todas as noites, do mais antigo ao mais novo (SPEC 11.3)."""
        return [_ler(p, int(p.name.rpartition("-")[2])) for p in sorted(self._conferencias.glob("*"))]

    def situacao(self, tentativas: Sequence[Tentativa]) -> Situacao:
        if any(t.valida for t in tentativas):
            return Situacao.VALIDO
        invalidas = sum(t.conta for t in tentativas)
        if invalidas == 0:
            return Situacao.PENDENTE
        return Situacao.REFAZER if invalidas <= self._max_refacoes else Situacao.FALHOU

    def _numeros(self, id_teste: str) -> list[int]:
        return sorted(int(p.name.removeprefix("tentativa-"))
                      for p in (self.pasta / "testes" / id_teste).glob("tentativa-*"))

    def _pasta_da_tentativa(self, id_teste: str, numero: int) -> Path:
        return self.pasta / "testes" / id_teste / f"tentativa-{numero}"

    # --- gravar ---

    def abrir(self, id_teste: str) -> tuple[int, Path]:
        """O numero da proxima tentativa e a pasta vazia onde ela e escrita."""
        return self._abrir(id_teste, max(self._numeros(id_teste), default=0) + 1)

    def abrir_conferencia(self, id_teste: str) -> tuple[int, Path]:
        return self._abrir(id_teste, len(list(self._conferencias.glob(f"*.{id_teste}-*"))) + 1)

    def _abrir(self, id_teste: str, numero: int) -> tuple[int, Path]:
        pasta = self._em_andamento / f"{id_teste}-{numero}"
        pasta.mkdir(parents=True)
        return numero, pasta

    def concluir(self, id_teste: str, numero: int) -> Tentativa:
        return self._concluir(id_teste, numero, self._pasta_da_tentativa(id_teste, numero))

    def concluir_conferencia(self, id_teste: str, numero: int) -> Tentativa:
        """Vai para conferencias/, com data e hora no nome."""
        agora = datetime.now().strftime("%Y%m%d-%H%M%S")
        return self._concluir(id_teste, numero, self._conferencias / f"{agora}.{id_teste}-{numero}")

    def _concluir(self, id_teste: str, numero: int, destino: Path) -> Tentativa:
        """Grava na ordem de REQ-E03: uma queda em qualquer ponto deixa o teste inteiro ou nao feito."""
        origem = self._em_andamento / f"{id_teste}-{numero}"
        for arquivo in origem.iterdir():
            _fsync(arquivo)
        conteudo = json.dumps({"sha256": _hashes(origem)}, indent=1) + "\n"
        (origem / CONCLUIDO).write_text(conteudo, encoding="utf-8")
        _fsync(origem / CONCLUIDO)
        _fsync(origem)
        destino.parent.mkdir(parents=True, exist_ok=True)
        os.rename(origem, destino)
        _fsync(destino.parent)
        _fsync(destino.parent.parent)  # a pasta do teste pode ser nova
        return _ler(destino, numero)

    def em_andamento(self) -> list[str]:
        """Pastas de testes que comecaram e nao foram concluidos."""
        return sorted(p.name for p in self._em_andamento.glob("*"))

    def recolher_interrompidos(self) -> list[str]:
        """Tira tudo de em_andamento/ (REQ-E04). Devolve os nomes. O sufixo separa quedas do mesmo teste."""
        nomes = self.em_andamento()
        guardados = self.pasta / "interrompidos"
        guardados.mkdir(parents=True, exist_ok=True)
        for nome in nomes:
            vez = 1
            while (guardados / f"{nome}-{vez}").exists():
                vez += 1
            os.rename(self._em_andamento / nome, guardados / f"{nome}-{vez}")
        return nomes

    def gravar_json(self, nome: str, dados: dict[str, Any]) -> None:
        """Troca o arquivo de uma vez: uma queda deixa o antigo ou o novo, nunca um pela metade."""
        novo = self.pasta / f"{nome}.novo"
        novo.write_text(json.dumps(dados, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        _fsync(novo)
        os.replace(novo, self.pasta / nome)
        _fsync(self.pasta)

    # --- diario ---

    def registrar(self, evento: str, **dados: Any) -> None:
        """Acrescenta uma linha a diario.jsonl."""
        self.pasta.mkdir(parents=True, exist_ok=True)
        arquivo = self._diario
        linha = json.dumps({"quando": datetime.now().astimezone().isoformat(timespec="seconds"), "evento": evento}
                           | dados, ensure_ascii=False)
        cortado = arquivo.exists() and not arquivo.read_bytes().endswith(b"\n")  # queda no meio de uma linha
        with arquivo.open("a", encoding="utf-8") as saida:
            saida.write(("\n" if cortado else "") + linha + "\n")
        _fsync(arquivo)
        _fsync(self.pasta)

    def diario(self) -> list[dict[str, Any]]:
        """As linhas inteiras. Uma linha cortada por queda e ignorada."""
        eventos = []
        for linha in self._diario.read_text(encoding="utf-8", errors="replace").splitlines() \
                if self._diario.exists() else []:
            try:
                eventos.append(json.loads(linha))
            except ValueError:
                continue
        return eventos

    @property
    def _diario(self) -> Path:
        return self.pasta / "diario.jsonl"


def _ler(pasta: Path, numero: int) -> Tentativa:
    defeito = _defeito(pasta)
    manifesto = None if defeito else json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    return Tentativa(numero, pasta, defeito, manifesto)


def _defeito(pasta: Path) -> str | None:
    try:
        listados = dict(json.loads((pasta / CONCLUIDO).read_text(encoding="utf-8"))["sha256"])
    except FileNotFoundError:
        return f"falta o {CONCLUIDO}"
    except (ValueError, KeyError, TypeError):
        return f"{CONCLUIDO} ilegivel"
    presentes = _hashes(pasta)
    diferentes = [n for n in sorted(listados.keys() | presentes.keys()) if listados.get(n) != presentes.get(n)]
    return f"nao confere com o que foi gravado: {', '.join(diferentes)}" if diferentes else None


def _hashes(pasta: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(pasta.iterdir()) if p.name != CONCLUIDO}


def _fsync(caminho: Path) -> None:
    """Espera o disco confirmar o arquivo, ou os nomes que estao na pasta."""
    descritor = os.open(caminho, os.O_RDONLY)
    try:
        os.fsync(descritor)
    finally:
        os.close(descritor)
