"""./exp preparar: os 7 passos da SPEC 11.1, a queda de proposito e o vigia que refaz a chamada."""

import contextlib
import dataclasses
import json
import multiprocessing
import os
import signal
import sys
import threading
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from experimento import (bateria, calibracao, configuracao, criterios, execucao, liberacao, maquina, plano,
                         relatorio_preparacao, travas)
from experimento.calibracao import EVENTO_QUEDA, TESTE_DA_QUEDA
from experimento.campanha import Campanha, Tentativa
from experimento.execucao import Teste, TesteEmC, TesteInterrompido
from experimento.liberacao import CALIBRACAO, PLANO, Projeto
from experimento.maquina import Item
from experimento.progresso import Painel
from experimento.travas import Recusa

DO_ZERO = "./exp preparar --do-zero"
MOSTRA_O_CURSOR = "\x1b[?25h"


@dataclass(frozen=True)
class Ambiente:
    """Tudo que toca em conteiner, k6, git ou Windows. Nos testes, e simulado."""
    ler_projeto: Callable[[], Projeto]
    conferir_maquina: Callable[[], list[Item]]
    versoes: Callable[[], dict[str, str]]
    executar: Callable[[Teste, float, Path], Any]                               # teste, x, pasta
    executar_em_c: Callable[[TesteEmC, Path], Any]
    executar_e_cair: Callable[[Teste, float, Path, Callable[[], None]], None]   # a ultima anota a queda. Nao volta
    derrubar: Callable[[], None]
    medir: calibracao.Medir


class _Parou(Exception):
    """A preparacao nao pode seguir. A mensagem vai para a tela e para o topo do relatorio."""

    def __init__(self, motivo: str, deixa_conteineres: bool = False) -> None:
        super().__init__(motivo)
        self.deixa_conteineres = deixa_conteineres


def comando(do_zero: bool) -> int:
    config = configuracao.carregar()
    pasta = configuracao.pasta_da_campanha(config)
    if not comecar(pasta, config, liberacao.ler_projeto(config), do_zero):
        return 0
    painel = Painel("Preparacao", config, rodape="Ctrl+C: para depois do teste atual")
    return com_vigia(lambda: rodar(pasta, config, ambiente_real(pasta, config, painel), painel),
                     calibracao.campanha_da_preparacao(pasta, config), criterios.PREPARACAO_VIGIA_ESPERA_S)


def ambiente_real(pasta: Path, config: dict[str, Any], painel: Painel) -> Ambiente:
    def executar(teste: Teste, x: float, pasta_do_teste: Path) -> None:
        execucao.executar(teste, config, x, pasta_do_teste, painel=painel)

    def executar_e_cair(teste: Teste, x: float, pasta_do_teste: Path, anotar: Callable[[], None]) -> None:
        cair_no_meio(lambda: executar(teste, x, pasta_do_teste), meio_do_teste_s(pasta, config, teste), anotar)

    return Ambiente(
        ler_projeto=lambda: liberacao.ler_projeto(config), conferir_maquina=lambda: maquina.conferir(config),
        versoes=maquina.versoes, executar=executar,
        executar_em_c=lambda teste, pasta_do_teste: execucao.executar_em_c(teste, config, pasta_do_teste, painel=painel),
        executar_e_cair=executar_e_cair, derrubar=lambda: execucao.derrubar(config), medir=calibracao.medir_do_disco)


def cair_no_meio(executar: Callable[[], None], espera_s: float, anotar: Callable[[], None],
                 projeto: str = execucao.PROJETO) -> None:
    """Depois de `espera_s`, mata os conteineres e este processo. So volta se `executar` acabar antes."""
    def cair() -> None:
        anotar()
        execucao.matar_sem_esperar(projeto)
        os.kill(os.getpid(), signal.SIGKILL)

    relogio = threading.Timer(espera_s, cair)
    relogio.daemon = True
    relogio.start()
    try:
        executar()
    finally:
        relogio.cancel()


def meio_do_teste_s(pasta: Path, config: dict[str, Any], teste: Teste) -> float:
    """Do comeco do teste ate a metade da carga. O reinicio de B foi medido no passo 4."""
    lidas = calibracao.ler(calibracao.campanha_da_preparacao(pasta, config), config)
    previsao = config["previsao_s"]
    reinicio = calibracao.duracoes_s(lidas).get("reinicio", previsao["reinicio"])
    return (reinicio + previsao["zeragem"] + config["tempos_s"]["aquecimento"]
            + config["cenarios"][teste.cenario]["fases"][-1][1] / 2)


