"""O hash da configuracao e a trava que ele poe nas baterias (REQ-F03, X01, X03)."""

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from experimento import configuracao, execucao, plano, travas
from experimento.campanha import Campanha
from experimento.travas import Recusa

ARQUIVOS_DA_MEDICAO = ("config.yml", "compose.yml", "gerador/gerador.js", "experimento/criterios.py")  # REQ-P01
ARQUIVOS_DA_ANALISE = ("config.yml", "experimento/criterios.py")
CALIBRACAO, PLANO, LIBERACAO = "calibracao.json", "plano.csv", "liberacao.json"
NOVA_CAMPANHA = "Isso muda a medicao: exige nova versao da spec, nova campanha e nova preparacao (REQ-X03)."


@dataclass(frozen=True)
class Projeto:
    """O que esta fora da pasta da campanha e pode mudar o experimento, como esta agora."""
    commit: str
    sem_registro: tuple[str, ...]  # linhas do git status
    sha256: Mapping[str, str]      # de ARQUIVOS_DA_MEDICAO
    imagens: Mapping[str, str]


def ler_projeto(config: dict[str, Any]) -> Projeto:
    return Projeto(
        commit=execucao.saida(["git", "rev-parse", "HEAD"]).strip(),
        sem_registro=tuple(execucao.saida(["git", "--no-optional-locks", "status", "--porcelain"]).splitlines()),
        sha256={nome: _sha256((configuracao.RAIZ / nome).read_bytes()) for nome in ARQUIVOS_DA_MEDICAO},
        imagens=execucao.imagens_construidas(config))


def hash_da_configuracao(config: dict[str, Any], calibracao: bytes, plano: bytes, commit: str,
                         imagens: Mapping[str, str]) -> str:
    """REQ-F03. O config entra pelo conteudo: comentario e espaco nao contam."""
    itens = {"config": config, "calibracao": _sha256(calibracao), "plano": _sha256(plano), "commit": commit,
             "imagens": dict(imagens)}
    return _sha256(json.dumps(itens, sort_keys=True, separators=(",", ":")).encode())


def hash_atual(pasta: Path, config: dict[str, Any], projeto: Projeto) -> str:
    return hash_da_configuracao(config, (pasta / CALIBRACAO).read_bytes(), (pasta / PLANO).read_bytes(),
                                projeto.commit, projeto.imagens)


def preparacao_concluida(pasta: Path) -> dict[str, Any] | None:
    """O conteudo de calibracao.json. None se a preparacao nao terminou."""
    if not (pasta / PLANO).exists() or not (pasta / CALIBRACAO).exists():
        return None
    calibracao = json.loads((pasta / CALIBRACAO).read_text(encoding="utf-8"))
    return calibracao if calibracao.get("completa") else None


def liberada(pasta: Path) -> dict[str, Any] | None:
    """O conteudo de liberacao.json. None se a campanha nao foi liberada."""
    arquivo = pasta / LIBERACAO
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else None


def bloqueio(pasta: Path, config: dict[str, Any], projeto: Projeto) -> str | None:
    """Por que nenhuma bateria pode rodar, e o que fazer. None se pode."""
    calibracao = preparacao_concluida(pasta)
    if calibracao is None:
        return "Baterias bloqueadas: a preparacao nao terminou.\nProximo passo: ./exp preparar"
    mudou = _mudou_na_medicao(pasta, config, projeto, calibracao)
    sem_registro = [f"sem registro no git: {linha}" for linha in projeto.sem_registro]
    atual = hash_atual(pasta, config, projeto)
    liberacao = liberada(pasta)

    if liberacao is None:
        if mudou:
            return (f"Baterias bloqueadas: isto mudou depois da preparacao, e ela nao vale mais.\n{_lista(mudou)}\n"
                    "Proximo passo: desfaca a mudanca, ou rode ./exp preparar --do-zero")
        if sem_registro:
            return ("Baterias bloqueadas: ha mudanca que o git nao registrou.\n" + _lista(sem_registro)
                    + "\nProximo passo: registre ou desfaca. Depois, ./exp status")
        return ("Baterias bloqueadas: falta liberar.\n"
                f"Proximo passo: mande {pasta / 'relatorios' / 'preparacao.md'} para revisao. "
                "Depois dela, e so depois:\n"
                + comando_de_liberar(calibracao, projeto, atual))

    if atual == liberacao["hash"] and not mudou and not sem_registro:
        return None
    commit = [] if projeto.commit == liberacao["commit"] else [
        f"commit: liberado {liberacao['commit'][:12]}, atual {projeto.commit[:12]}"]
    parametros = [] if mudou or commit or atual == liberacao["hash"] else ["parametros do config.yml"]
    texto = ("Baterias bloqueadas: isto mudou depois da liberacao.\n"
             + _lista(mudou + parametros + sem_registro + commit)
             + f"\nHash liberado: {liberacao['hash']}\nHash atual:    {atual}\n")
    if mudou or parametros:
        return (texto + f"{NOVA_CAMPANHA}\n"
                "Proximo passo: desfaca a mudanca, ou mande esta mensagem para revisao no chat.")
    return texto + ("Proximo passo: desfaca a mudanca, ou mande esta mensagem para revisao no chat. So se ela aceitar, "
                    'com tudo registrado no git: ./exp liberar --hash H --motivo "..."')


