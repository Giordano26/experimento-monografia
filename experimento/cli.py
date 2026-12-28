"""Comandos do ./exp (SPEC 11)."""

import argparse
import os
import subprocess
import sys

from experimento import configuracao, ensaio, execucao


def construir() -> int:
    """Compila os dois modulos Java e deixa prontas as quatro imagens. Nao roda os testes."""
    ambiente = os.environ | configuracao.variaveis_do_compose(configuracao.carregar())
    passos = [
        ("Compilando B e C", ["mvn", "-q", "-DskipTests", "clean", "package"]),
        ("Gerando as imagens de B e C", ["docker", "compose", "build", "gateway", "adquirente"]),
        ("Baixando as imagens do k6 e do PostgreSQL", ["docker", "compose", "pull", "gerador", "postgres"]),
    ]
    for descricao, comando in passos:
        print(f"{descricao}...", flush=True)
        if subprocess.run(comando, cwd=configuracao.RAIZ, env=ambiente).returncode != 0:
            print(f"Falhou: {' '.join(comando)}\nVeja o erro acima, corrija e rode ./exp construir de novo.",
                  file=sys.stderr)
            return 1
    print("Pronto: as quatro imagens existem. Proximo passo: ./exp ensaio.")
    return 0


def main(argumentos: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(prog="./exp")
    comandos = leitor.add_subparsers(dest="comando", required=True, metavar="comando")
    comandos.add_parser("construir", help="compila e gera as imagens").set_defaults(funcao=construir)
    comandos.add_parser("ensaio", help="seis testes curtos, de ponta a ponta; nao gera dado").set_defaults(
        funcao=ensaio.comando)
    funcao = leitor.parse_args(argumentos).funcao
    try:
        return funcao()
    except (configuracao.ConfiguracaoInvalida, execucao.TesteInterrompido) as erro:
        print(erro, file=sys.stderr)
        return 1
