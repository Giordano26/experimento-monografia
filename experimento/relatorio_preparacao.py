"""./exp relatorio preparacao (SPEC 11.2). Mostra numeros e faixas. Nunca diz que esta bom (REQ-X02)."""

import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from experimento import calibracao, configuracao, criterios, liberacao, plano
from experimento.calibracao import EVENTO_QUEDA, TESTE_DA_QUEDA, Medir
from experimento.campanha import Tentativa
from experimento.liberacao import CALIBRACAO, Projeto
from experimento.plano import BATERIAS
from experimento.progresso import Painel
from experimento.relatorio import COM_LIMITE_DE_MEMORIA, PARTES, horas_previstas, maior, numero, recursos, tabela
from experimento.travas import Recusa

COMO_LER = """## Como ler
Fora da faixa: gerador p99 > 50 ms ou CPU ≥ 85%; x fora de 262,5-290; δ > 0,08; teste inválido;
Little acima de 5% e de 2 threads; relógio ou desalinhamento > 50 ms; `C_INACESSIVEL` > 0,1%;
memória de C ou do k6 > 85% do limite; CPU de B em SA1 > 70%; perdido, duplicado ou falso
"não cobrado" > 0; projeção > 12 h.
"Diferente do previsto": |y − y previsto| > 0,10. Aparece na seção 0, em lista separada. Pede
investigação de defeito; não reprova e não autoriza mudar parâmetro.
Perguntas ao revisor: algum item fora da faixa? alguma diferença do previsto tem causa de código
ou de máquina? a bateria cabe em 12 h? liberar, corrigir ou refazer?"""


@dataclass
class _Dados:
    config: dict[str, Any]
    calibracao: dict[str, Any]
    diario: list[dict[str, Any]]
    lidas: dict[str, list[Tentativa]]
    medir: Medir
    painel: Painel
    fora: list[str] = field(default_factory=list)        # cada secao acrescenta o que achar fora da faixa
    diferentes: list[str] = field(default_factory=list)  # do previsto

    def gravadas(self) -> list[Tentativa]:
        """Todas as tentativas legiveis, validas ou nao."""
        return [t for ts in self.lidas.values() for t in ts if t.manifesto]

    def valores(self, criterio: str) -> list[tuple[str, bool, Any]]:
        """Teste, se passou e o valor, de quem tem este criterio."""
        return [(_nome(t), c["ok"], c["valor"]) for t in self.gravadas()
                if (c := t.manifesto["validade"]["criterios"].get(criterio))]


def comando() -> int:
    config = configuracao.carregar()
    pasta = configuracao.pasta_da_campanha(config)
    if not (pasta / CALIBRACAO).exists():
        raise _sem_preparacao()
    print(f"Relatorio em {gravar(pasta, config, liberacao.ler_projeto(config), calibracao.medir_do_disco)}")
    return 0


def arquivo(pasta: Path) -> Path:
    return pasta / "relatorios" / "preparacao.md"


def gravar(pasta: Path, config: dict[str, Any], projeto: Projeto, medir: Medir) -> Path:
    with Painel("Relatorio", config, conta="Testes lidos") as painel:
        texto = gerar(pasta, config, projeto, medir, painel)
    arquivo(pasta).parent.mkdir(exist_ok=True)
    arquivo(pasta).write_text(texto, encoding="utf-8")
    return arquivo(pasta)


def gerar(pasta: Path, config: dict[str, Any], projeto: Projeto, medir: Medir, painel: Painel | None = None) -> str:
    if not (pasta / CALIBRACAO).exists():
        raise _sem_preparacao()
    campanha = calibracao.campanha_da_preparacao(pasta, config)
    d = _Dados(config, json.loads((pasta / CALIBRACAO).read_text(encoding="utf-8")), campanha.diario(),
               calibracao.ler(campanha, config), medir, painel or Painel())
    _invalidos(d)
    secoes = [_maquina(d), _gerador(d), _capacidade(d), _ensaio(d), _variacao(d), _queda(d), _internas(d), _tempo(d),
              _liberar(d, pasta, projeto)]
    texto = "\n\n".join([_cabecalho(d, pasta, projeto), COMO_LER, _fora_da_faixa(d), *secoes]) + "\n"
    return texto.replace(str(Path.home()), "~")  # sem dado pessoal


