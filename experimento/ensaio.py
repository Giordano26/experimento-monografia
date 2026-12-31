"""./exp ensaio: seis testes curtos, que conferem tudo de ponta a ponta. Nao vale como dado (SPEC 11)."""

import copy
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from analise import metricas
from experimento import bateria, configuracao, criterios, execucao
from experimento.progresso import Painel

SAIDA = configuracao.RAIZ / "saida" / "ensaio"  # fora de campanha/ e do git
CATEGORIAS = ("SUCESSO", "SUCESSO_TARDIO", "RECUSA_ADMISSAO", "RECUSA_BULKHEAD", "RECUSA_CIRCUITO",
              "FALHA_INFORMADA", "DESCONHECIDO", "SEM_RESPOSTA")


def comando() -> int:
    """Roda o ensaio. 0 so se os seis testes valem e nenhuma invariante foi violada."""
    config = configuracao.carregar()
    pasta = SAIDA / datetime.now().strftime("%Y%m%d-%H%M%S")
    pasta.mkdir(parents=True)
    deu_certo = rodar(config, pasta)
    execucao.derrubar(config)  # se o ensaio for interrompido, nao chega aqui: os logs dos conteineres ajudam
    print(f"\nArquivos em {pasta}. Nao vale como dado.")
    return 0 if deu_certo else 1


def encurtar(config: dict[str, Any]) -> dict[str, Any]:
    """O config.yml com aquecimento, janela e volta de 10 s. Carga e estado de C nao mudam."""
    etapa = criterios.ENSAIO_ETAPA_S
    config = copy.deepcopy(config)
    tempos = config["tempos_s"]
    tempos["preparo_partida"] += etapa - tempos["aquecimento"]  # o tempo que o k6 tem para subir fica igual
    tempos["aquecimento"] = etapa
    for nome in criterios.ENSAIO_CENARIOS:
        cenario = config["cenarios"][nome]
        fim = etapa
        if "recuperacao_de" in cenario:
            cenario["recuperacao_de"], fim = etapa, 2 * etapa
        if "c" in cenario:
            cenario["c"]["ate"] = etapa
        cenario["fases"] = [[0, fim, cenario["fases"][0][2]]]
        cenario["coorte"] = [0, etapa]
    return config


def rodar(config: dict[str, Any], pasta: Path, executar: Callable[..., dict[str, Any]] = execucao.executar) -> bool:
    """Cada teste em sua pasta. Invalido nao para o ensaio; violacao de invariante para (REQ-M04)."""
    config = encurtar(config)
    x = configuracao.x_em_uso(config, None)
    comeco = time.monotonic()
    feitos, resumos, anterior = [], [], None
    testes = [(combinacao, posicao, cenario) for combinacao in criterios.ENSAIO_COMBINACOES
              for posicao, cenario in enumerate(criterios.ENSAIO_CENARIOS, start=1)]
    previstos = [bateria.previsto_s([], {}, config, cenario, posicao == 1) for _, posicao, cenario in testes]
    with Painel("Ensaio", config, previstos) as painel:
        for ordem, (combinacao, posicao, cenario) in enumerate(testes, start=1):
            teste = execucao.Teste(uso="ensaio", n="ensaio", combinacao=combinacao, cenario=cenario,
                                   reinicia=posicao == 1, ordem=ordem, posicao_na_combinacao=posicao,
                                   teste_anterior=anterior)
            print(f"[{ordem}/{len(testes)}] {teste.id}...", flush=True)
            painel.teste(f"{combinacao} em {cenario}")
            pasta_do_teste = pasta / teste.id
            pasta_do_teste.mkdir()
            manifesto = executar(teste, config, x, pasta_do_teste, janela_val03_s=criterios.ENSAIO_VAL03_JANELA_S,
                                 painel=painel)
            feitos.append(manifesto)
            resumos.append(metricas.calcular(metricas.ler_teste(pasta_do_teste), manifesto, config))
            painel.terminou(manifesto["validade"]["valido"])
            anterior = teste.id
            if any(manifesto["invariantes"].values()):
                break
    if any(manifesto["invariantes"].values()):
        _mostrar(feitos, resumos)
        print(f"\nDEFEITO DE CODIGO em {teste.id}: {manifesto['invariantes']}. O ensaio parou.\n"
              "Nao rode mais nada antes de corrigir.")
        return False
    _mostrar(feitos, resumos)
    invalidos = [m["idTeste"] for m in feitos if not m["validade"]["valido"]]
    print(f"\nDuracao: {(time.monotonic() - comeco) / 60:.1f} min.")
    if invalidos:
        print(f"O ensaio FALHOU: {len(invalidos)} de {len(testes)} testes invalidos. "
              "Veja o criterio acima e ache a causa.")
    else:
        print(f"O ensaio passou: {len(testes)} de {len(testes)} testes validos, e a reconciliacao fecha.")
    return not invalidos


def _mostrar(feitos: list[dict[str, Any]], resumos: list[dict[str, Any]]) -> None:
    print("\nCategorias em A, em % dos pagamentos da janela")
    print(f"{'teste':32}{'ofertados':>10}" + "".join(f"{c:>17}" for c in CATEGORIAS))
    for m, r in zip(feitos, resumos):
        print(f"{m['idTeste']:32}{r['ofertadas']:>10}"
              + "".join(f"{100 * r['categorias'].get(c, 0):>17.1f}" for c in CATEGORIAS))

    print("\nGerador e relogio")
    print(f"{'teste':32}{'Atraso p99 (ms)':>17}{'maximo (ms)':>13}{'Desalinhamento A-B (ms)':>25}")
    for m in feitos:
        atraso = m["validade"]["criterios"]["VAL02"]["valor"]
        print(f"{m['idTeste']:32}{_numero(atraso['p99Ms']):>17}{_numero(atraso['maxMs']):>13}"
              f"{_numero(m['relogio']['desalinhamentoMs']):>25}")

    print("\nReconciliacao e validade")
    for m in feitos:
        v = m["validade"]
        print(f"{m['idTeste']:32}{'valido' if v['valido'] else 'INVALIDO'}; {m['invariantes']}; "
              f"{v['criterios']['VAL10']['valor']}")
        for nome, criterio in v["criterios"].items():
            if not criterio["ok"]:
                print(f"    {nome} reprovou: {criterio['valor']}")
        for alerta in v["alertas"]:
            print(f"    alerta: {alerta}")


def _numero(valor: float | None) -> str:
    return "sem medida" if valor is None else f"{valor:.2f}"