# --- comecar, continuar e recomecar (REQ-P06) ---

def comecar(pasta: Path, config: dict[str, Any], projeto: Projeto, do_zero: bool,
            ler: Callable[[str], str] = travas.ler_do_terminal) -> bool:
    """Confere se pode, pede a confirmacao e deixa a pasta pronta. False: ja esta completa."""
    completa = liberacao.preparacao_concluida(pasta) is not None
    if liberacao.liberada(pasta) and (do_zero or not completa):
        raise Recusa("Nada foi feito: a campanha ja foi liberada, e a preparacao dela nao pode mudar (REQ-P06).\n"
                     "Proximo passo: ./exp status")
    if completa and not do_zero:
        print(f"A preparacao ja terminou. Nada foi feito.\nRelatorio: {relatorio_preparacao.arquivo(pasta)}\n"
              "Proximo passo: ./exp status")
        return False
    if projeto.sem_registro:
        raise Recusa("Nada foi feito: ha mudanca que o git nao registrou.\n" + _lista(projeto.sem_registro)
                     + "\nProximo passo: registre ou desfaca, e rode o mesmo comando de novo.")
    iniciada = (pasta / CALIBRACAO).exists() or (pasta / "preparacao").exists()
    if iniciada and not do_zero and (mudou := _mudou(pasta, config, projeto)):
        raise Recusa("Nada foi feito: isto mudou desde o inicio da preparacao, e o que ja foi medido nao serve mais.\n"
                     f"{_lista(mudou)}\nProximo passo: desfaca a mudanca, ou rode {DO_ZERO}")
    travas.confirmar("preparar", "A preparacao leva cerca de 1,5 h. Nao use o computador enquanto roda.\n"
                                 "No passo 6, o programa se derruba de proposito e volta sozinho.", ler)
    if do_zero and iniciada:
        print(f"A preparacao anterior foi guardada em {_guardar(pasta)}", flush=True)
    if not (pasta / CALIBRACAO).exists():
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / PLANO).write_text(plano.para_csv(plano.gerar(config)), encoding="utf-8")
        _campanha(pasta, config).gravar_json(CALIBRACAO, {
            "completa": False, "commit": projeto.commit, "sha256": dict(projeto.sha256),
            "imagens": dict(projeto.imagens)})
    return True


def _mudou(pasta: Path, config: dict[str, Any], projeto: Projeto) -> list[str]:
    if not (pasta / CALIBRACAO).exists():
        return [f"{CALIBRACAO} sumiu: um recomeco foi interrompido no meio"]
    do_inicio = _ler_calibracao(pasta)
    mudou = liberacao.arquivos_e_imagens_mudados(projeto, do_inicio)
    if projeto.commit != do_inicio["commit"]:
        mudou.append(f"commit: era {do_inicio['commit'][:12]}, agora e {projeto.commit[:12]}")
    if (pasta / PLANO).read_text(encoding="utf-8") != plano.para_csv(plano.gerar(config)):
        mudou.append(PLANO)
    return mudou


def _guardar(pasta: Path) -> Path:
    """Move, e nao apaga. calibracao.json vai primeiro: sem ela, uma queda no meio nao deixa aproveitar o resto."""
    destino = pasta / "preparacao-anterior" / datetime.now().strftime("%Y%m%d-%H%M%S")
    destino.mkdir(parents=True)
    for origem in (pasta / CALIBRACAO, pasta / PLANO, pasta / "preparacao", relatorio_preparacao.arquivo(pasta)):
        if origem.exists():
            os.rename(origem, destino / origem.name)
    return destino


def _campanha(pasta: Path, config: dict[str, Any]) -> Campanha:
    return Campanha(pasta, config["limites"]["max_refacoes"])


def _ler_calibracao(pasta: Path) -> dict[str, Any]:
    return json.loads((pasta / CALIBRACAO).read_text(encoding="utf-8"))


# --- vigia (REQ-P04) ---

