"""./exp relatorio bateria N (SPEC 11.4). So funcionamento: nunca mostra y nem r por combinacao."""

import csv
import gzip
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from experimento import bateria, conferencia, configuracao, criterios, liberacao, plano, status
from experimento.bateria import EXTRA
from experimento.campanha import Campanha, Situacao, Tentativa
from experimento.plano import BATERIAS, Planejado
from experimento.progresso import Painel
from experimento.travas import Recusa

PARTES = {"gateway": "B", "adquirente": "C", "gerador": "k6", "postgres": "banco"}
COM_LIMITE_DE_MEMORIA = ("adquirente", "gerador")
S = 1_000_000_000

COMO_LER = """## Como ler
Só funcionamento. Esperado: referências dentro da faixa; atraso p99 ≤ 50 ms; CPU do gerador e de
C < 85%; memória < 85% do limite; Little ≤ 5% ou 2 threads; relógio ≤ 50 ms; `C_INACESSIVEL`
≤ 0,1%; invariantes 0; `Falharam` 0; no máximo 1 inválido por combinação e cenário; backup conferido.
Perguntas ao revisor: pode seguir para a próxima bateria? os inválidos se concentram em alguma célula?"""


def comando(qual: int | str) -> int:
    config = configuracao.carregar()
    campanha = Campanha(configuracao.pasta_da_campanha(config), config["limites"]["max_refacoes"])
    print(f"Relatorio em {gravar(campanha, config, qual)}")
    return 0


def gravar(campanha: Campanha, config: dict[str, Any], qual: int | str,
           medir: conferencia.Medir = conferencia.medir_do_disco) -> Path:
    arquivo = campanha.pasta / "relatorios" / f"bateria-{qual}.md"
    with Painel("Relatorio", config, conta="Testes lidos") as painel:
        texto = gerar(campanha, config, qual, medir, painel)
    arquivo.parent.mkdir(exist_ok=True)
    arquivo.write_text(texto, encoding="utf-8")
    return arquivo


@dataclass(frozen=True)
class _Chamada:
    """Uma vez que ./exp bateria rodou. fim: None se o programa morreu sem avisar."""
    inicio: datetime
    fim: datetime | None
    proxima: datetime | None  # o inicio da chamada seguinte, de qualquer bateria

    def contem(self, tentativa: Tentativa) -> bool:
        if tentativa.manifesto is None:
            return False
        quando = datetime.fromisoformat(tentativa.manifesto["relogioParede"])
        return self.inicio <= quando and (self.proxima is None or quando < self.proxima)


def gerar(campanha: Campanha, config: dict[str, Any], qual: int | str, medir: conferencia.Medir,
          painel: Painel | None = None) -> str:
    painel = painel or Painel()
    diario = campanha.diario()
    chamadas = _chamadas(diario, qual)
    calibracao, liberada = liberacao.preparacao_concluida(campanha.pasta), liberacao.liberada(campanha.pasta)
    if not chamadas or calibracao is None or liberada is None:
        raise Recusa(f"A bateria {qual} ainda nao rodou nesta campanha. Proximo passo: ./exp status")

    todos = plano.gerar(config)
    lidas = {t.id: campanha.tentativas(t.id) for t in painel.cada("leitura dos testes", todos)}
    if qual == EXTRA:  # os que ela rodou e os que ainda faltam
        feitas = {id_: [t for t in ts if any(c.contem(t) for c in chamadas)] for id_, ts in lidas.items()}
        testes = [t for t in todos if feitas[t.id]
                  or campanha.situacao(lidas[t.id]) in (Situacao.PENDENTE, Situacao.REFAZER)]
    else:
        testes = [t for t in todos if t.bateria == qual]
        feitas = lidas
    tentativas = [(t, a) for t in testes for a in feitas[t.id]]
    gravadas = [(t, a) for t, a in tentativas if a.manifesto]
    referencias = [r for r in campanha.conferencias()
                   if r.manifesto and r.manifesto["idTeste"].startswith(f"ref-b{qual}-")]

    partes = [
        _cabecalho(qual, chamadas, liberada["hash"]),
        COMO_LER,
        _resumo(campanha, testes, lidas, tentativas),
        _interrupcoes(campanha, diario, chamadas, testes, qual),
        _referencias(referencias, calibracao["referencias"], diario, qual, config, medir),
        _invalidos(gravadas, todos, lidas),
        _saude(gravadas, config, painel),
        _invariantes([a for _, a in gravadas] + referencias),
        _tempo(campanha, config, qual, chamadas, todos, lidas, calibracao["duracaoS"]),
        _backup(diario, chamadas),
        "## Próximo passo\n" + ("Mande este relatório para revisão antes de rodar outra bateria.\n"
                                + status.proximo_passo(campanha, todos, lidas).strip()),
    ]
    return "\n\n".join(partes) + "\n"


