"""./exp relatorio bateria N, com campanha simulada (SPEC 11.4 e REQ-E14)."""

import dataclasses
import re
import time

import pytest

import campanha_pronta
from bateria_simulada import CRITERIOS, Executor
from experimento import cli, relatorio
from experimento.bateria import Fim
from experimento.campanha import Campanha
from experimento.execucao import TesteInterrompido
from experimento.travas import Recusa
from noite_simulada import Noite, config, no_teste, pasta, plano_curto, pronta, proximo  # noqa: F401

SECOES = ["Como ler", "Resumo", "Interrupções", "Referências", "Inválidos", "Saúde", "Invariantes", "Tempo", "Backup",
          "Próximo passo"]


def ler(noite: Noite, qual=1) -> str:
    return (noite.pasta / "relatorios" / f"bateria-{qual}.md").read_text(encoding="utf-8")


def secao(texto: str, nome: str) -> str:
    return texto.split(f"## {nome}\n")[1].split("\n## ")[0]


def celulas(texto: str, nome: str) -> list[list[str]]:
    """As linhas de dados das tabelas de uma secao."""
    linhas = [[c.strip() for c in linha.strip("|").split("|")] for linha in secao(texto, nome).splitlines()
              if linha.startswith("|")]
    return linhas[2:]


def test_spec_11_4_relatorio_de_uma_noite_boa(pronta):
    pronta.rodar()
    texto = ler(pronta)
    assert re.findall(r"^## (.+)$", texto, re.M) == SECOES
    assert celulas(texto, "Resumo") == [["2", "2", "0", "0", "0"]]
    assert "Nenhum." in secao(texto, "Inválidos") and "Nenhuma." in secao(texto, "Interrupções")
    s0, sa1 = celulas(texto, "Referências")
    assert s0[1].startswith("110,0") and s0[2:] == ["não se repete", "110,0", "93,5 a 126,5; y ≥ 0,99"]
    assert sa1[1].startswith("280,0") and sa1[2].startswith("280,0") and sa1[4] == "266,0 a 294,0"
    [saude] = celulas(texto, "Saúde")
    assert saude == ["12,0 ms", "B 40%; C 30%; k6 20%; banco 10%", "C 2300 MB de 3072; k6 900 MB de 2048",
                     "0,2 threads, em 30,2", "0,4 ms", "0,000%", "0"]
    assert celulas(texto, "Invariantes") == [["0", "0"]]
    [backup] = celulas(texto, "Backup")
    assert backup[1] == backup[2] != "0"
    assert "bateria 2:" in celulas(texto, "Tempo")[0][2]
    assert "revisão" in secao(texto, "Próximo passo") and "./exp bateria 2" in secao(texto, "Próximo passo")


def test_spec_11_4_relatorio_nao_mostra_y_nem_r_por_combinacao(pronta, config):
    """Os arquivos de pagamentos dos testes simulados nem podem ser lidos: calcular y ou r daria erro."""
    medidos = []

    def medir(tentativa, _):
        medidos.append(tentativa.manifesto["idTeste"])
        return pronta.medidas

    pronta.medidas |= {"y": 0.98765, "r": 0.43219, "vazao_util": 200.0}
    pronta.referencias = Executor()
    pronta.rodar()  # reprova na conferencia: o motivo tambem vai ao relatorio
    assert "9876" not in ler(pronta) and "4321" not in ler(pronta)
    pronta.medidas |= {"y": 0.99765, "vazao_util": 280.0}
    pronta.rodar()
    campanha = Campanha(pronta.pasta, 2)
    texto = relatorio.gerar(campanha, config, 1, medir)
    assert medidos and all(id_.startswith("ref-b1-") for id_ in medidos)
    for proibido in ("9976", "99,7", "9876", "98,7", "4321", "43,2"):
        assert proibido not in texto
    titulos = [c.strip().lower() for linha in texto.splitlines() if linha.startswith("|") for c in linha.split("|")]
    assert not {"y", "r", "fração útil", "cobranças sem confirmação"} & set(titulos)


def test_req_e14_dois_invalidos_na_mesma_celula_geram_aviso(pronta, plano_curto):
    alvo = plano_curto[0]
    pronta.rodar(executar=Executor(invalido=lambda t: t.id == alvo.id and t.tentativa <= 2))
    texto = ler(pronta)
    assert celulas(texto, "Resumo") == [["2", "2", "1", "0", "0"]]
    invalidos = celulas(texto, "Inválidos")
    assert [linha[:3] for linha in invalidos[:2]] == [[alvo.id, "1", "VAL03"], [alvo.id, "2", "VAL03"]]
    assert invalidos[-1] == [alvo.combinacao, alvo.cenario, "2", "2"]
    assert "AVISO" in secao(texto, "Inválidos") and "enviesando" in secao(texto, "Inválidos")


def test_req_e14_um_invalido_so_aparece_sem_aviso(pronta, plano_curto):
    pronta.rodar(executar=Executor(invalido=lambda t: t.id == plano_curto[0].id and t.tentativa == 1))
    assert "VAL03" in ler(pronta) and "AVISO" not in ler(pronta)


