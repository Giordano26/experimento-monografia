"""./exp status: onde a campanha esta e qual e o proximo passo. Nunca mostra resultado (SPEC 11.4)."""

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from experimento import bateria, configuracao, liberacao, plano, travas
from experimento.bateria import EXTRA, Fim
from experimento.campanha import CONCLUIDO, Campanha, Situacao, Tentativa
from experimento.liberacao import Projeto
from experimento.plano import BATERIAS, Planejado

SEM_CONTINUACAO = (Fim.TERMINOU, Fim.LIMITE)  # nos outros fins, a mesma bateria continua


def comando() -> int:
    config = configuracao.carregar()
    print(texto(config, configuracao.pasta_da_campanha(config), lambda: liberacao.ler_projeto(config)))
    return 0


def texto(config: dict[str, Any], pasta: Path, ler_projeto: Callable[[], Projeto]) -> str:
    campanha = Campanha(pasta, config["limites"]["max_refacoes"])
    titulo = f"Campanha {pasta.name}"
    if quem := travas.rodando():
        return f"{titulo}\n{_rodando(campanha, quem)}"
    if liberacao.preparacao_concluida(pasta) is None:
        return (f"{titulo}\nA preparacao nao terminou, e as baterias estao bloqueadas.\n"
                "Proximo passo: ./exp preparar (antes da primeira vez, ./exp verificar e ./exp construir)")
    projeto = ler_projeto()
    titulo += f"\nHash da configuracao: {liberacao.hash_atual(pasta, config, projeto)}"
    motivo = liberacao.bloqueio(pasta, config, projeto)
    if motivo and liberacao.liberada(pasta) is None:
        return f"{titulo}\n{motivo}"

    testes = plano.gerar(config)
    lidas = {t.id: campanha.tentativas(t.id) for t in testes}
    linhas = [titulo] + [f"Bateria {b}: {bateria.contagem(campanha, [t for t in testes if t.bateria == b], lidas)}"
                         for b in BATERIAS]
    for id_teste, tentativas in lidas.items():
        linhas += [f"ATENCAO: {id_teste}, tentativa {t.numero}, nao conta: {t.defeito}."
                   for t in tentativas if t.defeito]
    return "\n".join([*linhas, motivo or proximo_passo(campanha, testes, lidas)])


def _rodando(campanha: Campanha, quem: str) -> str:
    """So nomes de arquivo: conferir os hashes disputaria disco e CPU com o teste em andamento."""
    if not quem.startswith("bateria"):
        return f"Rodando agora: ./exp {quem}.\nProximo passo: espere terminar."
    gravadas = len(list(campanha.pasta.glob(f"testes/*/tentativa-*/{CONCLUIDO}")))
    agora = ", ".join(campanha.em_andamento()) or "entre dois testes"
    return (f"Rodando agora: ./exp {quem}. Teste atual: {agora}. Tentativas gravadas na campanha: {gravadas}.\n"
            "Proximo passo: espere. Para parar depois do teste atual: ./exp pausar")


def proximo_passo(campanha: Campanha, testes: Sequence[Planejado], lidas: Mapping[str, list[Tentativa]]) -> str:
    violados = [f"{id_teste}, tentativa {t.numero}: {t.violacoes}" for id_teste, ts in lidas.items() for t in ts
                if t.violacoes]
    violados += [f"{t.manifesto['idTeste']}, tentativa {t.numero}: {t.violacoes}" for t in campanha.conferencias()
                 if t.violacoes]
    if violados:
        return ("DEFEITO DE CODIGO. Nenhuma bateria roda.\n" + "\n".join(violados)
                + "\nProximo passo: pare e mande esta mensagem no chat")
    faltam = {t.bateria for t in testes
              if campanha.situacao(lidas[t.id]) in (Situacao.PENDENTE, Situacao.REFAZER)}
    if not faltam:
        return "As quatro baterias terminaram.\nProximo passo: ./exp analisar"

    chamadas = [e for e in campanha.diario() if e["evento"] in ("inicio", "fim")]
    if chamadas:
        ultima = chamadas[-1]
        qual = ultima["bateria"]
        parou_no_meio = ultima["evento"] == "inicio" or ultima["motivo"] not in SEM_CONTINUACAO
        if parou_no_meio and (qual == EXTRA or qual in faltam):
            como = ultima.get("mensagem", "O programa morreu sem avisar (queda de luz ou janela fechada).")
            return f"Ultima parada, na bateria {qual}: {como}\nProximo passo: ./exp bateria {qual}"
    novas = [b for b in BATERIAS if b not in {e["bateria"] for e in chamadas}]
    return f"Proximo passo: ./exp bateria {novas[0] if novas else EXTRA}"
