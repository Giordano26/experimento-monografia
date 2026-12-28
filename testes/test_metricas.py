"""Metricas da SPEC 9.2, com linhas escritas a mao."""

import pandas as pd
import pytest

from analise import metricas
from experimento import chegadas

MS = 1_000_000
T0 = 5_000_000_000_000


def consulta(planejado_ms: float, espera_ms: float, http: int = 200, atraso_ms: float = 0) -> dict:
    planejado = T0 + int(planejado_ms * MS)
    return {"seq": 0, "fase": "fase1", "planejado_ns": planejado, "enviado_ns": planejado + int(atraso_ms * MS),
            "recebido_ns": planejado + int(espera_ms * MS), "http": http, "resultado": "RESPOSTA"}


def no_prazo(*linhas: dict) -> float:
    return metricas.consultas_no_prazo(pd.DataFrame(linhas), (T0, T0 + 10_000 * MS), slo_ms=1000)


def test_req_m02_so_conta_200_em_ate_1_s():
    assert no_prazo(consulta(0, 3), consulta(1, 1000), consulta(2, 1000.001), consulta(3, 3, http=429),
                    consulta(4, 5000, http=0)) == pytest.approx(2 / 5)


def test_req_m02_o_prazo_conta_do_planejado_e_nao_do_envio():
    assert no_prazo(consulta(0, 1100, atraso_ms=200)) == 0


def test_req_m01_req_m02_a_janela_e_pelo_instante_planejado():
    # Fora: uma do aquecimento e uma no instante final. Dentro: a que termina depois da janela.
    assert no_prazo(consulta(-1, 3, http=429), consulta(10_000, 3, http=429), consulta(9_999, 500)) == 1


def test_req_m02_le_o_arquivo_a_consultas(tmp_path):
    arquivo = tmp_path / "a_consultas.csv.gz"
    chegadas.gravar_csv(arquivo, chegadas.COLUNAS_CONSULTAS, [consulta(0, 3), consulta(1, 3, http=503)])
    assert metricas.consultas_no_prazo(pd.read_csv(arquivo), (T0, T0 + MS * 10), slo_ms=1000) == 0.5