def com_vigia(rodar_: Callable[[], int], campanha: Campanha, espera_s: float) -> int:
    """Roda a preparacao em outro processo e, se ele se matar no passo 6, refaz a chamada uma vez.

    Este processo fica no terminal com a trava de instancia unica. Qualquer outra morte nao e refeita.
    """
    antes = signal.signal(signal.SIGINT, signal.SIG_IGN)  # o Ctrl+C e com quem roda
    try:
        codigo = _em_outro_processo(rodar_)
        eventos = campanha.diario()
        if codigo == -signal.SIGKILL and eventos and eventos[-1]["evento"] == EVENTO_QUEDA:
            print("\nO programa se derrubou, como previsto no passo 6. O vigia refaz a chamada.", flush=True)
            time.sleep(espera_s)
            codigo = _em_outro_processo(rodar_)
    finally:
        signal.signal(signal.SIGINT, antes)
    if codigo < 0:
        print(f"\nA preparacao morreu com o sinal {-codigo}, e isso nao era esperado.\n"
              "Proximo passo: rode ./exp preparar de novo. Ela continua de onde parou.", file=sys.stderr, flush=True)
        return 1
    return codigo


def _em_outro_processo(rodar_: Callable[[], int]) -> int:
    """O codigo de saida; negativo se morreu com um sinal."""
    filho = multiprocessing.get_context("fork").Process(target=lambda: sys.exit(rodar_()))
    filho.start()
    filho.join()
    if filho.exitcode < 0 and sys.stdout.isatty():
        print(MOSTRA_O_CURSOR, end="", flush=True)  # o painel o esconde, e quem morre com um sinal nao o devolve
    return filho.exitcode


# --- os passos ---

def rodar(pasta: Path, config: dict[str, Any], amb: Ambiente, painel: Painel | None = None) -> int:
    """Faz o que falta. Termine ou pare, gera o relatorio (REQ-P06)."""
    campanha = calibracao.campanha_da_preparacao(pasta, config)
    motivo, deixa_conteineres = None, False
    painel = painel or Painel()
    with painel, travas.CtrlC(painel.avisar) as ctrl_c:
        try:
            _Preparacao(pasta, config, amb, campanha, ctrl_c, painel).rodar()
        except _Parou as parou:
            motivo, deixa_conteineres = str(parou), parou.deixa_conteineres
        except KeyboardInterrupt:
            motivo = "abortada por voce. Proximo passo: ./exp preparar"
        except Exception as erro:
            if not isinstance(erro, (TesteInterrompido, OSError)):
                traceback.print_exc()
            motivo, deixa_conteineres = f"{erro}\nProximo passo: corrija a causa e rode ./exp preparar", True
        with contextlib.suppress(OSError):  # com o disco cheio, a mensagem ainda tem de chegar a tela
            campanha.registrar("fim", motivo=motivo)
        if not deixa_conteineres:
            painel.fase("limpeza")
            try:
                amb.derrubar()
            except TesteInterrompido as erro:
                print(f"ATENCAO: nao consegui remover os conteineres: {erro}", flush=True)
    print("\nA preparacao terminou." if motivo is None else f"\nA preparacao parou: {motivo}", flush=True)
    print(f"Relatorio: {relatorio_preparacao.gravar(pasta, config, amb.ler_projeto(), amb.medir)}", flush=True)
    if motivo is None:
        print("O programa so mediu. Proximo passo: mande o relatorio para revisao.", flush=True)
    return 0 if motivo is None else 1


