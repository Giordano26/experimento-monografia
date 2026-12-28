"""Fase 0: configuracao, documentos copiados da SPEC, versoes e limites dos conteineres."""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from experimento import cli, configuracao

RAIZ = Path(__file__).resolve().parent.parent
SPEC = (RAIZ / "SPEC.md").read_text(encoding="utf-8")
GIB = 1024**3


def compose(*argumentos: str) -> str:
    """Roda o docker compose em um projeto separado, para nao tocar no do experimento."""
    ambiente = os.environ | configuracao.variaveis_do_compose(configuracao.carregar())
    comando = ["docker", "compose", "-p", "experimento-teste", *argumentos]
    r = subprocess.run(comando, cwd=RAIZ, env=ambiente, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_req_h01_hipoteses_sao_copia_da_spec():
    tabela = [l for l in SPEC.splitlines() if re.match(r"\| H\d+ \| .*\| (T|S)\b", l)]
    assert len(tabela) == 13
    copia = (RAIZ / "docs/hipoteses.md").read_text(encoding="utf-8").splitlines()
    assert [l for l in copia if l.startswith("| H")] == tabela


def test_req_h01_decisoes_comecam_pela_regra_de_recomendacao():
    texto = (RAIZ / "docs/decisoes.md").read_text(encoding="utf-8")
    primeira = re.search(r"^## (.*)$", texto, re.M).group(1)
    assert "SPEC 9.8" in primeira


def test_config_yml_e_copia_da_spec_10():
    bloco = re.search(r"^## 10\. .*?^```yaml\n(.*?)^```", SPEC, re.S | re.M).group(1)
    assert (RAIZ / "config.yml").read_text(encoding="utf-8") == bloco


def test_req_v01_so_as_tres_pecas_do_resilience4j():
    pom = (RAIZ / "gateway/pom.xml").read_text(encoding="utf-8")
    assert set(re.findall(r"<artifactId>(resilience4j[^<]*)<", pom)) == {
        "resilience4j-circuitbreaker", "resilience4j-bulkhead", "resilience4j-retry"}
    assert "resilience4j" not in (RAIZ / "adquirente/pom.xml").read_text(encoding="utf-8")


def test_req_v02_starters_do_spring_boot_4_so_em_b():
    pom = (RAIZ / "gateway/pom.xml").read_text(encoding="utf-8")
    assert "spring-boot-starter-webmvc<" in pom and "spring-boot-starter-jdbc<" in pom
    assert "springframework" not in (RAIZ / "adquirente/pom.xml").read_text(encoding="utf-8")


def test_req_v03_versoes_exatas_e_imagens_por_digest():
    servicos = yaml.safe_load((RAIZ / "compose.yml").read_text(encoding="utf-8"))["services"]
    digest = r":[\w.-]+@sha256:[0-9a-f]{64}$"
    for nome in ("postgres", "gerador"):
        assert re.search(digest, servicos[nome]["image"])
    for nome in ("gateway", "adquirente"):
        assert "latest" not in servicos[nome]["image"]
        dockerfile = (RAIZ / nome / "Dockerfile").read_text(encoding="utf-8")
        assert re.search(digest, re.search(r"^FROM (.*)$", dockerfile, re.M).group(1))
    for linha in (RAIZ / "requirements.lock").read_text().splitlines():
        assert re.fullmatch(r"[\w.-]+==[\w.]+", linha)


def test_req_i01_i03_i04_conteineres_recebem_os_limites(tmp_path):
    # Cria os quatro conteineres sem ligar nenhum. B e C usam outra imagem aqui, porque
    # teste nao gera imagem do experimento (REQ-X05); os limites nao dependem dela.
    imagem = yaml.safe_load((RAIZ / "compose.yml").read_text())["services"]["postgres"]["image"]
    troca = tmp_path / "troca.yml"
    troca.write_text(f"services:\n  gateway: {{image: '{imagem}'}}\n  adquirente: {{image: '{imagem}'}}\n")
    arquivos = ["-f", "compose.yml", "-f", str(troca), "--profile", "gerador"]
    try:
        compose(*arquivos, "create", "--no-build")
        ids = compose(*arquivos, "ps", "-aq").split()
        saida = subprocess.run(["docker", "inspect", *ids], capture_output=True, text=True, check=True).stdout
        c = {i["Config"]["Labels"]["com.docker.compose.service"]: i for i in json.loads(saida)}
    finally:
        compose(*arquivos, "down")

    autor = f"{os.getuid()}:{os.getgid()}"
    esperado = {
        "gateway": ("0-3", 2 * GIB, autor),
        "adquirente": ("4-5", 3 * GIB, autor),
        "gerador": ("6-7", 2 * GIB, autor),
        "postgres": ("8", 1.5 * GIB, ""),
    }
    assert set(c) == set(esperado)
    for nome, (cpus, memoria, usuario) in esperado.items():
        h = c[nome]["HostConfig"]
        assert (h["CpusetCpus"], h["Memory"], c[nome]["Config"]["User"]) == (cpus, memoria, usuario)
        assert h["NetworkMode"] == "host"  # REQ-I02
        assert h["RestartPolicy"]["Name"] in ("", "no")
        assert [(u["Name"], u["Soft"], u["Hard"]) for u in h["Ulimits"]] == [("nofile", 100000, 100000)]
    assert c["postgres"]["HostConfig"]["Tmpfs"] == {"/var/lib/postgresql": "size=768m"}
    for nome, heap in (("gateway", "1g"), ("adquirente", "2g")):
        comando = c[nome]["Config"]["Cmd"]
        for opcao in (f"-Xms{heap}", f"-Xmx{heap}", "-XX:+UseG1GC", "-XX:+AlwaysPreTouch",
                      "-Dsun.net.httpserver.nodelay=true"):
            assert opcao in comando


def test_req_i05_ajustes_do_linux_sao_os_da_spec():
    bloco = re.search(r"99-experimento\.conf`:\n```\n(.*?)```", SPEC, re.S).group(1)
    arquivo = (RAIZ / "scripts/99-experimento.conf").read_text().splitlines()
    assert [l for l in arquivo if not l.startswith("#")] == bloco.splitlines()


def test_construir_compila_e_gera_as_imagens(monkeypatch):
    chamados = []
    monkeypatch.setattr(cli.subprocess, "run",
                        lambda comando, **_: chamados.append(comando) or subprocess.CompletedProcess(comando, 0))
    assert cli.main(["construir"]) == 0
    assert [c[0] for c in chamados] == ["mvn", "docker", "docker"]


def test_construir_para_no_primeiro_erro(monkeypatch, capsys):
    chamados = []
    monkeypatch.setattr(cli.subprocess, "run",
                        lambda comando, **_: chamados.append(comando) or subprocess.CompletedProcess(comando, 1))
    assert cli.main(["construir"]) == 1
    assert len(chamados) == 1
    assert "mvn" in capsys.readouterr().err


def test_comando_desconhecido_e_recusado():
    with pytest.raises(SystemExit) as erro:
        cli.main(["inventado"])
    assert erro.value.code == 2
