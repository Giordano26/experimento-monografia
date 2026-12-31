"""./exp verificar, a conferencia do inicio da noite e a referencia do fim (SPEC 11.3)."""

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from analise import metricas
from experimento import bateria, configuracao, criterios, maquina
from experimento.bateria import Fim, Parar, Resultado
from experimento.campanha import Campanha, Tentativa
from experimento.execucao import Teste, TesteInterrompido
from experimento.maquina import Item
from experimento.progresso import Painel

LATENCIA = ("base", "S0")  # passo 2
VAZAO = ("blk", "SA1")     # passo 3; repetido no fim da bateria

Medir = Callable[[Tentativa, dict[str, Any]], Mapping[str, float]]


def verificar() -> int:
    """Confere a maquina. Nao le nem escreve na campanha."""
    print("Conferindo a maquina (~30 s)...", flush=True)
    config = configuracao.carregar()
    with Painel("Verificar", config, conta="Itens") as painel:
        painel.fase("conferencia da maquina")
        itens = maquina.conferir(config)
    maquina.mostrar(itens)
    if faltas := maquina.faltas(itens):
        print(_letras_grandes("NÃO RODE") + "\n" + faltas + "\nProximo passo: corrija e rode ./exp verificar de novo.")
        return 1
    print(_letras_grandes("MAQUINA PRONTA") + "\nProximo passo: ./exp status")
    return 0


def medir_do_disco(tentativa: Tentativa, config: dict[str, Any]) -> Mapping[str, float]:
    """As metricas da SPEC 9.2, a partir dos arquivos do teste."""
    return metricas.calcular(metricas.ler_teste(tentativa.pasta), tentativa.manifesto, config)


class Conferencia:
    """A de uma chamada de ./exp bateria."""

    def __init__(self, campanha: Campanha, config: dict[str, Any], qual: int | str, referencias: Mapping[str, float],
                 executar: Callable[[Teste, Path], Any], medir: Medir = medir_do_disco, painel: Painel | None = None) -> None:
        """referencias: as de calibracao.json."""
        self._campanha, self._config, self._qual = campanha, config, qual
        self._referencias, self._executar, self._medir = referencias, executar, medir
        self._painel = painel or Painel()

    def no_inicio(self, bloqueio: Callable[[], str | None], conferir_maquina: Callable[[], list[Item]],
                  parar: Parar) -> tuple[Fim, str] | None:
        """None: pode rodar. bloqueio: por que a liberacao nao vale, ou None."""
        print("\nConferencia do inicio da noite. Passo 1: a maquina.", flush=True)
        self._painel.fase("conferencia da maquina")
        motivo = bloqueio()
        itens = [Item("Hash da configuracao", "mudou" if motivo else "igual ao liberado", "igual ao liberado",
                      motivo is None, motivo or ""), *conferir_maquina()]
        maquina.mostrar(itens)
        if faltas := maquina.faltas(itens):
            return self._nao_rode(faltas)
        if anterior := self._ainda_vale():
            print(_letras_grandes("PODE RODAR") + f"\nSo o passo 1: a conferencia completa das {anterior:%H:%M} "
                  f"tem menos de {criterios.CONFERENCIA_VALE_H} h.", flush=True)
            return None
        for passo, (combinacao, cenario) in enumerate((LATENCIA, VAZAO), start=2):
            if parada := parar():
                return parada
            print(f"Passo {passo}: {combinacao} em {cenario} (~4 min)...", flush=True)
            try:
                feita = self._referencia("ini", combinacao, cenario)
            except (TesteInterrompido, OSError) as erro:
                return self._nao_rode(f"- {combinacao} em {cenario} nao chegou ao fim: {erro}")
            if feita.violacoes:
                return Fim.INVARIANTE, bateria.violacao(feita.manifesto["idTeste"], feita).mensagem
            if problemas := self._problemas(feita):
                return self._nao_rode("\n".join(f"- {combinacao} em {cenario}: {p}" for p in problemas)
                                      + "\nFeche outros programas, reinicie o Windows, espere 5 min e tente de novo. "
                                        "Se repetir, mande esta mensagem no chat.")
        self._campanha.registrar("conferencia", bateria=self._qual)
        print(_letras_grandes("PODE RODAR"), flush=True)
        return None

    def no_fim(self) -> Resultado | None:
        """Repete o passo 3. So muda o fim da bateria se violar uma invariante."""
        combinacao, cenario = VAZAO
        print(f"\nReferencia do fim da noite: {combinacao} em {cenario} (~4 min)...", flush=True)
        violacao, erro = None, None
        try:
            feita = self._referencia("fim", combinacao, cenario)
            if feita.violacoes:
                violacao = bateria.violacao(feita.manifesto["idTeste"], feita)
            elif problemas := self._problemas(feita):
                print("ATENCAO: a maquina mudou durante a noite.\n" + "\n".join(problemas), flush=True)
            else:
                print("Dentro da faixa.", flush=True)
        except (TesteInterrompido, OSError, KeyboardInterrupt) as falha:
            erro = str(falha) or "abortada pelo autor"
            print(f"ATENCAO: a referencia do fim nao foi medida: {erro}", flush=True)
            bateria.recolher(self._campanha)
        self._campanha.registrar("referencia_final", bateria=self._qual, erro=erro)
        return violacao

    def _referencia(self, momento: str, combinacao: str, cenario: str) -> Tentativa:
        uso = f"ref-b{self._qual}-{momento}"
        id_teste = configuracao.id_teste(uso, combinacao, cenario)
        numero, pasta = self._campanha.abrir_conferencia(id_teste)
        self._painel.teste(f"referencia: {combinacao} em {cenario}", na_fila=False)
        self._executar(Teste(uso=uso, n="ref", combinacao=combinacao, cenario=cenario, tentativa=numero,
                             bateria=self._qual if isinstance(self._qual, int) else 0), pasta)
        feita = self._campanha.concluir_conferencia(id_teste, numero)
        if feita.defeito:
            raise OSError(f"{id_teste} mudou no disco logo depois de gravado: {feita.defeito}")
        return feita

    def _problemas(self, feita: Tentativa) -> list[str]:
        return problemas(feita, self._medir(feita, self._config), self._referencias, self._config)

    def _ainda_vale(self) -> datetime | None:
        """A hora da ultima conferencia completa desta bateria, se for recente."""
        horas = [datetime.fromisoformat(e["quando"]) for e in self._campanha.diario()
                 if e["evento"] == "conferencia" and e["bateria"] == self._qual]
        idade = datetime.now().astimezone() - horas[-1] if horas else None
        recente = idade is not None and timedelta(0) <= idade < timedelta(hours=criterios.CONFERENCIA_VALE_H)
        return horas[-1] if recente else None

    def _nao_rode(self, motivo: str) -> tuple[Fim, str]:
        return Fim.NAO_RODE, (f"{_letras_grandes('NÃO RODE')}\n{motivo}\n"
                              f"Proximo passo: corrija e rode ./exp bateria {self._qual} de novo.")