def _sem_preparacao() -> Recusa:
    return Recusa("A preparacao ainda nao comecou. Proximo passo: ./exp preparar")


def _nome(t: Tentativa) -> str:
    return t.manifesto["idTeste"] + (f", tentativa {t.numero}" if t.numero > 1 else "")


def _cabecalho(d: _Dados, pasta: Path, projeto: Projeto) -> str:
    titulo = "# Relatório da preparação\n"
    if not d.calibracao["completa"]:
        fins = [e for e in d.diario if e["evento"] in ("inicio", "fim")]
        motivo = fins[-1].get("motivo") if fins else "nenhum teste rodou"
        titulo += f"**INCOMPLETA:** {motivo or 'o programa morreu sem aviso, ou ainda está rodando'}\n\n"
    return (f"{titulo}Gerado em: {datetime.now():%d/%m/%Y %H:%M} | Spec: {d.config['versao_spec']} | "
            f"Commit: {projeto.commit[:12]} | Hash da configuração: "
            f"{liberacao.hash_atual(pasta, d.config, projeto)}\n"
            "Este relatório NÃO aprova nada. Mande-o para revisão antes de liberar.")


def _fora_da_faixa(d: _Dados) -> str:
    def lista(titulo: str, itens: list[str]) -> str:
        return f"{titulo}: nenhum." if not itens else f"{titulo}:\n" + "\n".join(f"- {i}" for i in itens)
    return ("## 0. Fora da faixa\n" + lista("Fora da faixa", d.fora) + "\n\n"
            + lista("Diferentes do previsto", d.diferentes))


def _invalidos(d: _Dados) -> None:
    for id_, tentativas in d.lidas.items():
        valida = calibracao.valida(tentativas)
        for t in tentativas:
            if t.defeito:
                d.fora.append(f"{id_}, tentativa {t.numero}: não conta, porque {t.defeito}")
            elif t.conta and not t.valida:
                d.fora.append(f"teste inválido: {_nome(t)} ({_reprovados(t)}). "
                              + (f"Refeito: a tentativa {valida.numero} é válida" if valida
                                 else "**Sem tentativa válida**"))


def _reprovados(t: Tentativa) -> str:
    return ", ".join(f"{nome} = `{c['valor']}`" for nome, c in t.manifesto["validade"]["criterios"].items()
                     if not c["ok"])


def _maquina(d: _Dados) -> str:
    texto = "## 1. Máquina\n"
    leituras = [e for e in d.diario if e["evento"] == "maquina"]
    if not leituras:
        return texto + "Não conferida."
    ultima = leituras[-1]
    linhas = [[nome, valor, "-"] for nome, valor in ultima["versoes"].items()]
    for i in ultima["itens"]:
        linhas.append([i["nome"], i["valor"] + ("" if i["ok"] else " (fora da faixa)"), i["esperado"]])
        if not i["ok"]:
            d.fora.append(f"máquina: {i['nome']}: {i['valor']}; esperado: {i['esperado']}")
    linhas += [[f"Imagem: {PARTES[parte]}", id_, "-"] for parte, id_ in d.calibracao["imagens"].items()]
    return texto + tabela(["Item", "Valor", "Esperado"], linhas)


def _representante(d: _Dados, id_teste: str) -> Tentativa | None:
    """A tentativa valida ou, se nenhuma vale, a ultima."""
    gravadas = [t for t in d.lidas[id_teste] if t.manifesto]
    return calibracao.valida(gravadas) or (gravadas[-1] if gravadas else None)


