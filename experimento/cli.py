"""Comandos do ./exp (SPEC 11)."""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from typing import Any

from analise import analisar
from experimento import (backup, bateria, conferencia, configuracao, ensaio, execucao, liberacao, noite,
                         preparacao, relatorio, relatorio_preparacao, status, travas)
from experimento.campanha import Campanha
from experimento.plano import BATERIAS
from experimento.progresso import Painel

SO_EM_TERMINAL = ("preparar", "liberar", "bateria")  # REQ-X04
NAO_MEXE_EM_NADA = ("status", "pausar")             # os outros sao de instancia unica (REQ-E11)


def construir() -> int:
    """Compila os dois modulos Java e deixa prontas as quatro imagens. Nao roda os testes."""
    config = configuracao.carregar()
    pasta = configuracao.pasta_da_campanha(config)
    if liberacao.liberada(pasta):
        raise travas.Recusa("Nao gerei nada: a campanha esta liberada. Imagem nova tem outro ID, e a liberacao "
                            "deixaria de valer (REQ-X05).\nProximo passo: ./exp status")
    if liberacao.preparacao_concluida(pasta):
        print("ATENCAO: ha uma preparacao concluida. Com imagens novas, ela tera de ser refeita: "
              "./exp preparar --do-zero", flush=True)
    ambiente = os.environ | configuracao.variaveis_do_compose(config)
    passos = [
        ("Compilando B e C", ["mvn", "-q", "-DskipTests", "clean", "package"]),
        ("Gerando as imagens de B e C", ["docker", "compose", "build", "gateway", "adquirente"]),
        ("Baixando as imagens do k6 e do PostgreSQL", ["docker", "compose", "pull", "gerador", "postgres"]),
    ]
    with Painel("Construir", config, conta="Passos") as painel:
        for descricao, comando in painel.cada("compilacao e imagens", passos):
            print(f"{descricao}...", flush=True)
            painel.fase(descricao)
            # A saida fica guardada: o docker desenha a sua propria barra, por cima do painel.
            r = subprocess.run(comando, cwd=configuracao.RAIZ, env=ambiente, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, errors="replace")
            if r.returncode != 0:
                print(f"{r.stdout}\nFalhou: {' '.join(comando)}\n"
                      "Veja o erro acima, corrija e rode ./exp construir de novo.", file=sys.stderr)
                return 1
    print("Pronto: as quatro imagens existem. Proximo passo: ./exp ensaio.")
    return 0


def liberar(hash_: str, motivo: str | None) -> int:
    config = configuracao.carregar()
    liberacao.liberar(_campanha(config), config, liberacao.ler_projeto(config), hash_, motivo)
    return 0


def pausar() -> int:
    if not (travas.rodando() or "").startswith("bateria"):
        raise travas.Recusa("Nenhuma bateria esta rodando. Proximo passo: ./exp status")
    travas.pedir_pausa()
    print("Pedido feito. A bateria para depois do teste atual (ate ~6 min) e faz o backup.")
    return 0


def copiar() -> int:
    config = configuracao.carregar()
    campanha = _campanha(config)
    if not campanha.pasta.exists():
        raise travas.Recusa(f"Ainda nao ha nada para copiar: falta {campanha.pasta}. Proximo passo: ./exp status")
    return 0 if backup.fazer(campanha, config) else 1


def _campanha(config: dict[str, Any]) -> Campanha:
    return Campanha(configuracao.pasta_da_campanha(config), config["limites"]["max_refacoes"])


def main(argumentos: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(prog="./exp")
    comandos = leitor.add_subparsers(dest="comando", required=True, metavar="comando")

    def comando(nome: str, ajuda: str, funcao: Callable[[argparse.Namespace], int]) -> argparse.ArgumentParser:
        sub = comandos.add_parser(nome, help=ajuda)
        sub.set_defaults(funcao=funcao)
        return sub

    def qual_bateria(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("qual", type=lambda t: t if t == bateria.EXTRA else int(t), choices=[*BATERIAS, bateria.EXTRA])

    comando("verificar", "confere a maquina; nao mede nada", lambda _: conferencia.verificar())
    comando("construir", "compila e gera as imagens", lambda _: construir())
    comando("ensaio", "seis testes curtos, de ponta a ponta; nao gera dado", lambda _: ensaio.comando())
    sub = comando("preparar", "preparacao completa (~1,5 h); so o autor", lambda a: preparacao.comando(a.do_zero))
    sub.add_argument("--do-zero", action="store_true", help="guarda a anterior em preparacao-anterior/ e recomeca")
    sub = comando("liberar", "trava a configuracao e libera as baterias; so o autor",
                  lambda a: liberar(a.hash, a.motivo))
    sub.add_argument("--hash", required=True, help="o hash do relatorio revisado")
    sub.add_argument("--motivo", help="o que mudou, se a mudanca nao toca a medicao")
    sub = comando("bateria", "comeca ou continua uma bateria; so o autor",
                  lambda a: noite.comando(a.qual, a.limite_horas))
    qual_bateria(sub)
    sub.add_argument("--limite-horas", type=_horas)
    comando("pausar", "para depois do teste atual", lambda _: pausar())
    comando("status", "onde esta, o que falta e o proximo passo", lambda _: status.comando())
    sub = comando("relatorio", "gera de novo o relatorio da preparacao ou de uma bateria", lambda a: (
        relatorio_preparacao.comando() if a.tipo == "preparacao" else relatorio.comando(a.qual)))
    tipos = sub.add_subparsers(dest="tipo", required=True, metavar="preparacao|bateria")
    tipos.add_parser("preparacao")
    qual_bateria(tipos.add_parser("bateria"))
    comando("backup", "copia a campanha e confere", lambda _: copiar())

    sub = comando("analisar", "figuras e tabelas, com a campanha terminada", lambda a: analisar.comando(a.parcial))
    sub.add_argument("--parcial", action="store_true", help="analisa antes do fim e marca tudo como PARCIAL")

    pedido = leitor.parse_args(argumentos)
    try:
        if pedido.comando in SO_EM_TERMINAL:
            travas.exigir_terminal(pedido.comando)
        if pedido.comando in NAO_MEXE_EM_NADA:
            return pedido.funcao(pedido)
        nome = f"bateria {pedido.qual}" if pedido.comando == "bateria" else pedido.comando
        with travas.instancia_unica(nome):
            return pedido.funcao(pedido)
    except (configuracao.ConfiguracaoInvalida, execucao.TesteInterrompido, travas.Recusa) as erro:
        print(erro, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrompido. Proximo passo: ./exp status", file=sys.stderr)
        return 130


def _horas(texto: str) -> float:
    horas = float(texto)
    if not 0 < horas < float("inf"):
        raise argparse.ArgumentTypeError("tem de ser maior que zero")
    return horas