def test_req_e14_invalidos_em_noites_diferentes_se_somam(pronta, plano_curto, monkeypatch):
    primeiro = plano_curto[0]
    igual = dataclasses.replace(primeiro, bateria=2, rodada=2, ordem=3)
    curto = [*plano_curto[:2], igual, *plano_curto[3:]]
    monkeypatch.setattr("experimento.plano.gerar", lambda config: curto)
    monkeypatch.setattr(campanha_pronta, "PLANO", curto)
    (pronta.pasta / "liberacao.json").unlink()
    campanha_pronta.liberada(pronta.pasta, pronta.config)
    for b in (1, 2):
        pronta.rodar(b, executar=Executor(invalido=lambda t: t.combinacao == primeiro.combinacao
                                          and t.cenario == primeiro.cenario and t.tentativa == 1))
    assert celulas(ler(pronta, 2), "Inválidos")[-1] == [primeiro.combinacao, primeiro.cenario, "1", "2"]
    assert "AVISO" not in ler(pronta, 1) and "AVISO" in ler(pronta, 2)


def test_req_e14_teste_que_falhou_aparece_pelo_nome(pronta, plano_curto):
    pronta.rodar(executar=Executor(invalido=lambda t: t.id == plano_curto[0].id))
    texto = ler(pronta)
    assert celulas(texto, "Resumo") == [["2", "1", "1", "1", "0"]]
    assert f"Falharam: {plano_curto[0].id}" in texto


def test_req_e04_quedas_aparecem_por_combinacao_e_cenario(pronta, plano_curto):
    quedas = []

    def cair_uma_vez(teste, pasta, executor=Executor()):
        if not quedas:
            quedas.append(teste)
            raise TesteInterrompido("C nao respondeu")
        executor(teste, pasta)

    pronta.rodar(executar=cair_uma_vez)
    alvo = plano_curto[0]
    assert celulas(ler(pronta), "Interrupções") == [[alvo.combinacao, alvo.cenario, "1"]]


def test_spec_11_4_saude_mostra_memoria_alta_e_medida_que_falta(pronta, monkeypatch):
    monkeypatch.setattr(relatorio, "_recursos", lambda *_: ({"gateway": 90.0}, {"adquirente": 2700.0}))
    monkeypatch.setitem(CRITERIOS, "VAL14", {"ok": False, "valor": {"amostrado": None, "dosRegistros": 1.0}})
    pronta.rodar()
    [saude] = celulas(ler(pronta), "Saúde")
    assert saude[1] == "B 90%; C sem medida; k6 sem medida; banco sem medida"
    assert saude[3] == "sem medida" and saude[6] == "2"
    assert "memória de C em 88% do limite" in ler(pronta)


def test_req_m04_violacao_aparece_no_relatorio(pronta):
    assert pronta.rodar(executar=Executor(violacao=lambda t: True)).fim is Fim.INVARIANTE
    assert celulas(ler(pronta), "Invariantes") == [["1", "0"]]
    assert "DEFEITO DE CÓDIGO" in ler(pronta)


def test_req_e12_backup_que_falhou_aparece_no_relatorio(pronta, monkeypatch):
    monkeypatch.setattr("shutil.copyfile", lambda *_: (_ for _ in ()).throw(OSError("sem espaco")))
    pronta.rodar()
    assert "BACKUP FALHOU" in secao(ler(pronta), "Backup") and celulas(ler(pronta), "Backup")[0][2] == "0"


def test_spec_11_4_programa_morto_aparece_e_nao_estraga_as_horas(pronta):
    class Queda(BaseException):
        pass

    def morrer():
        raise Queda

    with pytest.raises(Queda):
        pronta.rodar(executar=no_teste(2, morrer))
    texto = relatorio.gerar(Campanha(pronta.pasta, 2), pronta.config, 1, lambda *_: pronta.medidas)
    assert "sem aviso" in texto and celulas(texto, "Resumo") == [["2", "1", "0", "0", "1"]]
    assert celulas(texto, "Interrupções")[0][2] == "1", "o que ainda esta em em_andamento/ tambem conta"
    assert "./exp bateria 1" in proximo(texto)


def test_req_e09_relatorio_da_extra_so_tem_o_que_ela_rodou(pronta):
    for b in (1, 2, 3, 4):
        pronta.rodar(b, limite_horas=0.01 if b == 1 else None)
    time.sleep(1)  # o diario guarda a hora em segundos
    assert pronta.rodar("extra").fim is Fim.TERMINOU
    texto = ler(pronta, "extra")
    assert celulas(texto, "Resumo") == [["2", "2", "0", "0", "0"]] and "# Bateria extra" in texto


def test_spec_11_relatorio_de_bateria_que_nao_rodou_e_recusado(pronta):
    with pytest.raises(Recusa, match="ainda nao rodou"):
        relatorio.gerar(Campanha(pronta.pasta, 2), pronta.config, 2, lambda *_: pronta.medidas)


def test_spec_11_comando_relatorio_bateria(monkeypatch):
    pedidos = []
    monkeypatch.setattr(relatorio, "comando", lambda qual: pedidos.append(qual) or 0)
    assert cli.main(["relatorio", "bateria", "3"]) == 0 and cli.main(["relatorio", "bateria", "extra"]) == 0
    assert pedidos == [3, "extra"]
    with pytest.raises(SystemExit):
        cli.main(["relatorio", "bateria", "5"])
