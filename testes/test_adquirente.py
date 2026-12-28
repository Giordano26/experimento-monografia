"""Sistema C no conteiner de producao: mesmos limites, JVM e opcoes do compose.yml (SPEC 4 e 12)."""

import asyncio
import json
import time
from collections.abc import Awaitable, Iterator

import pytest

from apoio import ETIQUETA, MS, admin, agenda, compose, esperar, estado, exportar, ligar_c, parado
from experimento import configuracao

CONFIG = configuracao.carregar()
VAGAS = CONFIG["adquirente"]["vagas"]
MEDIA_MS = CONFIG["adquirente"]["media_ms"]


async def cobrar(conexao: tuple[asyncio.StreamReader, asyncio.StreamWriter], id_pagamento: str) -> int:
    """Uma cobranca em uma conexao ja aberta, que continua aberta. Devolve o status HTTP."""
    leitor, escritor = conexao
    corpo = json.dumps({"idPagamento": id_pagamento, "valorCentavos": 1000}).encode()
    escritor.write(b"POST /cobrancas HTTP/1.1\r\nHost: c\r\nContent-Length: %d\r\n\r\n" % len(corpo) + corpo)
    cabecalho = (await leitor.readuntil(b"\r\n\r\n")).decode().lower()
    tamanho = int(cabecalho.split("content-length:")[1].split("\r\n")[0])
    await leitor.readexactly(tamanho)
    return int(cabecalho.split()[1])


def conectar() -> Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]:
    return asyncio.open_connection("127.0.0.1", 18081)


@pytest.fixture(scope="module")
def c_no_ar(imagem_c: None) -> None:
    ligar_c(cv=str(CONFIG["adquirente"]["cv"]))


@pytest.fixture
def c(c_no_ar: None) -> Iterator[None]:
    """C com os parametros do config.yml, zerado."""
    admin("POST", "/zerar")
    yield
    admin("POST", "/drenar")
    esperar(parado, 30)


def test_req_c01_c_nao_limita_antes_das_vagas(c, capsys):
    total = 17_000
    agenda(media_ms=5000)

    async def reter() -> tuple[dict, list[dict[str, int]]]:
        entrada = asyncio.Semaphore(1000)  # so a abertura e escalonada; todas ficam retidas juntas

        async def uma(i: int) -> int:
            async with entrada:
                conexao = await conectar()
            try:
                return await cobrar(conexao, f"p{i}")
            finally:
                conexao[1].close()

        chamadas = [asyncio.create_task(uma(i)) for i in range(total)]
        limite = time.monotonic() + 60
        while True:
            await asyncio.sleep(0.1)
            e = await asyncio.to_thread(estado)
            if e["emAtendimento"] + e["naFila"] + e["registros"] == total:
                break
            assert time.monotonic() < limite, e
        await asyncio.sleep(10)
        retido = await asyncio.to_thread(estado)
        amostras = await asyncio.to_thread(exportar, "amostras")
        await asyncio.to_thread(admin, "POST", "/drenar")
        assert set(await asyncio.gather(*chamadas)) == {200}
        return retido, amostras

    retido, amostras = asyncio.run(reter())
    lacuna_ms = max(b["t_ns"] - a["t_ns"] for a, b in zip(amostras, amostras[1:])) / MS
    memoria = int(compose("exec", "-T", "adquirente", "cat", "/sys/fs/cgroup/memory.peak",
                          VERSAO_SPEC=ETIQUETA)) / 1024**2
    with capsys.disabled():
        print(f"\n  17.000 retidas: {retido}; fila maxima {max(a['na_fila'] for a in amostras)}; "
              f"maior lacuna {lacuna_ms:.0f} ms; pico de memoria do conteiner {memoria:.0f} MB")

    assert retido["emAtendimento"] == VAGAS
    assert retido["naFila"] == total - VAGAS - retido["registros"]
    assert retido["registros"] < 200, "a fila tinha de estar quase inteira"
    assert lacuna_ms <= 600
    assert len(exportar("chamadas")) == total


