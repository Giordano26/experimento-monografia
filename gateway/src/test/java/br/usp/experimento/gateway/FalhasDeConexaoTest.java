package br.usp.experimento.gateway;

import static br.usp.experimento.gateway.GatewayDeTeste.esperar;
import static org.assertj.core.api.Assertions.assertThat;

import br.usp.experimento.adquirente.AdquirenteDeTeste;
import java.io.IOException;
import java.net.BindException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketException;
import java.net.SocketTimeoutException;
import java.net.http.HttpResponse;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import org.apache.hc.client5.http.ConnectTimeoutException;
import org.apache.hc.core5.http.ConnectionRequestTimeoutException;
import org.apache.hc.core5.http.NoHttpResponseException;
import org.junit.jupiter.api.Test;

/** O que B conclui quando a conexao com C falha: antes do envio nao houve cobranca; depois, nao se sabe (SPEC 5.1). */
class FalhasDeConexaoTest {

    private static final String INACESSIVEL = "{\"codigo\":\"C_INACESSIVEL\",\"cobrado\":false}";

    @Test
    void reqB07_cDesligadoENaoCobrado() throws Exception {
        int portaSemNinguem;
        try (var s = new ServerSocket(0)) {
            portaSemNinguem = s.getLocalPort();
        }
        try (var b = new GatewayDeTeste("http://127.0.0.1:" + portaSemNinguem + "/cobrancas")) {
            conferir(b, 502, INACESSIVEL, "NAO_COBRADO", "C_INACESSIVEL");
        }
    }

    @Test
    void reqB07_conexaoQueNaoAbreEm250msENaoCobrado() throws Exception {
        // Com a fila de conexoes cheia e ninguem aceitando, o Linux ignora os novos pedidos de conexao.
        var presas = new ArrayList<Socket>();
        try (var mudo = new ServerSocket(0, 1, InetAddress.getLoopbackAddress())) {
            encherFila(mudo, presas);
            try (var b = new GatewayDeTeste("http://127.0.0.1:" + mudo.getLocalPort() + "/cobrancas")) {
                long antesNs = System.nanoTime();
                conferir(b, 502, INACESSIVEL, "NAO_COBRADO", "C_INACESSIVEL");
                assertThat((System.nanoTime() - antesNs) / 1_000_000).isGreaterThanOrEqualTo(250);
            }
        } finally {
            for (Socket s : presas) {
                s.close();
            }
        }
    }

    @Test
    void reqB07_conexaoDerrubadaDepoisDoEnvioEDesconhecido() throws Exception {
        var recebidas = new AtomicInteger();
        try (var derruba = new ServerSocket(0, 50, InetAddress.getLoopbackAddress())) {
            Thread.ofPlatform().daemon().start(() -> {
                while (!derruba.isClosed()) {
                    try (Socket s = derruba.accept()) {
                        s.getInputStream().read(new byte[4096]);
                        recebidas.incrementAndGet();
                    } catch (IOException e) {
                        return; // o teste acabou
                    }
                }
            });
            try (var b = new GatewayDeTeste("http://127.0.0.1:" + derruba.getLocalPort() + "/cobrancas")) {
                conferir(b, 202, "{\"situacao\":\"DESCONHECIDO\"}", "DESCONHECIDO", null);
                assertThat(recebidas).as("sem repeticao escondida (REQ-B05)").hasValue(1);
            }
        }
    }

    @Test
    void reqB07_poolHttpEsgotadoECInacessivel() throws Exception {
        try (var c = new AdquirenteDeTeste(10);
                var b = new GatewayDeTeste(c.url(), "GATEWAY_POOL_HTTP=1")) {
            c.recomecar(900, 0);
            var primeiro = b.enviar("ocupa");
            esperar("a unica conexao ocupada", () -> c.emAtendimento() == 1);

            conferir(b, 502, INACESSIVEL, "NAO_COBRADO", "C_INACESSIVEL");

            assertThat(primeiro.join().statusCode()).isEqualTo(200);
            assertThat(c.chamadas()).hasSize(1).first().asString().contains(",ocupa,");
        }
    }

    @Test
    void reqB07_soFalhaAntesDoEnvioViraNaoCobrado() {
        assertThat(List.of(new ConnectTimeoutException("conexao"), new ConnectionRequestTimeoutException("pool"),
                new java.net.ConnectException("recusada"), new BindException("sem porta livre")))
                .allSatisfy(e -> assertThat(ClienteC.traduzir(e)).isInstanceOf(FalhaSemCobranca.class));
        assertThat(List.of(new SocketTimeoutException("resposta"), new NoHttpResponseException("caiu"),
                new SocketException("Connection reset"), new IOException("outra")))
                .allSatisfy(e -> assertThat(ClienteC.traduzir(e)).isInstanceOf(SemResposta.class));
    }

    private static void encherFila(ServerSocket mudo, List<Socket> presas) throws IOException {
        while (true) {
            var s = new Socket();
            presas.add(s);
            try {
                s.connect(new InetSocketAddress("127.0.0.1", mudo.getLocalPort()), 200);
            } catch (SocketTimeoutException cheia) {
                return;
            }
        }
    }

    private static void conferir(GatewayDeTeste b, int http, String corpo, String estado, String codigo) {
        HttpResponse<String> r = b.enviar("conexao-1").join();
        assertThat(r.statusCode()).isEqualTo(http);
        assertThat(r.body()).isEqualTo(corpo);
        assertThat(b.linha("conexao-1")).containsEntry("estado", estado).containsEntry("codigo", codigo)
                .containsEntry("tentativas", 1);
    }
}
