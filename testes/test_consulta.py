"""O fluxo de consultas de ponta a ponta: k6, B e C em conteineres (REQ-A03, REQ-M02)."""

import csv
import io
import json

import pandas as pd

from analise import metricas
from apoio import MS, admin, agenda, esperar, exportar, ligar_b, ligar_c, parado, rodar_k6
from experimento import chegadas, configuracao

CONFIG = configuracao.carregar()
X = CONFIG["capacidade"]["x_nominal"]


def test_req_a03_req_m02_a_consultas_e_gravado_e_a_metrica_sai(imagem_b, tmp_path, capsys):
    """`blk` com C lento (500 ms) o tempo todo: 10 s de aquecimento e 10 s medidos, a 0,8x."""
    trechos = [(-10, 0, 0.8 * X), (0, 10, 0.8 * X)]
    lista = chegadas.gerar_lista(trechos, CONFIG["gerador"]["consultas_por_s"], 1, 2)
    ligar_c(cv=str(CONFIG["adquirente"]["cv"]))
    ligar_b("bulkhead")
    assert admin("POST", "/zerar", porta=18082) == "{}"
    agenda(media_ms=500)

    k6 = rodar_k6(tmp_path, lista, chegadas.usuarios_virtuais(CONFIG, trechos), "r0.blk.SC1-t1",
                  "http://127.0.0.1:18080/pagamentos", "http://127.0.0.1:18080/pagamentos/consulta-fixa",
                  preparo_s=18)
    esperar(parado, 30)
    pagamentos, consultas = k6.converter(lista, trechos, "r0.blk.SC1-t1", CONFIG["gerador"]["desistencia_ms"])
    arquivo = tmp_path / "a_consultas.csv.gz"
    chegadas.gravar_csv(arquivo, chegadas.COLUNAS_CONSULTAS, consultas)

    lidas = pd.read_csv(arquivo)
    planejadas = [i for i, (_, tipo) in enumerate(lista) if tipo == chegadas.CONSULTA]
    assert list(lidas.columns) == chegadas.COLUNAS_CONSULTAS
    assert list(lidas["seq"]) == planejadas

    fracao = metricas.consultas_no_prazo(lidas, (k6.t0_ns, k6.t0_ns + 10_000 * MS), CONFIG["metrica"]["slo_ms"])
    recusados = sum(p["codigo"] == "BULKHEAD_CHEIO" for p in pagamentos)
    latencias = (lidas["recebido_ns"] - lidas["planejado_ns"]) / MS
    with capsys.disabled():
        print(f"\n  a_consultas: {len(lidas)} linhas; http {lidas['http'].value_counts().to_dict()}; "
              f"latencia mediana {latencias.median():.1f} ms, maxima {latencias.max():.1f} ms\n"
              f"  consultas no prazo: {fracao:.4f}; pagamentos recusados pelo bulkhead: {recusados} de {len(pagamentos)}")
    assert recusados > 0, "o bulkhead nao encheu: o teste nao provou nada"
    assert set(lidas["http"]) == {200}
    assert 0 < fracao <= 1

    # As consultas passaram por B e nenhuma chegou a C.
    em_b = list(csv.DictReader(io.StringIO(admin("GET", "/exportar/requisicoes", porta=18082))))
    assert sum(l["tipo"] == "CONSULTA" for l in em_b) == len(planejadas)
    assert {c["id_pagamento"] for c in exportar("chamadas")} <= {p["id_pagamento"] for p in pagamentos}
    assert json.loads(admin("GET", "/estado", porta=18082))["linhasNoBanco"] == len(pagamentos) + 1
