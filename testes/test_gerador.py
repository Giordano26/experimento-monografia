"""k6 no conteiner do compose.yml, com o gerador.js de verdade (SPEC 6 e 12)."""

import math
import os
import socket
import statistics
import threading
import time
from collections import Counter
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from apoio import (MS, PROJETO, ExecucaoK6, admin, esperar, exportar, ligar_c, parado, percentil, rodar_k6)
from experimento import chegadas, configuracao, execucao

CONFIG = configuracao.carregar()
DESISTENCIA_MS = CONFIG["gerador"]["desistencia_ms"]
X = CONFIG["capacidade"]["x_nominal"]


def atrasos(linhas: list[dict]) -> list[float]:
    return [(l["enviado_ns"] - l["planejado_ns"]) / MS for l in linhas]


# --- destino que nunca responde: modelo aberto (REQ-A01, REQ-A02) e desistencia (REQ-A04) ---

@pytest.fixture(scope="module")
def mudo(tmp_path_factory) -> tuple[ExecucaoK6, chegadas.Lista, list[dict], list[dict]]:
    """200 pagamentos/s por 10 s. O sistema aceita a conexao e ninguem le; as consultas vao a uma porta fechada."""
    trechos = [(0, 10, 200)]
    lista = chegadas.gerar_lista(trechos, 20, 1, 2)
    with socket.socket() as calado, socket.socket() as fechado:
        calado.bind(("127.0.0.1", 0))
        calado.listen(4096)
        fechado.bind(("127.0.0.1", 0))  # sem listen: recusa
        execucao_k6 = rodar_k6(tmp_path_factory.mktemp("mudo"), lista, chegadas.usuarios_virtuais(CONFIG, trechos),
                               "gerador-t1", f"http://127.0.0.1:{calado.getsockname()[1]}/pagamentos",
                               f"http://127.0.0.1:{fechado.getsockname()[1]}/pagamentos/x", preparo_s=8)
    return execucao_k6, lista, *execucao_k6.converter(lista, trechos, "gerador-t1", DESISTENCIA_MS)


def test_req_a01_a02_modelo_aberto_com_destino_que_nao_responde(mudo, capsys):
    _, _, pagamentos, consultas = mudo
    todos = atrasos(pagamentos + consultas)
    with capsys.disabled():
        print(f"\n  destino mudo, 200/s: atraso p99 {percentil(todos, 99):.1f} ms, maximo {max(todos):.1f} ms")
    assert percentil(todos, 99) <= 50


def test_req_a04_desiste_5_s_depois_do_instante_planejado(mudo, capsys):
    _, _, pagamentos, _ = mudo
    esperas = [(p["recebido_ns"] - p["planejado_ns"]) / MS for p in pagamentos]
    with capsys.disabled():
        print(f"\n  desistencia: de {min(esperas):.1f} a {max(esperas):.1f} ms depois do planejado")
    assert {p["resultado"] for p in pagamentos} == {"DESISTIU"}
    assert DESISTENCIA_MS - 2 <= min(esperas) and max(esperas) <= DESISTENCIA_MS + 100


def test_req_a06_toda_linha_da_lista_tem_um_registro_e_so_um(mudo):
    execucao_k6, lista, pagamentos, consultas = mudo
    assert sorted(int(l.split(",")[0]) for l in execucao_k6.linhas) == list(range(len(lista)))
    assert [p["id_pagamento"] for p in pagamentos] == [
        f"gerador-t1-{i:06d}" for i, (_, tipo) in enumerate(lista) if tipo == chegadas.PAGAMENTO]
    assert [c["seq"] for c in consultas] == [i for i, (_, tipo) in enumerate(lista) if tipo == chegadas.CONSULTA]


def test_req_a06_conexao_recusada_e_erro_de_conexao(mudo):
    assert {(c["http"], c["resultado"]) for c in mudo[3]} == {(0, "ERRO_CONEXAO")}


def test_req_a07_o_arquivo_e_do_autor(mudo):
    assert mudo[0].dono == os.getuid()


def test_req_a08_planejado_volta_ao_relogio_monotonico(mudo):
    """Ida (T0_MS) e volta (mediana): planejado_ns = t0Ns + ms da lista."""
    execucao_k6, lista, pagamentos, _ = mudo
    assert chegadas.resumir_relogio(execucao_k6.deslocamentos)["amplitudeMs"] <= 50, "o relogio de parede saltou"
    planejados = [ms for ms, tipo in lista if tipo == chegadas.PAGAMENTO]
    erros = [abs(p["planejado_ns"] - execucao_k6.t0_ns - ms * MS) for p, ms in zip(pagamentos, planejados)]
    assert max(erros) < 5 * MS


# --- servidor que da cada resposta da SPEC 5.3 ---