def _chamadas(diario: Sequence[dict[str, Any]], qual: int | str) -> list[_Chamada]:
    inicios = [i for i, e in enumerate(diario) if e["evento"] == "inicio"]
    chamadas = []
    for i, seguinte in zip(inicios, [*inicios[1:], None]):
        if diario[i]["bateria"] != qual:
            continue
        # a referencia final roda depois do evento "fim"
        fins = [_quando(e) for e in diario[i:seguinte] if e["evento"] in ("fim", "referencia_final")]
        chamadas.append(_Chamada(_quando(diario[i]), fins[-1] if fins else None,
                                 _quando(diario[seguinte]) if seguinte is not None else None))
    return chamadas


def _cabecalho(qual: int | str, chamadas: list[_Chamada], hash_: str) -> str:
    completas = [c for c in chamadas if c.fim]
    horas = sum((c.fim - c.inicio).total_seconds() for c in completas) / 3600
    fim = f"{chamadas[-1].fim:%d/%m/%Y %H:%M}" if chamadas[-1].fim else "sem aviso (queda ou janela fechada)"
    texto = (f"# Bateria {qual}\nInício: {chamadas[0].inicio:%d/%m/%Y %H:%M} | Fim: {fim} | "
             f"Horas: {numero(horas)} em {len(chamadas)} chamada(s) | Hash: {hash_}")
    if len(completas) < len(chamadas):
        texto += (f"\n\n{len(chamadas) - len(completas)} chamada(s) acabaram sem aviso. "
                  "O tempo delas não entra nas horas.")
    return texto


def _resumo(campanha: Campanha, testes: list[Planejado], lidas: Mapping[str, list[Tentativa]],
            tentativas: list[tuple[Planejado, Tentativa]]) -> str:
    situacoes = Counter(campanha.situacao(lidas[t.id]) for t in testes)
    refeitos = sum(sum(a.conta for a in lidas[t.id]) > 1 for t in testes)
    texto = "## Resumo\n" + tabela(
        ["Planejados", "Válidos", "Refeitos", "Falharam", "Pendentes para a bateria extra"],
        [[len(testes), situacoes[Situacao.VALIDO], refeitos, situacoes[Situacao.FALHOU],
          situacoes[Situacao.PENDENTE] + situacoes[Situacao.REFAZER]]])
    falharam = [t.id for t in testes if campanha.situacao(lidas[t.id]) is Situacao.FALHOU]
    if falharam:
        texto += f"\n\nFalharam: {', '.join(falharam)}"
    for teste, a in tentativas:
        if a.defeito:
            texto += f"\n\n**ATENÇÃO:** {teste.id}, tentativa {a.numero}, não conta: {a.defeito}."
    return texto


def _interrupcoes(campanha: Campanha, diario: Sequence[dict[str, Any]], chamadas: list[_Chamada],
                  testes: list[Planejado], qual: int | str) -> str:
    """Testes que comecaram e nao chegaram ao fim. Cada um esta no diario ou ainda em em_andamento/."""
    desde = chamadas[0].inicio
    pastas = [e["pasta"] for e in diario if e["evento"] == "interrompido" and _quando(e) >= desde]
    vezes = Counter(pasta.rpartition("-")[0] for pasta in pastas + campanha.em_andamento())
    linhas = [[t.combinacao, t.cenario, vezes[t.id]] for t in testes if vezes[t.id]]
    linhas += [["referência da noite", id_, n] for id_, n in vezes.items() if id_.startswith(f"ref-b{qual}-")]
    return "## Interrupções\n" + (tabela(["Combinação", "Cenário", "Vezes"], linhas) if linhas else "Nenhuma.")


