"""Sistema B no conteiner de producao: os parametros do config.yml chegam nele, e ele fala com C e com o banco."""

import csv
import io
import json
import subprocess
import urllib.error
import urllib.request

import pytest

from apoio import ETIQUETA, admin, agenda, compose, exportar, ligar_b, ligar_c
from experimento import configuracao

CONFIG = configuracao.carregar()


@pytest.fixture(scope="module", autouse=True)
def b(imagem_b: None):
    ligar_c(cv=str(CONFIG["adquirente"]["cv"]))
    ligar_b()
    yield
    compose("rm", "-sf", "gateway", "postgres", VERSAO_SPEC=ETIQUETA)


def pagar(id_pagamento: str) -> tuple[int, dict]:
    corpo = json.dumps({"idPagamento": id_pagamento, "valorCentavos": 1000}).encode()
    pedido = urllib.request.Request("http://127.0.0.1:18080/pagamentos", data=corpo, headers={
        "Content-Type": "application/json", "X-Id-Pagamento": id_pagamento})
    try:
        with urllib.request.urlopen(pedido, timeout=10) as resposta:
            return resposta.status, json.loads(resposta.read())
    except urllib.error.HTTPError as erro:
        return erro.code, json.loads(erro.read())


def test_req_b02_req_f01_config_efetiva_e_a_do_config_yml(capsys):
    efetiva = json.loads(admin("GET", "/config", porta=18082))
    with capsys.disabled():
        print(f"\n  GET /config: {efetiva}")
    simples = {k: v for k, v in CONFIG["gateway"].items() if not isinstance(v, dict)}
    assert efetiva == {"profiles": [], **simples}


def test_req_b07_pagamento_de_ponta_a_ponta():
    agenda(media_ms=105)
    assert pagar("r0.base.S0-t1-000001") == (200, {"situacao": "AUTORIZADO"})
    agenda(media_ms=105, erro=1.0)
    assert pagar("r0.base.S0-t1-000002") == (502, {"codigo": "FALHA_EXTERNA", "cobrado": False})

    assert [c["cobrou"] for c in exportar("chamadas")] == [1, 0]
    banco = list(csv.DictReader(io.StringIO(admin("GET", "/exportar/banco", porta=18082))))
    assert [(l["id_pagamento"], l["estado"], l["codigo"]) for l in banco] == [
        ("r0.base.S0-t1-000001", "AUTORIZADO", ""), ("r0.base.S0-t1-000002", "NAO_COBRADO", "FALHA_EXTERNA")]


def test_req_b04_b_reaproveita_as_conexoes_com_c():
    def conexoes() -> int:  # inclui as ja fechadas que ainda seguram a porta
        return len(subprocess.run(["ss", "-tanH", "dport = :18081"], capture_output=True, text=True,
                                  check=True).stdout.splitlines())

    agenda(media_ms=5)
    pagar("reuso-0")
    antes = conexoes()
    for i in range(1, 30):
        assert pagar(f"reuso-{i}")[0] == 200
    assert conexoes() <= antes


def test_req_f01_b_nao_tem_valor_de_reserva():
    # Sem a variavel, o Spring nao resolve o nome e B nao sobe.
    texto = (configuracao.RAIZ / "gateway/src/main/resources/application.yml").read_text()
    for nome, valor in CONFIG["gateway"].items():
        if not isinstance(valor, dict):
            assert f"${{GATEWAY_{nome.upper()}}}" in texto