def _gerador(d: _Dados) -> str:
    texto = "## 2. Gerador (2,0x)\n"
    [teste] = calibracao.testes_do_gerador(d.config)
    t = _representante(d, teste.id)
    if t is None:
        return texto + "Não rodou."
    m = t.manifesto["medidas"]
    p99, cpu, memoria = m["atraso_p99_ms"], m["cpu_pct"]["gerador"], m["memoria_max_mb"]["gerador"]
    if not (p99 <= criterios.VAL02_ATRASO_P99_MS and cpu < criterios.VAL13_CPU_MAX_PCT):
        d.fora.append(f"gerador a 2,0x: p99 de {numero(p99)} ms, CPU de {numero(cpu, 0)}%")
    for tentativa in d.gravadas():
        if "medidas" in tentativa.manifesto:
            _conferir_memoria(d, tentativa, tentativa.manifesto["medidas"]["memoria_max_mb"])
    return texto + tabela(
        ["Envios", "Atraso p50", "p99", "máx", "CPU", "Memória máx", "Esperado: p99 ≤ 50 ms; CPU < 85%"],
        [[m["envios"], f"{numero(m['atraso_p50_ms'])} ms", f"{numero(p99)} ms", f"{numero(m['atraso_max_ms'])} ms",
          f"{numero(cpu, 0)}%", f"{numero(memoria, 0)} MB",
          "fora da faixa" if any(f.startswith("gerador") for f in d.fora) else "dentro"]])


def _conferir_memoria(d: _Dados, t: Tentativa, memoria_mb: Mapping[str, float]) -> None:
    for parte in COM_LIMITE_DE_MEMORIA:
        limite_mb = configuracao.em_mb(d.config["recursos"][parte]["memoria"])
        pct = 100 * memoria_mb.get(parte, 0) / limite_mb
        if pct > criterios.RELATORIO_MEMORIA_MAX_PCT:
            d.fora.append(f"memória de {PARTES[parte]} em {_nome(t)}: {pct:.0f}% do limite")


def _capacidade(d: _Dados) -> str:
    texto = "## 3. Capacidade\n"
    medidas = calibracao.medidas_de_x(d.lidas, d.config)
    x = d.calibracao.get("x")
    if x is None:
        return texto + f"Medidas válidas: {'; '.join(map(numero, medidas)) or 'nenhuma'}. Sem as três, não há x."
    capacidade, gateway = d.config["capacidade"], d.config["gateway"]

    def razao(x_: float) -> float:
        return criterios.AQUECIMENTO_MULTIPLO * x_ * gateway["timeout_resposta_ms"] / 1000 / gateway["threads_max"]

    onde = "dentro"
    if not capacidade["x_min"] <= x <= capacidade["x_max"]:
        onde = "fora da faixa"
        d.fora.append(f"x = {x}, fora de 262,5-290. Nada foi ajustado")
    return texto + tabela(["x (3 medidas)", "x adotado", "Faixa 262,5-290", "0,8x·T/k", "Faixa 1,05-1,16"],
                          [["; ".join(map(numero, medidas)), x, onde, numero(razao(x), 2), onde]])


def _ensaio(d: _Dados) -> str:
    linhas = []
    for teste in d.painel.cada("ensaio dos cenarios", calibracao.testes_do_ensaio()):
        celula = [f"`{teste.combinacao}`", teste.cenario]
        previsto = criterios.Y_PREVISTO[teste.combinacao][teste.cenario]
        t = _representante(d, teste.id)
        if t is None:
            linhas.append([*celula, "não rodou", *["-"] * 2, numero(previsto, 2), *["-"] * 7])
            continue
        m = d.medir(t, d.config)
        cpu, memoria = recursos(t, d.config["cenarios"][teste.cenario]["coorte"])
        if round(abs(m["y"] - previsto), 6) > criterios.RELATORIO_Y_DIFERENCA:
            d.diferentes.append(f"`{teste.combinacao}` em {teste.cenario}: y de {numero(m['y'], 2)}, "
                                f"previsto {numero(previsto, 2)}")
        if teste.cenario == "SA1" and cpu.get("gateway", 0) > criterios.RELATORIO_CPU_B_SA1_MAX_PCT:
            d.fora.append(f"CPU de B em SA1, `{teste.combinacao}`: {numero(cpu['gateway'], 0)}%")
        _conferir_memoria(d, t, memoria)
        reprovados = [nome for nome, c in t.manifesto["validade"]["criterios"].items() if not c["ok"]]
        linhas.append([*celula, "sim" if t.valida else "**não**", ", ".join(reprovados) or "-", numero(m["y"], 2),
                       numero(previsto, 2), numero(m["r"], 3), f"{numero(100 * m['pool_cheio'], 0)}%",
                       m["fila_b_max"], m["fila_c_max"], *(_pct(cpu.get(p)) for p in ("gateway", "adquirente")),
                       f"{numero(memoria.get('adquirente'), 0)} MB"])
    return ("## 4. Ensaio dos cenários (1 repetição; não vale como resultado)\n" + tabela(
        ["Combinação", "Cenário", "Válido", "Critério que falhou", "y", "y previsto", "r", "Pool cheio", "Fila B máx",
         "Fila C máx", "CPU B", "CPU C", "Memória C máx"], linhas)
        + "\n\nCPU de B em SA1: faixa esperada, até 70%.")