def _referencias(feitas: list[Tentativa], da_preparacao: Mapping[str, float], diario: Sequence[dict[str, Any]],
                 qual: int | str, config: dict[str, Any], medir: conferencia.Medir) -> str:
    fora, celulas = [], {}
    for r in feitas:
        m = r.manifesto
        medidas = medir(r, config)
        metrica = conferencia.faixa(m["combinacao"], da_preparacao, config)[0]
        quando = datetime.fromisoformat(m["relogioParede"])
        achados = conferencia.problemas(r, medidas, da_preparacao, config)
        momento = "fim" if m["idTeste"].startswith(f"ref-b{qual}-fim.") else "ini"
        celulas.setdefault((m["combinacao"], momento), []).append(
            f"{numero(medidas[metrica])} ({quando:%d/%m %H:%M}{', fora' if achados else ''})")
        fora += [f"- {m['idTeste']}, {quando:%d/%m %H:%M}: {p}" for p in achados]
    y_min = numero(config["conferencia"]["s0_base_y_min"], 2)
    linhas = []
    for (combinacao, cenario), nome, extra in (
            (conferencia.LATENCIA, "p50 em ms", f"; y ≥ {y_min}"), (conferencia.VAZAO, "vazão útil por s", "")):
        _, valor, minimo, maximo = conferencia.faixa(combinacao, da_preparacao, config)
        fim = "; ".join(celulas.get((combinacao, "fim"), [])) or "não rodou"
        linhas.append([f"`{combinacao}` em {cenario}: {nome}",
                       "; ".join(celulas.get((combinacao, "ini"), [])) or "não rodou",
                       fim if combinacao == conferencia.VAZAO[0] else "não se repete",
                       numero(valor), f"{numero(minimo)} a {numero(maximo)}{extra}"])
    texto = "## Referências\n" + tabela(["Teste", "Início da noite", "Fim", "Valor da preparação", "Faixa"], linhas)
    if fora:
        texto += "\n\nFora da faixa:\n" + "\n".join(fora)
    if any(f"ref-b{qual}-fim." in linha for linha in fora):
        texto += "\n\n**ATENÇÃO:** a máquina mudou durante a noite."
    erros = [e["erro"] for e in diario if e["evento"] == "referencia_final" and e["bateria"] == qual and e["erro"]]
    return texto + "".join(f"\n\n**ATENÇÃO:** a referência do fim não foi medida: {erro}" for erro in erros)


def _invalidos(gravadas: list[tuple[Planejado, Tentativa]], todos: list[Planejado],
               lidas: Mapping[str, list[Tentativa]]) -> str:
    invalidos = [(t, a) for t, a in gravadas if a.conta and not a.valida]
    if not invalidos:
        return "## Inválidos\nNenhum."
    linhas = [[t.id, a.numero, nome, f"`{c['valor']}`"] for t, a in invalidos
              for nome, c in a.manifesto["validade"]["criterios"].items() if not c["ok"]]
    aqui = Counter((t.combinacao, t.cenario) for t, _ in invalidos)
    na_campanha = Counter((t.combinacao, t.cenario) for t in todos for a in lidas[t.id] if a.conta and not a.valida)
    contagem = [[combinacao, cenario, n, na_campanha[combinacao, cenario]]
                for (combinacao, cenario), n in sorted(aqui.items())]
    texto = ("## Inválidos\n" + tabela(["Teste", "Tentativa", "Critério", "Valor"], linhas) + "\n\n"
             + tabela(["Combinação", "Cenário", "Nesta bateria", "Na campanha até agora"], contagem))
    for combinacao, cenario, _, total in contagem:
        if total >= criterios.RELATORIO_INVALIDOS_AVISO:
            texto += (f"\n\n**AVISO:** {total} inválidos em `{combinacao}` no cenário {cenario}. "
                      "Descartar pode estar enviesando.")
    return texto