RESPOSTAS = [  # http e corpo de B; depois, o que tem de ficar gravado
    (200, '{"situacao":"AUTORIZADO"}', (200, "", "", "RESPOSTA")),
    (429, '{"codigo":"SOBRECARGA","cobrado":false}', (429, "SOBRECARGA", "false", "RESPOSTA")),
    (503, '{"codigo":"BULKHEAD_CHEIO","cobrado":false}', (503, "BULKHEAD_CHEIO", "false", "RESPOSTA")),
    (503, '{"codigo":"CIRCUITO_ABERTO","cobrado":false}', (503, "CIRCUITO_ABERTO", "false", "RESPOSTA")),
    (502, '{"codigo":"FALHA_EXTERNA","cobrado":false}', (502, "FALHA_EXTERNA", "false", "RESPOSTA")),
    (202, '{"situacao":"DESCONHECIDO"}', (202, "", "", "RESPOSTA")),
    (500, "<html>erro</html>", (500, "ILEGIVEL", "", "RESPOSTA")),
    (0, "", (0, "", "", "ERRO_CONEXAO")),  # derruba a conexao sem responder
]


@pytest.fixture
def servidor() -> Iterator[ThreadingHTTPServer]:
    """Responde conforme a posicao na lista e anota o que recebeu."""
    recebidos, conexoes = [], []

    class Destino(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self) -> None:
            super().setup()
            conexoes.append(self.client_address)

        def do_POST(self) -> None:
            corpo = self.rfile.read(int(self.headers["Content-Length"])).decode()
            recebidos.append((time.monotonic_ns(), self.request_version, dict(self.headers), corpo))
            http, texto, _ = RESPOSTAS[int(self.headers["X-Id-Pagamento"][-6:]) % len(RESPOSTAS)]
            if http == 0:
                self.close_connection = True
                return
            self.send_response(http)
            self.send_header("Content-Length", str(len(texto)))
            self.end_headers()
            self.wfile.write(texto.encode())

        def log_message(self, *_) -> None:
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Destino)
    http.recebidos, http.conexoes = recebidos, conexoes
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield http
    http.shutdown()
    http.server_close()


def test_req_a04_a05_a06_o_que_o_k6_envia_e_o_que_anota(servidor, tmp_path):
    trechos = [(0, 4, 20)]
    lista = chegadas.gerar_lista(trechos, 0, 3, 0)
    url = f"http://127.0.0.1:{servidor.server_address[1]}/pagamentos"
    k6 = rodar_k6(tmp_path, lista, 5, "r1.adm_blk.SC1-t2", url, url, preparo_s=6)
    pagamentos, consultas = k6.converter(lista, trechos, "r1.adm_blk.SC1-t2", DESISTENCIA_MS)

    # O que foi anotado
    assert consultas == [] and len(pagamentos) == len(lista) > 3 * len(RESPOSTAS)
    for i, p in enumerate(pagamentos):
        assert (p["http"], p["codigo"], p["cobrado"], p["resultado"]) == RESPOSTAS[i % len(RESPOSTAS)][2]

    # O que foi enviado: um pedido por pagamento, inclusive nos que cairam (A nao repete)
    ids = [cabecalhos["X-Id-Pagamento"] for _, _, cabecalhos, _ in servidor.recebidos]
    assert sorted(ids) == [p["id_pagamento"] for p in pagamentos]
    for _, versao, cabecalhos, corpo in servidor.recebidos:
        assert versao == "HTTP/1.1"
        assert "idempotency-key" not in {c.lower() for c in cabecalhos}
        assert corpo == f'{{"idPagamento":"{cabecalhos["X-Id-Pagamento"]}","valorCentavos":1000}}'

    # Conexoes reaproveitadas: 5 usuarios, mais uma conexao nova depois de cada queda
    quedas = sum(p["http"] == 0 for p in pagamentos)
    assert len(servidor.conexoes) <= 5 + quedas

    # Relogio (REQ-A08): a chegada no servidor cai entre o envio e a resposta. O k6 anota em ms inteiros.
    chegou = {cab["X-Id-Pagamento"]: ns for ns, _, cab, _ in servidor.recebidos}
    for p in pagamentos:
        assert p["enviado_ns"] - 2 * MS <= chegou[p["id_pagamento"]] <= p["recebido_ns"] + 2 * MS


# --- validacao do gerador contra C (REQ-A09) ---