def comando_de_liberar(calibracao: dict[str, Any], projeto: Projeto, atual: str) -> str:
    motivo = "" if projeto.commit == calibracao["commit"] else ' --motivo "o que mudou no commit"'
    return f"./exp liberar --hash {atual}{motivo}"


def liberar(campanha: Campanha, config: dict[str, Any], projeto: Projeto, hash_pedido: str, motivo: str | None,
            ler: Callable[[str], str] = travas.ler_do_terminal) -> None:
    """Trava a configuracao de agora e libera as baterias (REQ-X01)."""
    pasta = campanha.pasta
    calibracao = preparacao_concluida(pasta)
    if calibracao is None:
        raise Recusa("Nao liberei: a preparacao nao terminou.\nProximo passo: ./exp preparar")
    if projeto.sem_registro:
        raise Recusa("Nao liberei: ha mudanca que o git nao registrou.\n" + _lista(projeto.sem_registro)
                     + "\nProximo passo: registre ou desfaca. Depois, ./exp status")
    anterior = liberada(pasta)
    if mudou := _mudou_na_medicao(pasta, config, projeto, calibracao):
        saida = NOVA_CAMPANHA if anterior else "Proximo passo: desfaca a mudanca, ou rode ./exp preparar --do-zero"
        raise Recusa(f"Nao liberei: isto mudou depois da preparacao.\n{_lista(mudou)}\n{saida}")
    atual = hash_atual(pasta, config, projeto)
    if hash_pedido != atual:
        raise Recusa(f"Nao liberei: o hash nao confere.\nPedido: {hash_pedido}\nAtual:  {atual}\n"
                     "Proximo passo: confira o hash do relatorio revisado. "
                     "Se algo mudou depois dele, mande para revisao.")
    if anterior and anterior["hash"] == atual:
        print("Esta configuracao ja esta liberada. Proximo passo: ./exp status")
        return
    motivo = (motivo or "").strip() or None
    if motivo is None and (anterior or projeto.commit != calibracao["commit"]):
        raise Recusa("Nao liberei: o commit mudou desde a preparacao ou desde a liberacao anterior.\n"
                     'Proximo passo: se a mudanca nao toca a medicao, repita com --motivo "o que mudou".')
    travas.confirmar("revisado", f"Hash: {atual}\nA liberacao trava a configuracao. O relatorio ja foi revisado?", ler)

    dados = {"hash": atual, "commit": projeto.commit, "motivo": motivo,
             "sha256Calibracao": _sha256((pasta / CALIBRACAO).read_bytes())}
    campanha.gravar_json(LIBERACAO, dados)
    campanha.registrar("liberacao", **dados)
    print("Liberado. Nao mude mais nada no projeto e nao rode ./exp construir.\nProximo passo: ./exp bateria 1"
          if anterior is None else "Liberado de novo, com o motivo no diario.\nProximo passo: ./exp status")


def arquivos_e_imagens_mudados(projeto: Projeto, calibracao: dict[str, Any]) -> list[str]:
    mudou = [nome for nome in ARQUIVOS_DA_MEDICAO if projeto.sha256[nome] != calibracao["sha256"][nome]]
    return mudou + [f"imagem {parte}" for parte, id_ in projeto.imagens.items() if id_ != calibracao["imagens"][parte]]


def _mudou_na_medicao(pasta: Path, config: dict[str, Any], projeto: Projeto, calibracao: dict[str, Any]) -> list[str]:
    """O que difere do que a preparacao mediu (REQ-P01). Commit novo, sozinho, nao entra aqui."""
    mudou = arquivos_e_imagens_mudados(projeto, calibracao)
    if (pasta / PLANO).read_text(encoding="utf-8") != plano.para_csv(plano.gerar(config)):
        mudou.append(f"{PLANO} (nao e o que o config.yml gera)")
    return mudou + _calibracao_mudada(pasta)


def sha256_da_analise() -> dict[str, str]:
    return {nome: _sha256((configuracao.RAIZ / nome).read_bytes()) for nome in ARQUIVOS_DA_ANALISE}


def mudou_para_a_analise(pasta: Path) -> list[str]:
    """O que muda y, r ou as classes e nao e mais o que a campanha usou. Nao precisa do Docker nem do mesmo commit."""
    guardados = json.loads((pasta / CALIBRACAO).read_text(encoding="utf-8"))["sha256"]
    mudou = [nome for nome, sha256 in sha256_da_analise().items() if sha256 != guardados[nome]]
    return mudou + _calibracao_mudada(pasta)


def _calibracao_mudada(pasta: Path) -> list[str]:
    liberacao = liberada(pasta)
    mudou = liberacao and liberacao["sha256Calibracao"] != _sha256((pasta / CALIBRACAO).read_bytes())
    return [CALIBRACAO] if mudou else []


def _lista(itens: list[str] | tuple[str, ...]) -> str:
    return "\n".join(f"- {item}" for item in itens)


def _sha256(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()
