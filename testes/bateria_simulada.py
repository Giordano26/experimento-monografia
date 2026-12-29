"""Executor simulado: faz o papel de execucao.executar sem conteiner nenhum.

Tambem e um programa: `python testes/bateria_simulada.py PASTA` roda a bateria 1 simulada, para o teste das quedas.
"""

import gzip
import json
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from experimento import bateria, configuracao, plano
from experimento.campanha import Campanha
from experimento.execucao import Teste

CONFIG = configuracao.carregar()
PLANO = plano.gerar(CONFIG)
SEM_VIOLACAO = {"duplicidade": 0, "falsoNaoCobrado": 0}
ETAPAS = {"zeragem": 5.0, "carga": 156.0, "drenagem": 12.0, "exportacao": 7.0}  # 180 s
REINICIO_S = 75.0
T0 = 1_000 * 10**9
RECURSOS = gzip.compress("\n".join(
    ["t_ns,processo,cpu_pct_da_cota,memoria_mb,deslocamento_ns"]
    + [f"{T0 + s * 10**9},{parte},{cpu},{mb},0" for s in (-20, 10, 20)
       for parte, cpu, mb in (("gateway", 40, 1200), ("adquirente", 30, 2300), ("gerador", 20, 900),
                              ("postgres", 10, 400))]).encode())
CRITERIOS = {"VAL01": {"ok": True, "valor": 0}, "VAL02": {"ok": True, "valor": {"p99Ms": 12.0, "maxMs": 40.0}},
             "VAL09": {"ok": True, "valor": 0.0},
             "VAL11": {"ok": True, "valor": {"amplitudeMs": 0.4, "desalinhamentoMs": 0.5, "maiorLacunaS": 1.0}},
             "VAL14": {"ok": True, "valor": {"amostrado": 30.0, "dosRegistros": 30.2}}}


class Executor:
    """`invalido` e `violacao` recebem o teste. `agora_s` anda com a duracao simulada."""

    def __init__(self, invalido: Callable[[Teste], bool] = lambda t: False,
                 violacao: Callable[[Teste], bool] = lambda t: False, pausa_s: float = 0) -> None:
        self.testes: list[Teste] = []
        self.agora_s = 0.0
        self._invalido, self._violacao, self._pausa_s = invalido, violacao, pausa_s

    def __call__(self, teste: Teste, pasta: Path) -> None:
        self.testes.append(teste)
        for nome in ("a_pagamentos.csv.gz", "b_requisicoes.csv.gz", "c_chamadas.csv.gz"):
            (pasta / nome).write_text(f"{nome} de {teste.id}, tentativa {teste.tentativa}\n" * 50)
            time.sleep(self._pausa_s)
        (pasta / "recursos.csv.gz").write_bytes(RECURSOS)
        valido = not self._invalido(teste)
        duracao = ETAPAS | {"reinicio": REINICIO_S if teste.reinicia else 0.0}
        self.agora_s += sum(duracao.values())
        manifesto: dict[str, Any] = {
            "idTeste": teste.id, "tentativa": teste.tentativa, "combinacao": teste.combinacao,
            "cenario": teste.cenario, "t0Ns": T0,
            "relogioParede": datetime.now().astimezone().isoformat(timespec="microseconds"),
            "reiniciouB": teste.reinicia, "duracaoS": duracao,
            "validade": {"valido": valido, "alertas": [],
                         "criterios": CRITERIOS | {"VAL03": {"ok": valido, "valor": 0.5}}},
            "invariantes": SEM_VIOLACAO | ({"duplicidade": 1} if self._violacao(teste) else {})}
        (pasta / "manifesto.json").write_text(json.dumps(manifesto))
        time.sleep(self._pausa_s)


def rodar(pasta: Path, qual: int | str, executor: Callable[[Teste, Path], object], testes: list = PLANO,
          limite_s: float = 1e9, decorrido_s: Callable[[], float] = lambda: 0.0,
          derrubar: Callable[[], None] = lambda: None) -> bateria.Resultado:
    campanha = Campanha(pasta, CONFIG["limites"]["max_refacoes"])
    return bateria.rodar(campanha, qual, testes, CONFIG, executor, derrubar, {}, limite_s, decorrido_s)


def invalido_na_primeira(teste: Teste) -> bool:
    return teste.ordem % 20 == 0 and teste.tentativa == 1


if __name__ == "__main__":
    print("pronto", flush=True)
    resultado = rodar(Path(sys.argv[1]), 1, Executor(invalido=invalido_na_primeira, pausa_s=0.01))
    sys.exit(0 if resultado.fim is bateria.Fim.TERMINOU else 1)