def test_req_a09_validacao_do_gerador(imagem_c, tmp_path, capsys):
    """30 s a 0,8x e 60 s a 2,0x direto em C, em modo de drenagem. Os numeros vao para docs/gerador.md."""
    trechos = [(-30, 0, 0.8 * X), (0, 60, 2.0 * X)]
    por_s = CONFIG["gerador"]["consultas_por_s"]
    lista = chegadas.gerar_lista(trechos, por_s, chegadas.semente(CONFIG["semente"], "pagamentos", "gerador"),
                                 chegadas.semente(CONFIG["semente"], "consultas", "gerador"))
    vus = chegadas.usuarios_virtuais(CONFIG, trechos)
    ligar_c(cv=str(CONFIG["adquirente"]["cv"]))
    admin("POST", "/drenar")
    k6 = rodar_k6(tmp_path, lista, vus, "gerador-t1", "http://127.0.0.1:18081/cobrancas",
                  "http://127.0.0.1:18083/saude", preparo_s=CONFIG["tempos_s"]["preparo_partida"])
    esperar(parado, 30)
    pagamentos, consultas = k6.converter(lista, trechos, "gerador-t1", DESISTENCIA_MS)
    em_c = {l["id_pagamento"]: l for l in exportar("chamadas")}

    texto = [f"{vus} usuarios virtuais; {len(k6.linhas)} registros de {len(lista)} envios"]
    fora = []
    for nome, linhas, taxas in (("pagamentos", pagamentos, [t[2] for t in trechos]),
                                ("consultas", consultas, [por_s, por_s])):
        for (inicio, fim, _), taxa in zip(trechos, taxas):
            instantes = sorted(l["enviado_ns"] for l in linhas
                               if l["fase"] == ("aquecimento" if inicio < 0 else "fase1"))
            esperado = taxa * (fim - inicio)
            desvios = (len(instantes) - esperado) / math.sqrt(esperado)
            texto.append(f"{nome} de {inicio} a {fim} s: {len(instantes)}, esperado {esperado:.0f} "
                         f"({desvios:+.2f} desvios)")
            fora += [texto[-1]] if abs(desvios) > 3 else []

    for nome, instantes in (("planejados", [ms for ms, tipo in lista if tipo == 0 and ms >= 0]),
                            ("enviados", sorted(p["enviado_ns"] / MS for p in pagamentos if p["fase"] == "fase1"))):
        intervalos = [b - a for a, b in zip(instantes, instantes[1:])]
        media = statistics.mean(intervalos)
        cv = statistics.pstdev(intervalos) / media
        texto.append(f"intervalos {nome} a 2,0x: media {media:.4f} ms (esperado {1000 / (2 * X):.4f}), cv {cv:.3f}")
        # O cv julga o sorteio, e nao o envio, que ja e julgado pelo atraso (docs/decisoes.md, fase 2)
        reprova = abs(media * 2 * X / 1000 - 1) > 0.05 or (nome == "planejados" and abs(cv - 1) > 0.05)
        fora += [texto[-1]] if reprova else []

    atraso = atrasos([l for l in pagamentos + consultas if l["fase"] == "fase1"])
    texto.append(f"atraso de envio a 2,0x: p50 {percentil(atraso, 50):.1f} ms, p99 {percentil(atraso, 99):.1f} ms, "
                 f"maximo {max(atraso):.1f} ms")

    def diferenca(inicio: str) -> float:
        return statistics.median((p["recebido_ns"] - p[inicio]) / MS
                                 - (em_c[p["id_pagamento"]]["fim_ns"] - em_c[p["id_pagamento"]]["chegada_ns"]) / MS
                                 for p in pagamentos)
    texto.append(f"latencia do k6 menos a de C, mediana: {diferenca('planejado_ns'):.2f} ms desde o planejado, "
                 f"{diferenca('enviado_ns'):.2f} ms desde o envio")

    ida = min(em_c[p["id_pagamento"]]["chegada_ns"] - p["enviado_ns"] for p in pagamentos)
    volta = min(p["recebido_ns"] - em_c[p["id_pagamento"]]["fim_ns"] for p in pagamentos)
    relogio = chegadas.resumir_relogio(k6.deslocamentos)
    texto.append(f"relogio: amplitude do deslocamento {relogio['amplitudeMs']:.3f} ms; "
                 f"desalinhamento entre A e C {(ida - volta) / 2 / MS:.2f} ms")

    na_carga = [(t, uso) for t, uso in k6.cpu if k6.t0_ns <= t <= k6.t0_ns + 60_000 * MS]
    nucleos = 2  # cpuset do gerador: 6-7
    cpu = (na_carga[-1][1] - na_carga[0][1]) * 1000 / (na_carga[-1][0] - na_carga[0][0]) / nucleos * 100
    texto.append(f"k6 a 2,0x: CPU {cpu:.0f}% da cota; memoria maxima {k6.memoria_max_mb:.0f} MB de 2048")
    texto.append(f"resultados: {dict(Counter((l['http'], l['resultado']) for l in pagamentos + consultas))}")
    with capsys.disabled():
        print("\n  " + "\n  ".join(texto))

    assert relogio["amplitudeMs"] <= 50, "o relogio de parede saltou: as medidas nao valem (REQ-A08)"
    assert not fora
    assert len(k6.linhas) == len(lista) and set(em_c) == {p["id_pagamento"] for p in pagamentos}
    assert percentil(atraso, 99) <= 50
    assert abs(diferenca("planejado_ns")) <= 5


# --- o que aparece na tela ---

def test_spec_11_4_o_k6_nao_mostra_resultado_na_tela(tmp_path, capfd):
    lista = chegadas.gerar_lista([(0, 1, 20)], 0, 1, 2)
    fechada = "http://127.0.0.1:1/x"
    rodar_k6(tmp_path, lista, 5, "gerador-t1", fechada, fechada, preparo_s=5)
    assert capfd.readouterr().out == ""


def test_req_a07_k6_que_nao_consegue_comecar_sai_com_erro(tmp_path):
    fechada = "http://127.0.0.1:1/x"
    k6 = execucao.iniciar_k6(CONFIG, tmp_path, 0, 1, "gerador-t1", fechada, fechada, PROJETO)  # sem chegadas.json
    assert k6.wait(60) != 0