def faixa(combinacao: str, referencias: Mapping[str, float], config: dict[str, Any]) -> tuple[str, float, float, float]:
    """A metrica conferida, o valor da preparacao e os dois limites."""
    limites = config["conferencia"]
    metrica, tolerancia = (("latencia_p50_ms", limites["s0_base_p50_tolerancia"]) if combinacao == LATENCIA[0]
                           else ("vazao_util", limites["sa1_blk_vazao_tolerancia"]))
    valor = referencias[metrica]
    return metrica, valor, valor * (1 - tolerancia), valor * (1 + tolerancia)


def problemas(feita: Tentativa, medidas: Mapping[str, float], referencias: Mapping[str, float],
              config: dict[str, Any]) -> list[str]:
    """O que reprova um teste de referencia. Nunca diz o y (SPEC 11.4)."""
    achados = [] if feita.valida else [f"teste invalido: {bateria.reprovados(feita)}"]
    combinacao = feita.manifesto["combinacao"]
    y_min = config["conferencia"]["s0_base_y_min"]
    if combinacao == LATENCIA[0] and not medidas["y"] >= y_min:
        achados.append(f"menos de {100 * y_min:g}% dos pagamentos deram certo no prazo")
    metrica, _, minimo, maximo = faixa(combinacao, referencias, config)
    if not minimo <= medidas[metrica] <= maximo:
        nome = "latencia p50, em ms," if metrica == "latencia_p50_ms" else "vazao util, em pagamentos/s,"
        achados.append(f"{nome} de {medidas[metrica]:.1f}; a faixa e {minimo:.1f} a {maximo:.1f}")
    return achados


def _letras_grandes(texto: str) -> str:
    borda = "=" * 60
    return f"\n{borda}\n{f'***  {texto}  ***'.center(60).rstrip()}\n{borda}"