class _Preparacao:
    """Uma chamada. O que ja foi feito vem sempre do disco (REQ-E02)."""

    def __init__(self, pasta: Path, config: dict[str, Any], amb: Ambiente, campanha: Campanha,
                 ctrl_c: travas.CtrlC, painel: Painel) -> None:
        self._pasta, self._config, self._amb = pasta, config, amb
        self._campanha, self._ctrl_c, self._painel = campanha, ctrl_c, painel
        self._anterior: Teste | None = None  # o ultimo com B, nesta chamada
        self._posicao = 0

    def rodar(self) -> None:
        for id_, tentativas in self._ler().items():
            for t in tentativas:
                self._conferir_invariantes(id_, t)
        self._campanha.registrar("inicio")
        self._por_na_fila()
        self._painel.fase("limpeza")
        bateria.recolher(self._campanha)
        self._amb.derrubar()

        print("Passo 1 de 7: a maquina (~30 s).", flush=True)
        self._passo_da_maquina()
        self._passo("Passo 2 de 7: o gerador", calibracao.testes_do_gerador(self._config))
        x = self._passo_da_capacidade()
        self._passo("Passo 4 de 7: ensaio completo", calibracao.testes_do_ensaio(), x)
        self._passo("Passo 5 de 7: variacao normal",
                    [t for grupo in criterios.PREPARACAO_GRUPOS for t in calibracao.testes_de_variacao(grupo)], x)
        self._passo_da_queda(x)
        print("\nPasso 7 de 7: contas e relatorio.", flush=True)
        self._concluir()

    def _passo_da_maquina(self) -> None:
        self._painel.fase("conferencia da maquina")
        itens = self._amb.conferir_maquina()
        maquina.mostrar(itens)
        self._campanha.registrar("maquina", versoes=self._amb.versoes(), itens=[dataclasses.asdict(i) for i in itens])
        if faltas := maquina.faltas(itens):
            raise _Parou(f"a maquina nao esta pronta para medir.\n{faltas}\n"
                         "Proximo passo: corrija e rode ./exp preparar")

    def _passo_da_capacidade(self) -> float:
        testes = calibracao.testes_de_capacidade(self._config)
        self._passo("Passo 3 de 7: capacidade de C", testes)
        lidas = self._ler()
        if faltam := calibracao.faltam(lidas, [t.id for t in testes]):
            raise _Parou(f"sem medida valida de x em {', '.join(faltam)}. Os passos seguintes usam o x medido.\n"
                         "Proximo passo: ache a causa e rode ./exp preparar. So o que falta e refeito.")
        medidas = calibracao.medidas_de_x(lidas, self._config)
        self._gravar_calibracao({"x": calibracao.x_adotado(medidas), "medidasX": medidas})
        return configuracao.x_em_uso(self._config, self._pasta / CALIBRACAO)

    def _passo_da_queda(self, x: float) -> None:
        nome = "Passo 6 de 7: queda e retomada"
        if not any(e["evento"] == EVENTO_QUEDA for e in self._campanha.diario()):
            print(f"\n{nome}. O programa vai se derrubar no meio deste teste.", flush=True)
            self._parar_se_preciso()
            numero, pasta = self._campanha.abrir(TESTE_DA_QUEDA.id)
            gravadas = [f"{id_}/{t.pasta.name}" for id_, ts in self._ler().items() for t in ts if t.manifesto]
            teste = dataclasses.replace(TESTE_DA_QUEDA, tentativa=numero)
            self._mostrar(TESTE_DA_QUEDA, numero)
            self._amb.executar_e_cair(teste, x, pasta, lambda: self._campanha.registrar(
                EVENTO_QUEDA, teste=teste.id, gravadas=gravadas))
            raise _Parou("a queda de proposito nao aconteceu.\nProximo passo: mande esta mensagem no chat",
                         deixa_conteineres=True)
        self._passo(nome, [TESTE_DA_QUEDA], x)

    def _concluir(self) -> None:
        lidas = self._ler()
        if faltam := calibracao.faltam(lidas, calibracao.obrigatorios(self._config)):
            raise _Parou(f"sem medida valida em {', '.join(faltam)}.\n"
                         "Proximo passo: ache a causa e rode ./exp preparar. So o que falta e refeito.")
        self._gravar_calibracao(calibracao.calcular(lidas, self._config, self._amb.medir) | {"completa": True})

    # --- um passo e um teste ---

    def _passo(self, nome: str, testes: Sequence[Teste | TesteEmC], x: float | None = None) -> None:
        """Roda os que nao tem tentativa valida. Os invalidos sao refeitos no fim do passo (REQ-P05)."""
        print(f"\n{nome}", flush=True)
        obrigatorios = calibracao.obrigatorios(self._config)
        maximo = {}
        for t in testes:  # quem falta e ja gastou as duas ganha mais uma por chamada (REQ-P06)
            feitas = self._contadas(t.id)
            maximo[t.id] = max(criterios.PREPARACAO_TENTATIVAS, feitas + 1 if t.id in obrigatorios else 0)
        while passada := [t for t in testes if calibracao.valida(self._campanha.tentativas(t.id)) is None
                          and self._contadas(t.id) < maximo[t.id]]:
            for t in passada:
                self._rodar_teste(t, x)

    def _contadas(self, id_teste: str) -> int:
        return sum(t.conta for t in self._campanha.tentativas(id_teste))

    def _rodar_teste(self, teste: Teste | TesteEmC, x: float | None) -> None:
        self._parar_se_preciso()
        refacao = self._contadas(teste.id) > 0
        numero, pasta = self._campanha.abrir(teste.id)
        print(f"{teste.id}, tentativa {numero}...", flush=True)
        self._campanha.registrar("comeco", teste=teste.id, tentativa=numero)
        self._mostrar(teste, numero)
        if isinstance(teste, TesteEmC):
            self._amb.executar_em_c(dataclasses.replace(teste, tentativa=numero), pasta)
        else:
            reinicia = refacao or self._anterior is None or self._anterior.combinacao != teste.combinacao
            self._posicao = 1 if reinicia else self._posicao + 1
            self._amb.executar(dataclasses.replace(
                teste, tentativa=numero, reinicia=reinicia, posicao_na_combinacao=self._posicao,
                teste_anterior=self._anterior.id if self._anterior else None), x, pasta)
            self._anterior = teste
        feita = self._campanha.concluir(teste.id, numero)
        self._painel.terminou(feita.valida)
        if feita.defeito:
            raise OSError(f"{teste.id} mudou no disco logo depois de gravado: {feita.defeito}")
        self._conferir_invariantes(teste.id, feita)
        if not feita.valida:
            print(f"    INVALIDO: {bateria.reprovados(feita)}", flush=True)

    def _mostrar(self, teste: Teste | TesteEmC, tentativa: int) -> None:
        self._por_na_fila(teste)
        nome = teste.id if isinstance(teste, TesteEmC) else f"{teste.combinacao} em {teste.cenario}"
        self._painel.teste(nome + (f", tentativa {tentativa}" if tentativa > 1 else ""))

    def _por_na_fila(self, atual: Teste | TesteEmC | None = None) -> None:
        """Conta ao painel quantos acabaram e quanto deve levar cada um que falta. O atual vem primeiro."""
        lidas = self._ler()
        todos = calibracao.todos_os_testes(self._config)
        faltam = [t for t in todos if t.id != getattr(atual, "id", None) and calibracao.valida(lidas[t.id]) is None
                  and sum(a.conta for a in lidas[t.id]) < criterios.PREPARACAO_TENTATIVAS]
        fila = ([atual] if atual else []) + faltam
        validos = [a.manifesto for ts in lidas.values() for a in ts if a.valida and "duracaoS" in a.manifesto]
        self._painel.fila(len(todos) - len(fila), [
            calibracao.previsto_em_c_s(t, self._config) if isinstance(t, TesteEmC) else bateria.previsto_s(
                validos, {}, self._config, t.cenario, reinicia=antes is None or antes.combinacao != t.combinacao)
            for antes, t in zip([None, *(t if isinstance(t, Teste) else None for t in fila)], fila)])

    def _parar_se_preciso(self) -> None:
        if self._ctrl_c.pedido:
            raise _Parou("pausada por voce.\nProximo passo: ./exp preparar")
        projeto = self._amb.ler_projeto()
        if mudou := _mudou(self._pasta, self._config, projeto) + list(projeto.sem_registro):
            raise _Parou(f"o projeto mudou durante a preparacao.\n{_lista(mudou)}\n"
                         f"Proximo passo: desfaca a mudanca e rode ./exp preparar, ou rode {DO_ZERO}")

    def _conferir_invariantes(self, id_teste: str, tentativa: Tentativa) -> None:
        if tentativa.violacoes:
            raise _Parou(f"DEFEITO DE CODIGO em {id_teste}, tentativa {tentativa.numero}: {tentativa.violacoes}.\n"
                         "Proximo passo: mande o relatorio no chat. Depois da correcao, ./exp construir e "
                         f"{DO_ZERO}", deixa_conteineres=True)

    def _ler(self) -> dict[str, list[Tentativa]]:
        return calibracao.ler(self._campanha, self._config)

    def _gravar_calibracao(self, novos: Mapping[str, Any]) -> None:
        _campanha(self._pasta, self._config).gravar_json(CALIBRACAO, _ler_calibracao(self._pasta) | dict(novos))


def _lista(itens: Sequence[str]) -> str:
    return "\n".join(f"- {item}" for item in itens)
