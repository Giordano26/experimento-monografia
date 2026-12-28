package br.usp.experimento.adquirente;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpTimeoutException;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/** C de verdade, por HTTP, em portas livres. Vagas e tempos sao proprios de cada teste (SPEC 12). */
class AdquirenteTest {

    private static final int SEGUNDO = 1_000_000_000;

    private final HttpClient cliente = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).build();
    private Adquirente c;

    @AfterEach
    void parar() {
        c.parar();
        cliente.shutdownNow();
    }

    @Test
    void reqI02_escutaSoEm127001() throws Exception {
        ligar(1, 1);
        assertEquals("127.0.0.1", c.enderecoCobrancas().getAddress().getHostAddress());
        assertEquals("127.0.0.1", c.enderecoAdmin().getAddress().getHostAddress());
        assertEquals("{\"pronto\":true}", admin("GET", "/saude", "").body());
    }

    @Test
    void reqC03_cobraMesmoQueQuemChamouDesista() throws Exception {
        ligar(30, 1500);
        var pedido = HttpRequest.newBuilder(uri(c.enderecoCobrancas().getPort(), "/cobrancas"))
                .timeout(Duration.ofSeconds(1)).POST(corpo("desistente")).build();

        assertThrows(HttpTimeoutException.class,
                () -> cliente.send(pedido, HttpResponse.BodyHandlers.ofString()));
        assertTrue(chamadas().isEmpty(), "a cobranca so e registrada ao terminar o atendimento");
        esperarParado();

        assertEquals(1, chamadas().size());
        assertEquals("desistente", chamadas().getFirst().get(ID));
        assertEquals("1", chamadas().getFirst().get(COBROU));
    }

    @Test
    void reqC04_aQueFalhaOcupaAVagaResponde503ENaoCobra() throws Exception {
        ligar(1, 100);
        agenda(1, 2, trecho(0, Long.MAX_VALUE, 100, 0, 1.0));

        var resposta = cobrar("x");

        assertEquals(503, resposta.statusCode());
        assertEquals("{\"situacao\":\"FALHA\"}", resposta.body());
        var linha = chamadas().getFirst();
        assertEquals("1", linha.get(FALHOU));
        assertEquals("0", linha.get(COBROU));
        assertTrue(duracaoMs(linha) >= 100);
    }

    @Test
    void reqC05_emModoRedeOFimNaoIncluiOAtrasoEAVagaFicaLivre() throws Exception {
        ligar(1, 50);
        agenda(1, 2, trecho(0, Long.MAX_VALUE, 50, 600, 0));

        long antes = System.nanoTime();
        var respostas = cobrarJuntas(3);
        double totalMs = (System.nanoTime() - antes) / 1e6;

        respostas.forEach(r -> assertEquals(200, r.statusCode()));
        for (var linha : chamadas()) {
            assertTrue(duracaoMs(linha) >= 50 && duracaoMs(linha) < 200, "atendimento: " + duracaoMs(linha));
        }
        // Com uma vaga so: 3 x 50 + 600. Se o atraso prendesse a vaga, seriam 3 x 650.
        assertTrue(totalMs >= 750 && totalMs < 1300, "total: " + totalMs);
    }

    @Test
    void reqC06_estadoMudaSozinhoAntesDuranteEDepoisDoTrecho() throws Exception {
        ligar(30, 1);
        long agora = System.nanoTime();
        agenda(1, 2, trecho(agora + SEGUNDO, agora + 2L * SEGUNDO, 60, 0, 1.0));

        assertEquals(200, cobrar("antes").statusCode());
        dormirAte(agora + SEGUNDO + SEGUNDO / 10);
        assertEquals(503, cobrar("durante").statusCode());
        dormirAte(agora + 2L * SEGUNDO + SEGUNDO / 10);
        assertEquals(200, cobrar("depois").statusCode());

        var linhas = chamadas();
        assertTrue(duracaoMs(linhas.get(0)) < 40);
        assertTrue(duracaoMs(linhas.get(1)) >= 60);
        assertTrue(duracaoMs(linhas.get(2)) < 40);
    }

    @Test
    void reqC06_valeOInstanteEmQueOAtendimentoComeca() throws Exception {
        ligar(1, 1);
        long agora = System.nanoTime();
        agenda(1, 2, trecho(agora, agora + SEGUNDO / 2, 700, 0, 1.0));

        // As duas chegam dentro do trecho; a segunda so comeca depois dele.
        var respostas = cobrarJuntas(2);

        assertEquals(List.of(200, 503), respostas.stream().map(HttpResponse::statusCode).sorted().toList());
    }

    @Test
    void reqC09_drenagemAtendeAFilaEm1msSemLimiteDeVagasEComAAgendaValendo() throws Exception {
        ligar(1, 1);
        long agora = System.nanoTime();
        long fim = agora + 3L * SEGUNDO;
        agenda(1, 2, trecho(0, fim, 1000, 0, 1.0));
        var primeiras = emParalelo(20);
        esperarNaFila(19);

        assertEquals(200, admin("POST", "/drenar", "").statusCode());
        assertTrue(estado().contains("\"drenando\":true"));
        for (var r : primeiras) {
            assertEquals(503, r.join().statusCode(), "a taxa de falha do instante continua valendo");
        }
        assertTrue(System.nanoTime() < fim, "20 x 1 s em uma vaga levariam 20 s");
        dormirAte(fim);
        assertEquals(200, cobrar("depois").statusCode());

        var linhas = chamadas();
        assertEquals(20, linhas.stream().filter(l -> l.get(DRENAGEM).equals("1")).count());
        assertEquals("0", linhas.stream().filter(l -> l.get(SEQ).equals("0")).findFirst().orElseThrow().get(DRENAGEM),
                "a que ja estava em atendimento termina no tempo normal");
        for (var linha : linhas) {
            assertTrue(linha.get(DRENAGEM).equals("0") || duracaoMs(linha) < 100);
        }
    }

    @Test
    void reqC09_zerarDesligaADrenagemEDevolveOLimiteDeVagas() throws Exception {
        ligar(2, 200);
        admin("POST", "/drenar", "");
        cobrarJuntas(5);
        esperarParado();
        agenda(1, 2, trecho(0, Long.MAX_VALUE, 1, 0, 1.0));

        assertEquals(200, admin("POST", "/zerar", "").statusCode());

        assertEquals("{\"emAtendimento\":0,\"naFila\":0,\"aguardandoRede\":0,\"registros\":0,"
                + "\"agendaAtiva\":false,\"drenando\":false}", estado());
        assertTrue(chamadas().isEmpty());
        var chamadasNovas = emParalelo(5);
        esperarNaFila(3); // 5 chamadas, 2 vagas
        for (var r : chamadasNovas) {
            assertEquals(200, r.join().statusCode(), "a agenda foi limpa");
        }
        assertEquals("0", chamadas().getFirst().get(DRENAGEM));
    }

    @Test
    void zerarDevolve409ComChamadaEmAndamento() throws Exception {
        ligar(1, 300);
        var emAndamento = emParalelo(1);
        esperarEstado("\"emAtendimento\":1");

        assertEquals(409, admin("POST", "/zerar", "").statusCode());

        emAndamento.getFirst().join();
        esperarParado();
        assertEquals(1, chamadas().size(), "a zeragem recusada nao apaga nada");
        assertEquals(200, admin("POST", "/zerar", "").statusCode());
    }

    @Test
    void zerarDevolve409EnquantoAguardaARede() throws Exception {
        ligar(1, 1);
        agenda(1, 2, trecho(0, Long.MAX_VALUE, 1, 500, 0));
        var emAndamento = emParalelo(1);
        esperarEstado("\"aguardandoRede\":1");

        assertEquals(409, admin("POST", "/zerar", "").statusCode());
        emAndamento.getFirst().join();
    }

    @Test
    void reqC07_mesmaSementeMesmaSequenciaDeFalhas() throws Exception {
        ligar(30, 1);
        var primeira = falhasCom(11, 22);

        assertEquals(primeira, falhasCom(11, 22));
        assertEquals(primeira, falhasCom(99, 22), "a semente do tempo nao mexe nas falhas");
        assertFalse(primeira.equals(falhasCom(11, 23)));
        long falhas = primeira.stream().filter("1"::equals).count();
        assertTrue(falhas > 40 && falhas < 120, "40% de 200, com folga: " + falhas);
    }

    @Test
    void reqC08_naoEliminaRepeticoes() throws Exception {
        ligar(30, 1);
        cobrar("repetido");
        cobrar("repetido");

        assertEquals(List.of("repetido", "repetido"), chamadas().stream().map(l -> l.get(ID)).toList());
        assertTrue(chamadas().stream().allMatch(l -> l.get(COBROU).equals("1")));
    }

    @Test
    void reqC01_filaFifo() throws Exception {
        ligar(1, 400);
        var respostas = new ArrayList<CompletableFuture<HttpResponse<String>>>();
        for (int i = 0; i < 6; i++) {
            respostas.add(cobrarSemEsperar("p" + i));
            esperarEstado("\"emAtendimento\":1,\"naFila\":" + i);
        }
        respostas.forEach(CompletableFuture::join);

        // O registro sai na ordem em que os atendimentos terminam: com uma vaga, a da fila.
        assertEquals(List.of("p0", "p1", "p2", "p3", "p4", "p5"), chamadas().stream().map(l -> l.get(ID)).toList());
    }

    @Test
    void spec74_csvTemAsColunasDaSpec() throws Exception {
        ligar(1, 1);
        cobrar("r1.adm_blk.SC1-t1-000007");
        Thread.sleep(250); // ao menos duas amostras

        var linhas = admin("GET", "/exportar/chamadas", "").body().split("\n");
        assertEquals("seq,id_pagamento,chegada_ns,inicio_ns,fim_ns,falhou,cobrou,drenagem", linhas[0]);
        assertTrue(linhas[1].matches("0,r1\\.adm_blk\\.SC1-t1-000007,\\d+,\\d+,\\d+,0,1,0"), linhas[1]);

        var amostras = admin("GET", "/exportar/amostras", "").body().split("\n");
        assertEquals("t_ns,em_atendimento,na_fila,aguardando_rede", amostras[0]);
        assertTrue(amostras.length >= 3);
        assertTrue(amostras[1].matches("\\d+,\\d+,\\d+,\\d+"), amostras[1]);
    }

    @Test
    void pedidoInvalidoERecusadoENaoContaComoChamada() throws Exception {
        ligar(1, 1);
        int porta = c.enderecoCobrancas().getPort();
        assertEquals(400, enviar(porta, "POST", "/cobrancas", "{}").statusCode());
        assertEquals(405, enviar(porta, "GET", "/cobrancas", "").statusCode());
        assertEquals(400, admin("POST", "/agenda", "{}").statusCode());
        assertEquals(405, admin("GET", "/zerar", "").statusCode());
        assertTrue(chamadas().isEmpty());
    }

    // --- apoio ---

    private static final int SEQ = 0;
    private static final int ID = 1;
    private static final int INICIO = 3;
    private static final int FIM = 4;
    private static final int FALHOU = 5;
    private static final int COBROU = 6;
    private static final int DRENAGEM = 7;

    /** Liga C com atendimento de duracao fixa (cv 0), para o teste saber o que esperar. */
    private void ligar(int vagas, double mediaMs) throws Exception {
        c = new Adquirente(new Atendimento(vagas, mediaMs, 0), 0, 0);
    }

    private static URI uri(int porta, String caminho) {
        return URI.create("http://127.0.0.1:" + porta + caminho);
    }

    private static HttpRequest.BodyPublisher corpo(String id) {
        return HttpRequest.BodyPublishers.ofString("{\"idPagamento\":\"" + id + "\",\"valorCentavos\":1000}");
    }

    private HttpResponse<String> enviar(int porta, String metodo, String caminho, String corpo) throws Exception {
        var pedido = HttpRequest.newBuilder(uri(porta, caminho))
                .method(metodo, HttpRequest.BodyPublishers.ofString(corpo)).build();
        return cliente.send(pedido, HttpResponse.BodyHandlers.ofString());
    }

    private HttpResponse<String> admin(String metodo, String caminho, String corpo) throws Exception {
        return enviar(c.enderecoAdmin().getPort(), metodo, caminho, corpo);
    }

    private String estado() throws Exception {
        return admin("GET", "/estado", "").body();
    }

    private CompletableFuture<HttpResponse<String>> cobrarSemEsperar(String id) {
        var pedido = HttpRequest.newBuilder(uri(c.enderecoCobrancas().getPort(), "/cobrancas"))
                .POST(corpo(id)).build();
        return cliente.sendAsync(pedido, HttpResponse.BodyHandlers.ofString());
    }

    private HttpResponse<String> cobrar(String id) {
        return cobrarSemEsperar(id).join();
    }

    private List<CompletableFuture<HttpResponse<String>>> emParalelo(int quantas) {
        var respostas = new ArrayList<CompletableFuture<HttpResponse<String>>>();
        for (int i = 0; i < quantas; i++) {
            respostas.add(cobrarSemEsperar("p" + i));
        }
        return respostas;
    }

    private List<HttpResponse<String>> cobrarJuntas(int quantas) {
        return emParalelo(quantas).stream().map(CompletableFuture::join).toList();
    }

    private void agenda(long sementeTempo, long sementeFalha, String trechos) throws Exception {
        var corpo = "{\"sementeTempo\":%d,\"sementeFalha\":%d,\"trechos\":[%s]}"
                .formatted(sementeTempo, sementeFalha, trechos);
        assertEquals(200, admin("POST", "/agenda", corpo).statusCode());
        assertTrue(estado().contains("\"agendaAtiva\":true"));
    }

    private static String trecho(long inicio, long fim, double media, double rede, double erro) {
        return "{\"inicioNs\":%d,\"fimNs\":%d,\"mediaMs\":%s,\"redeMs\":%s,\"erro\":%s}"
                .formatted(inicio, fim, media, rede, erro);
    }

    /** Falhas de 200 chamadas em serie, com 40% de erro. */
    private List<String> falhasCom(long sementeTempo, long sementeFalha) throws Exception {
        assertEquals(200, admin("POST", "/zerar", "").statusCode());
        agenda(sementeTempo, sementeFalha, trecho(0, Long.MAX_VALUE, 1, 0, 0.4));
        for (int i = 0; i < 200; i++) {
            cobrar("p" + i);
        }
        return chamadas().stream().map(l -> l.get(FALHOU)).toList();
    }

    private List<List<String>> chamadas() throws Exception {
        return admin("GET", "/exportar/chamadas", "").body().lines().skip(1)
                .map(l -> List.of(l.split(","))).toList();
    }

    private static double duracaoMs(List<String> linha) {
        return (Long.parseLong(linha.get(FIM)) - Long.parseLong(linha.get(INICIO))) / 1e6;
    }

    private static void dormirAte(long instanteNs) throws InterruptedException {
        Thread.sleep(Duration.ofNanos(Math.max(0, instanteNs - System.nanoTime())));
    }

    private void esperarNaFila(int quantas) throws Exception {
        esperarEstado("\"naFila\":" + quantas + ",");
    }

    private void esperarParado() throws Exception {
        esperarEstado("\"emAtendimento\":0,\"naFila\":0,\"aguardandoRede\":0");
    }

    private void esperarEstado(String trecho) throws Exception {
        long limite = System.nanoTime() + 5L * SEGUNDO;
        while (!estado().contains(trecho)) {
            assertTrue(System.nanoTime() < limite, "esperava " + trecho + "; ficou em " + estado());
            Thread.sleep(5);
        }
    }
}
