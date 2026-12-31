"""Uma preparacao com tudo simulado: nenhum conteiner, nenhum k6. O unico SIGKILL e em processo filho do teste."""

import dataclasses
import json
import os
import signal
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import bateria_simulada
from bateria_simulada import CONFIG, ETAPAS, RECURSOS, REINICIO_S, SEM_VIOLACAO, T0
from campanha_pronta import PROJETO
from experimento import calibracao, preparacao
from experimento.campanha import Campanha, Tentativa
from experimento.execucao import Teste, TesteEmC
from experimento.maquina import Item
from experimento.progresso import Painel

PREPARAR = lambda _: "preparar"  # noqa: E731
CRITERIOS = bateria_simulada.CRITERIOS | {
    "VAL05": {"ok": True, "valor": [{"n": 5000, "nominal": 0.0, "medido": 0.0, "limite": 0.02}]},
    "VAL06": {"ok": True, "valor": [{"n": 5000, "nominalMs": 105, "medidoMs": 105.4, "limite": 0.03}]}}
SC4 = {"VAL05": {"ok": True, "valor": [{"n": 9000, "nominal": 0.4, "medido": 0.4012, "limite": 0.02}]}}
EM_C = {nome: CRITERIOS[nome] for nome in ("VAL01", "VAL02")} | {
    "VAL11": {"ok": True, "valor": {"amplitudeMs": 0.3, "maiorLacunaS": 1.0}}}

# y previsto na SPEC 11.2 para os testes da preparacao
Y = {("base", "S0"): 1.0, ("base", "SA1"): 0.02, ("base", "SA2"): 0.33, ("base", "SC1"): 0.0, ("base", "SC2"): 1.0,
     ("base", "SC3"): 0.9, ("base", "SC4"): 0.6,
     ("adm+blk+cb+rt", "S0"): 1.0, ("adm+blk+cb+rt", "SA1"): 0.67, ("adm+blk+cb+rt", "SA2"): 0.9,
     ("adm+blk+cb+rt", "SC1"): 0.26, ("adm+blk+cb+rt", "SC2"): 0.25, ("adm+blk+cb+rt", "SC3"): 1.0,
     ("adm+blk+cb+rt", "SC4"): 0.05, ("blk", "SA1"): 0.67, ("blk+rt", "SC4"): 0.76}