def _pct(valor: float | None) -> str:
    return numero(valor, 0) + ("" if valor is None else "%")


def _variacao(d: _Dados) -> str:
    valores = {}
    for grupo in criterios.PREPARACAO_GRUPOS:
        validas = [calibracao.valida(d.lidas[t.id]) for t in calibracao.testes_de_variacao(grupo)]
        for t in filter(None, validas):
            coorte = d.config["cenarios"][grupo[1]]["coorte"]
            _conferir_memoria(d, t, recursos(t, coorte)[1])
        valores[grupo] = [d.medir(t, d.config)["y"] for t in d.painel.cada("variacao normal", filter(None, validas))]
    completos = all(len(ys) == criterios.PREPARACAO_REPETICOES for ys in valores.values())
    delta = calibracao.delta(map(calibracao.amplitude, valores.values()), d.config) if completos else None
    alerta = "-"
    if delta is not None:
        alerta = "não"
        if delta > d.config["metrica"]["delta_alerta"]:
            alerta = "fora da faixa"
            d.fora.append(f"δ = {numero(delta, 2)}, acima de 0,08: máquina instável")
    linhas = [[f"`{combinacao}` em {cenario}", "; ".join(numero(y, 3) for y in ys) or "nenhum",
               numero(calibracao.amplitude(ys), 3) if ys else "-", numero(delta, 2), alerta]
              for (combinacao, cenario), ys in valores.items()]
    return "## 5. Variação normal\n" + tabela(
        ["Grupo", "y (3 valores)", "Amplitude", "δ calculado", "Alerta se δ > 0,08"], linhas)


def _queda(d: _Dados) -> str:
    texto = "## 6. Queda e retomada\n"
    quedas = [i for i, e in enumerate(d.diario) if e["evento"] == EVENTO_QUEDA]
    if not quedas:
        return texto + "Não rodou."
    queda = d.diario[quedas[-1]]
    agora = {f"{id_}/{t.pasta.name}" for id_, ts in d.lidas.items() for t in ts if t.manifesto}
    perdidos = sorted(set(queda["gravadas"]) - agora)
    duplicados = [id_ for id_, n in Counter(id_ for id_, ts in d.lidas.items() for t in ts if t.valida).items() if n > 1]
    refeito = calibracao.valida(d.lidas[TESTE_DA_QUEDA.id])
    d.fora += [f"perdido na queda: {p}" for p in perdidos] + [f"duplicado: {id_}" for id_ in duplicados]
    if not refeito:
        d.fora.append(f"{TESTE_DA_QUEDA.id} não foi refeito com sucesso depois da queda")
    recomecos = [e for e in d.diario[quedas[-1]:] if e["evento"] == "comeco"]
    segundos = (_quando(recomecos[0]) - _quando(queda)).total_seconds() if recomecos else None
    return texto + tabela(["Teste interrompido", "Refeito", "Perdidos", "Duplicados", "Tempo até retomar"], [[
        queda["teste"], "sim" if refeito else "não", len(perdidos), len(duplicados),
        "não retomou" if segundos is None else f"{segundos:.0f} s"]])


