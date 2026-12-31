"""./exp backup: copia a campanha para a pasta do Windows e confere (REQ-E12). Nunca apaga."""

import contextlib
import hashlib
import os
import shutil
from pathlib import Path
from typing import Any

from experimento.campanha import Campanha
from experimento.progresso import Painel


def fazer(campanha: Campanha, config: dict[str, Any]) -> bool:
    """Copia, mostra e registra no diario. False se algum arquivo ficou sem copia conferida."""
    destino = Path(config["backup"]["destino"]) / campanha.pasta.name
    print(f"Copiando para {destino}...", flush=True)
    with Painel("Backup", config, conta="Arquivos") as painel:
        conferidos, copiados, falhas = _copiar(campanha.pasta, destino, painel)
    with contextlib.suppress(OSError):  # com o disco cheio, a mensagem ainda tem de chegar a tela
        campanha.registrar("backup", destino=str(destino), arquivos=conferidos, copiados=copiados, falhas=falhas)
    if falhas:
        print(f"\n*** BACKUP FALHOU em {len(falhas)} arquivos ***\n" + "\n".join(falhas[:5])
              + "\nNada foi apagado: os dados continuam na pasta campanha/.\n"
                "Proximo passo: corrija a causa e rode ./exp backup", flush=True)
        return False
    print(f"Backup pronto: {conferidos} arquivos conferidos, {copiados} copiados agora.", flush=True)
    return True


def _copiar(origem: Path, destino: Path, painel: Painel) -> tuple[int, int, list[str]]:
    """Quantos arquivos conferem, quantos deles foram copiados agora, e as falhas."""
    conferidos = copiados = 0
    falhas = []
    for arquivo in painel.cada("copia e conferencia", sorted(p for p in origem.rglob("*") if p.is_file())):
        relativo = arquivo.relative_to(origem)
        if relativo.parts[0] == "em_andamento":
            continue
        copia = destino / relativo
        try:
            certo = _sha256(arquivo)
            if not copia.exists() or _sha256(copia) != certo:
                if copia.exists() and relativo.parts[0] in ("testes", "conferencias"):
                    # Teste gravado nao muda: um dos dois estragou, e a copia pode ser o unico bom.
                    falhas.append(f"{relativo}: diferente da copia que ja existe. Nao mexi em nenhum dos dois.")
                    continue
                copia.parent.mkdir(parents=True, exist_ok=True)
                parcial = copia.with_name(copia.name + ".parte")
                shutil.copyfile(arquivo, parcial)
                with parcial.open("rb") as gravado:
                    os.fsync(gravado.fileno())
                if _sha256(parcial) != certo:
                    falhas.append(f"{relativo}: a copia saiu com o hash errado")
                    continue
                os.replace(parcial, copia)
                copiados += 1
            conferidos += 1
        except OSError as erro:
            falhas.append(f"{relativo}: {erro}")
    return conferidos, copiados, falhas


def _sha256(arquivo: Path) -> str:
    with arquivo.open("rb") as aberto:
        return hashlib.file_digest(aberto, "sha256").hexdigest()