class Simulada:
    """O ambiente da preparacao. Os atributos sao os botoes de cada teste."""

    def __init__(self, pasta: Path) -> None:
        self.pasta = pasta
        self.config = CONFIG
        self.projeto = PROJETO
        self.maquina = [Item("Energia", "na tomada", "na tomada", True)]
        self.x = [283.8, 283.2, 284.1]                       # a mediana e 283,8
        self.y: dict[str, float] = {}                        # por id do teste; sem ele, o previsto
        self.invalido: Callable[[Any], bool] = lambda t: False
        self.violacao: Callable[[Any], bool] = lambda t: False
        self.antes: Callable[[Any], None] = lambda t: None   # chamada no comeco de cada teste
        self.gerador = {"cpu": 13.0, "p99": 2.1, "memoria": 1118.0}
        self.testes: list[Any] = []                          # so os deste processo
        self.xs: list[float] = []                            # o x que cada teste com B recebeu
        self.derrubadas = 0

    # --- o que `preparacao.Ambiente` pede ---

    def ambiente(self) -> preparacao.Ambiente:
        return preparacao.Ambiente(
            ler_projeto=lambda: self.projeto, conferir_maquina=lambda: self.maquina,
            versoes=lambda: {"Ubuntu": "24.04.5 LTS"}, executar=self._executar, executar_em_c=self._executar_em_c,
            executar_e_cair=self._executar_e_cair, derrubar=self._derrubar, medir=self.medir)

    def _derrubar(self) -> None:
        self.derrubadas += 1

    def _comecar(self, teste: Any) -> None:
        self.testes.append(teste)
        self.antes(teste)

    def _executar(self, teste: Teste, x: float, pasta: Path) -> None:
        self._comecar(teste)
        self.xs.append(x)
        (pasta / "recursos.csv.gz").write_bytes(RECURSOS)
        criterios = CRITERIOS | (SC4 if teste.cenario == "SC4" else {})
        self._manifesto(teste, pasta, criterios, "VAL03", {
            "combinacao": teste.combinacao, "cenario": teste.cenario, "reiniciouB": teste.reinicia,
            "duracaoS": ETAPAS | {"reinicio": REINICIO_S if teste.reinicia else 0.0}})

    def _executar_em_c(self, teste: TesteEmC, pasta: Path) -> None:
        self._comecar(teste)
        conclusoes = 566.0 if teste.drenando else self.x[int(teste.id[-1]) - 1]
        g = self.gerador
        self._manifesto(teste, pasta, EM_C, "VAL12", {"medidas": {
            "envios": 41160, "atraso_p50_ms": 0.5, "atraso_p99_ms": g["p99"], "atraso_max_ms": 38.4,
            "conclusoes_por_s": conclusoes, "cpu_pct": {"gerador": g["cpu"], "adquirente": 20.0},
            "memoria_max_mb": {"gerador": g["memoria"], "adquirente": 2269.0}}})

    def _executar_e_cair(self, teste: Teste, x: float, pasta: Path, anotar: Callable[[], None]) -> None:
        (pasta / "a_pagamentos.csv.gz").write_text("pela metade")
        anotar()
        os.kill(os.getpid(), signal.SIGKILL)

    def _manifesto(self, teste: Any, pasta: Path, criterios: dict, reprova: str, resto: dict) -> None:
        valido = not self.invalido(teste)
        (pasta / "manifesto.json").write_text(json.dumps({
            "idTeste": teste.id, "tentativa": teste.tentativa, "t0Ns": T0,
            "relogioParede": datetime.now().astimezone().isoformat(timespec="microseconds"),
            "validade": {"valido": valido, "alertas": [], "criterios": criterios | {
                reprova: {"ok": valido, "valor": 0.5}}},
            "invariantes": SEM_VIOLACAO | ({"duplicidade": 1} if self.violacao(teste) else {})} | resto))

    def medir(self, tentativa: Tentativa, _: dict) -> dict[str, float]:
        m = tentativa.manifesto
        y = self.y.get(m["idTeste"], Y[m["combinacao"], m["cenario"]])
        return {"y": y, "r": 0.1, "pool_cheio": 0.0, "latencia_p50_ms": 110.0, "vazao_util": 280.0,
                "fila_b_max": 12, "fila_c_max": 34}

    # --- comandos ---

    def comecar(self, do_zero: bool = False, ler: Callable[[str], str] = PREPARAR) -> bool:
        return preparacao.comecar(self.pasta, self.config, self.projeto, do_zero, ler)

    def rodar(self) -> int:
        """./exp preparar inteiro, com o vigia, menos a confirmacao no terminal."""
        return preparacao.com_vigia(lambda: preparacao.rodar(self.pasta, self.config, self.ambiente()),
                                    self.campanha, espera_s=0)

    def rodar_aqui(self, painel: Painel | None = None) -> int:
        """Sem vigia, neste processo: para os testes que nao chegam a queda, ou que ja passaram dela."""
        return preparacao.rodar(self.pasta, self.config, self.ambiente(), painel)

    def ja_caiu(self) -> None:
        """Anota a queda do passo 6, para a preparacao terminar sem SIGKILL."""
        self.campanha.registrar(calibracao.EVENTO_QUEDA, teste=calibracao.TESTE_DA_QUEDA.id, gravadas=[])

    @property
    def campanha(self) -> Campanha:
        return calibracao.campanha_da_preparacao(self.pasta, self.config)

    @property
    def relatorio(self) -> str:
        return (self.pasta / "relatorios" / "preparacao.md").read_text(encoding="utf-8")

    @property
    def calibracao(self) -> dict:
        return json.loads((self.pasta / "calibracao.json").read_text(encoding="utf-8"))

    def mudar_projeto(self, **campos: Any) -> None:
        self.projeto = dataclasses.replace(self.projeto, **campos)

    def tentativas(self, id_teste: str) -> list[int]:
        return [t.numero for t in self.campanha.tentativas(id_teste)]