def _quando(evento: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(evento["quando"])


def _internas(d: _Dados) -> str:
    texto = "## 7. Conferências internas\n"
    if not d.gravadas():
        return texto + "Nenhum teste gravado."
    little, relogio, inacessivel = d.valores("VAL14"), d.valores("VAL11"), d.valores("VAL09")
    d.fora += [f"Little em {nome}: {numero(v['amostrado'])} threads amostradas, {numero(v['dosRegistros'])} nos registros"
               for nome, ok, v in little if not ok]
    d.fora += [f"relógio em {nome}: `{v}`" for nome, ok, v in relogio if not ok]
    d.fora += [f"`C_INACESSIVEL` em {nome}: {numero(100 * v, 3)}%" for nome, ok, v in inacessivel if not ok]
    invariantes = Counter()
    for t in d.gravadas():
        invariantes.update(t.manifesto["invariantes"])
        if t.violacoes:
            d.fora.append(f"**DEFEITO DE CÓDIGO** em {_nome(t)}: `{t.violacoes}`")

    diferencas = [(abs(v["amostrado"] - v["dosRegistros"]), v["dosRegistros"]) for _, _, v in little
                  if None not in v.values()]
    erros = [trecho["medido"] for nome, _, trechos in d.valores("VAL05") if ".SC4" in nome
             for trecho in trechos if trecho["nominal"] > 0]
    tempos = [trecho for _, _, trechos in d.valores("VAL06") for trecho in trechos]
    pior = max(tempos, key=lambda v: abs(v["medidoMs"] / v["nominalMs"] - 1), default=None)
    fracao = maior(v for _, _, v in inacessivel)
    return texto + tabela(
        ["Little: maior diferença", "Duplicidade", 'Falso "não cobrado"', "Erro efetivo em SC4", "Tempo médio de C",
         "Relógio: maior variação do deslocamento", "Maior desalinhamento A-B", "`C_INACESSIVEL`: maior fração"],
        [["sem medida" if not diferencas else "{} threads, em {}".format(*map(numero, max(diferencas))),
          invariantes["duplicidade"], invariantes["falsoNaoCobrado"],
          f"{numero(min(erros), 3)} a {numero(max(erros), 3)}" if erros else "sem medida",
          "sem medida" if pior is None else f"o mais distante: {numero(pior['medidoMs'])} ms para {pior['nominalMs']}",
          f"{numero(maior(v['amplitudeMs'] for _, _, v in relogio))} ms",
          f"{numero(maior(abs(v['desalinhamentoMs']) for _, _, v in relogio if v.get('desalinhamentoMs') is not None))} ms",
          "sem medida" if fracao is None else f"{numero(100 * fracao, 3)}%"]])


def _tempo(d: _Dados) -> str:
    duracoes, etapas = calibracao.duracoes_s(d.lidas), calibracao.etapas_s(d.lidas)
    linhas = [[nome, f"{d.config['previsao_s'][etapa]} s", "sem medida" if etapa not in etapas else
               f"mediana {numero(etapas[etapa]['mediana'])} s; máximo {numero(etapas[etapa]['maximo'])} s"]
              for etapa, nome in (("reinicio", "Reinício de B"), ("zeragem", "Zeragem e partida do k6"),
                                  ("drenagem", "Drenagem"), ("exportacao", "Exportação"))]
    limite_h = d.config["limites"]["bateria_horas"]
    projecoes = []
    for b in BATERIAS:
        testes = [t for t in plano.gerar(d.config) if t.bateria == b]
        horas = horas_previstas(testes, [], duracoes, d.config)
        projecoes.append([b, len(testes), numero(horas), f"{numero(limite_h - horas)} h"])
        if horas > limite_h:
            d.fora.append(f"projeção da bateria {b}: {numero(horas)} h, acima de {limite_h} h")
    return ("## 8. Duração real e projeção\n" + tabela(["Etapa", "Previsto", "Medido"], linhas) + "\n\n"
            + tabela(["Bateria", "Testes", "Horas projetadas", "Folga até 12 h"], projecoes)
            + "\n\nA projeção usa a maior duração medida em cada cenário e inclui a conferência e a referência final.")


def _liberar(d: _Dados, pasta: Path, projeto: Projeto) -> str:
    titulo = "## 9. Para liberar, depois da revisão\n"
    if not d.calibracao["completa"]:
        return titulo + "Nada a liberar: a preparação está incompleta."
    if liberacao.liberada(pasta):
        return titulo + "Esta campanha já foi liberada. A situação atual está em `./exp status`."
    comando_ = liberacao.comando_de_liberar(d.calibracao, projeto, liberacao.hash_atual(pasta, d.config, projeto))
    bloqueio = liberacao.bloqueio(pasta, d.config, projeto) or ""
    return titulo + (comando_ if comando_ in bloqueio else bloqueio)