def test_req_c02_vazao_com_as_vagas_cheias(c, capsys):
    agenda(media_ms=MEDIA_MS)

    async def saturar() -> int:
        """100 chamadores sem pausa por 32 s: sempre ha fila. Devolve o inicio da janela."""
        inicio = time.monotonic_ns() + 1000 * MS

        async def um(i: int) -> None:
            conexao = await conectar()
            while time.monotonic_ns() < inicio + 31_000 * MS:
                await cobrar(conexao, f"p{i}")
            conexao[1].close()

        await asyncio.gather(*(um(i) for i in range(100)))
        return inicio

    inicio = asyncio.run(saturar())
    vazao = sum(inicio <= l["fim_ns"] < inicio + 30_000 * MS for l in exportar("chamadas")) / 30
    with capsys.disabled():
        print(f"\n  vazao com as vagas cheias: {vazao:.1f}/s")
    assert 262 <= vazao <= 290


def test_req_c05_lentidao_de_rede_preserva_a_capacidade(c, capsys):
    taxa = 0.8 * CONFIG["capacidade"]["x_nominal"]
    total = round(taxa * 30)
    agenda(media_ms=MEDIA_MS, rede_ms=600)

    async def enviar() -> int:
        inicio = time.monotonic_ns()

        async def uma(i: int) -> int:
            await asyncio.sleep(i / taxa)
            conexao = await conectar()
            try:
                return await cobrar(conexao, f"p{i}")
            finally:
                conexao[1].close()

        assert set(await asyncio.gather(*(uma(i) for i in range(total)))) == {200}
        return inicio

    inicio = asyncio.run(enviar())
    chamadas = exportar("chamadas")
    concluidas = sum(l["fim_ns"] < inicio + 30_000 * MS for l in chamadas)
    fila = max(a["na_fila"] for a in exportar("amostras"))
    with capsys.disabled():
        print(f"\n  rede +600 ms: {concluidas} de {total} concluidas em 30 s; fila maxima {fila}")
    assert len(chamadas) == total
    assert concluidas >= 0.98 * total
    assert fila <= VAGAS  # com a vaga presa pelo atraso, a fila passaria de 5.000


def test_req_a08_nanotime_do_conteiner_e_o_monotonic_do_python(c, capsys):
    admin("POST", "/drenar")

    async def medir() -> list[tuple[int, int]]:
        conexao = await conectar()
        tempos = []
        for i in range(50):
            antes = time.monotonic_ns()
            await cobrar(conexao, f"p{i}")
            tempos.append((antes, time.monotonic_ns()))
        conexao[1].close()
        return tempos

    tempos = asyncio.run(medir())
    # Com o mesmo relogio, chegada e fim caem entre o envio e a resposta. O que passar disso e diferenca.
    foras = [max(antes - l["chegada_ns"], l["fim_ns"] - depois, 0)
             for (antes, depois), l in zip(tempos, exportar("chamadas"), strict=True)]
    chamada_ms = max(depois - antes for antes, depois in tempos) / MS
    with capsys.disabled():
        print(f"\n  relogios: diferenca maxima {max(foras) / MS:.3f} ms; chamada mais longa {chamada_ms:.1f} ms")
    assert max(foras) + chamada_ms * MS < 50 * MS


def test_req_c01_c_nao_atrasa_a_resposta(imagem_c, capsys):
    # Por ultimo: recria C com tempo fixo.
    ligar_c(cv="0")

    async def repetir() -> list[float]:
        conexoes = [await conectar() for _ in range(25)]
        latencias = []

        async def uma(conexao, i: int) -> None:
            antes = time.monotonic_ns()
            assert await cobrar(conexao, f"p{i}") == 200
            latencias.append((time.monotonic_ns() - antes) / MS)

        for _ in range(20):
            await asyncio.gather(*(uma(conexao, i) for i, conexao in enumerate(conexoes)))
        for conexao in conexoes:
            conexao[1].close()
        return latencias

    latencias = sorted(asyncio.run(repetir()))
    mediana = latencias[len(latencias) // 2]
    with capsys.disabled():
        print(f"\n  atendimento fixo de 105 ms: mediana {mediana:.1f} ms, maximo {latencias[-1]:.1f} ms")
    assert mediana <= 112