def _saude(gravadas: list[tuple[Planejado, Tentativa]], config: dict[str, Any], painel: Painel) -> str:
    if not gravadas:
        return "## Saúde\nNenhum teste gravado."
    feitas = [(f"{t.id}, tentativa {a.numero}", a.manifesto["validade"],
               *recursos(a, config["cenarios"][t.cenario]["coorte"])) for t, a in painel.cada("CPU e memoria", gravadas)]

    def valores(criterio: str) -> list[Any]:
        return [validade["criterios"][criterio]["valor"] for _, validade, _, _ in feitas]

    def cpu_max(parte: str) -> str:
        maximo = maior(cpu.get(parte) for _, _, cpu, _ in feitas)
        return f"{PARTES[parte]} {numero(maximo, 0)}" + ("" if maximo is None else "%")

    def memoria_max(parte: str) -> str:
        limite_mb = configuracao.em_mb(config["recursos"][parte]["memoria"])
        return f"{PARTES[parte]} {numero(maior(memoria.get(parte) for *_, memoria in feitas), 0)} MB de {limite_mb:.0f}"

    little = max(((abs(v["amostrado"] - v["dosRegistros"]), v["dosRegistros"]) for v in valores("VAL14")
                  if None not in v.values()), default=None)
    inacessivel = maior(valores("VAL09"))
    alertas = []
    for nome, validade, _, memoria in feitas:
        alertas += [f"- {nome}: {alerta}" for alerta in validade["alertas"]]
        for parte in COM_LIMITE_DE_MEMORIA:
            pct = 100 * memoria.get(parte, 0) / configuracao.em_mb(config["recursos"][parte]["memoria"])
            if pct >= criterios.RELATORIO_MEMORIA_MAX_PCT:
                alertas.append(f"- {nome}: memória de {PARTES[parte]} em {pct:.0f}% do limite")
    linha = [
        f"{numero(maior(v['p99Ms'] for v in valores('VAL02')))} ms",
        "; ".join(cpu_max(parte) for parte in PARTES),
        "; ".join(memoria_max(parte) for parte in COM_LIMITE_DE_MEMORIA),
        "sem medida" if little is None else f"{numero(little[0])} threads, em {numero(little[1])}",
        f"{numero(maior(v['amplitudeMs'] for v in valores('VAL11')))} ms",
        "sem medida" if inacessivel is None else f"{numero(100 * inacessivel, 3)}%",
        len(alertas)]
    texto = "## Saúde\n" + tabela(
        ["Atraso de envio p99 máx", "CPU máx por parte", "Memória máx de C e do k6", "Little: maior diferença",
         "Relógio: maior variação", "`C_INACESSIVEL`: maior fração", "Alertas"], [linha])
    texto += "\n\nCPU: média na janela de cada teste, em % da cota. Entram os testes válidos e os inválidos."
    return texto + ("\n\nAlertas:\n" + "\n".join(alertas) if alertas else "")


def recursos(a: Tentativa, coorte: Sequence[float]) -> tuple[dict[str, float], dict[str, float]]:
    """CPU media na janela, em % da cota, e pico de memoria no teste, em MB, de cada parte."""
    inicio, fim = (a.manifesto["t0Ns"] + round(s * S) for s in coorte)
    cpu: dict[str, list[float]] = {}
    memoria: dict[str, float] = {}
    with gzip.open(a.pasta / "recursos.csv.gz", "rt", encoding="utf-8") as arquivo:
        for linha in csv.DictReader(arquivo):
            parte = linha["processo"]
            memoria[parte] = max(memoria.get(parte, 0), float(linha["memoria_mb"]))
            if inicio <= int(linha["t_ns"]) < fim and linha["cpu_pct_da_cota"]:
                cpu.setdefault(parte, []).append(float(linha["cpu_pct_da_cota"]))
    return {parte: sum(v) / len(v) for parte, v in cpu.items()}, memoria


