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


def test_req_i02_as_portas_so_escutam_em_127_0_0_1():
    saida = subprocess.run(["ss", "-ltnH"], capture_output=True, text=True, check=True).stdout
    enderecos = [linha.split()[3].rsplit(":", 1) for linha in saida.splitlines()]
    portas = {"15432", "18080", "18081", "18082", "18083"}
    escutas = {(porta, endereco.replace("[::ffff:127.0.0.1]", "127.0.0.1"))
               for endereco, porta in enderecos if porta in portas}
    assert escutas == {(porta, "127.0.0.1") for porta in portas}


def test_req_i04_o_banco_roda_com_os_ajustes_da_spec():
    consulta = "SELECT name, current_setting(name) FROM pg_settings WHERE name IN ('synchronous_commit', 'max_wal_size')"
    saida = compose("exec", "-T", "postgres", "psql", "-h", "127.0.0.1", "-p", "15432", "-U", "experimento",
                    "-At", "-c", consulta, VERSAO_SPEC=ETIQUETA)
    assert set(saida.split()) == {"synchronous_commit|off", "max_wal_size|256MB"}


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
    nomes = [n for n in configuracao.variaveis_do_compose(CONFIG) if n.startswith("GATEWAY_")]
    assert len(nomes) == 8 + 3 + 2 + 5 + 4 + 1  # simples, quatro tecnicas e os profiles
    for nome in nomes:
        assert nome == "GATEWAY_PROFILES" or f"${{{nome}}}" in texto


def test_req_t01_req_b08_as_quatro_tecnicas_no_conteiner():
    # Por ultimo no arquivo: recria B com outros profiles.
    tecnicas = ["admissao", "bulkhead", "circuit-breaker", "retry"]
    ligar_b(*tecnicas)
    assert json.loads(admin("GET", "/config", porta=18082)) == {"profiles": tecnicas, **CONFIG["gateway"]}

    agenda(media_ms=5, erro=1.0)
    antes = len(exportar("chamadas"))
    assert pagar("r0.tudo.S0-t1-000001") == (502, {"codigo": "FALHA_EXTERNA", "cobrado": False})
    assert len(exportar("chamadas")) - antes == CONFIG["gateway"]["retry"]["tentativas"]

    assert admin("POST", "/zerar", porta=18082) == "{}"
    estado_b = json.loads(admin("GET", "/estado", porta=18082))
    assert estado_b.pop("circuito") == "FECHADO" and estado_b.pop("linhasNoBanco") == 1
    assert set(estado_b.values()) == {0}