def _invariantes(tentativas: list[Tentativa]) -> str:
    total = Counter()
    for a in tentativas:
        total.update(a.manifesto["invariantes"])
    texto = "## Invariantes\n" + tabela(["Duplicidade", 'Falso "não cobrado"'],
                                         [[total["duplicidade"], total["falsoNaoCobrado"]]])
    violadas = [f"- {a.manifesto['idTeste']}, tentativa {a.numero}: `{a.violacoes}`" for a in tentativas if a.violacoes]
    return texto + ("\n\n**DEFEITO DE CÓDIGO.** Nenhuma bateria roda.\n" + "\n".join(violadas) if violadas else "")


def _tempo(campanha: Campanha, config: dict[str, Any], qual: int | str, chamadas: list[_Chamada],
           todos: list[Planejado], lidas: Mapping[str, list[Tentativa]], preparacao: Mapping[str, float]) -> str:
    validos = [a.manifesto for ts in lidas.values() for a in ts if a.valida]
    medido = sum((c.fim - c.inicio).total_seconds() for c in chamadas if c.fim) / 3600
    previsto = "-" if qual == EXTRA else (
        f"{numero(horas_previstas([t for t in todos if t.bateria == qual], [], preparacao, config))} h")
    projecoes = []
    for b in BATERIAS:
        faltam = [t for t in todos if t.bateria == b and campanha.situacao(lidas[t.id]) is Situacao.PENDENTE]
        if b != qual and faltam:
            projecoes.append(f"bateria {b}: {numero(horas_previstas(faltam, validos, preparacao, config))} h")
    return ("## Tempo\n" + tabela(["Previsto", "Medido", "Projeção das próximas"],
                                   [[previsto, f"{numero(medido)} h", "; ".join(projecoes) or "-"]])
            + f"\n\nA projeção usa a maior duração já vista em cada cenário. O limite é de "
              f"{config['limites']['bateria_horas']:g} h por noite.")


def horas_previstas(testes: Iterable[Planejado], validos: Sequence[dict[str, Any]], preparacao: Mapping[str, float],
                    config: dict[str, Any]) -> float:
    """Uma noite com estes testes, a conferencia do inicio e a reserva do fim (SPEC 8.1)."""
    etapas = [(t.cenario, t.reinicia) for t in testes]
    etapas += [(cenario, True) for _, cenario in (conferencia.LATENCIA, conferencia.VAZAO)]
    duracao = {e: bateria.previsto_s(validos, preparacao, config, *e) for e in set(etapas)}
    return (sum(duracao[e] for e in etapas) + config["limites"]["reserva_final_s"]) / 3600


def _backup(diario: Sequence[dict[str, Any]], chamadas: list[_Chamada]) -> str:
    feitos = [e for e in diario if e["evento"] == "backup" and _quando(e) >= (chamadas[-1].fim or chamadas[-1].inicio)]
    if not feitos:
        return "## Backup\nAinda não feito depois desta bateria. Rode `./exp backup`."
    ultimo = feitos[-1]
    texto = "## Backup\n" + tabela(["Destino", "Arquivos", "Conferidos"], [[
        ultimo["destino"], ultimo["arquivos"] + len(ultimo["falhas"]), ultimo["arquivos"]]])
    if ultimo["falhas"]:
        texto += f"\n\n**BACKUP FALHOU** em {len(ultimo['falhas'])} arquivos. Corrija a causa e rode `./exp backup`."
    return texto


def _quando(evento: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(evento["quando"])


def maior(valores: Iterable[float | None]) -> float | None:
    return max((v for v in valores if v is not None), default=None)


def numero(valor: float | None, casas: int = 1) -> str:
    return "sem medida" if valor is None else f"{valor:.{casas}f}".replace(".", ",")


def tabela(titulos: Sequence[str], linhas: Iterable[Sequence[Any]]) -> str:
    return "\n".join("| " + " | ".join(str(c) for c in linha) + " |"
                     for linha in (titulos, ["---"] * len(titulos), *linhas))
