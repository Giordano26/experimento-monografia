package br.usp.experimento.gateway;

import static br.usp.experimento.gateway.GatewayDeTeste.esperar;
import static org.assertj.core.api.Assertions.assertThat;

import br.usp.experimento.adquirente.AdquirenteDeTeste;
import java.net.http.HttpResponse;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/** GET /pagamentos/{id}: a consulta que nao depende de C (REQ-M02, SPEC 5.3). */
class ConsultaTest {

    private static final String AUTORIZADO = "{\"situacao\":\"AUTORIZADO\"}";

    private static AdquirenteDeTeste c;

    @BeforeAll
    static void subir() throws Exception {
        c = new AdquirenteDeTeste(300);
    }

    @AfterAll
    static void parar() {
        c.close();
    }

    @Test
    void reqM02_leOBancoENaoChamaC() throws Exception {
        c.recomecar(300, 0);
        try (var b = com("")) {
            assertThat(b.zerar()).isEqualTo(200); // a zeragem cria a consulta-fixa

            conferir(b.consultar("consulta-fixa").join(), 200, AUTORIZADO);
            assertThat(b.consultar("nao-existe").join().statusCode()).isEqualTo(404);
            assertThat(c.chamadas()).isEmpty();
            assertThat(c.emAtendimento()).isZero();
            assertThat(b.estado("linhasNoBanco")).isEqualTo(1);

            var andando = b.enviar("andando");
            esperar("em C", () -> c.emAtendimento() == 1);
            conferir(b.consultar("andando").join(), 200, "{\"situacao\":\"RECEBIDO\"}");
            assertThat(andando.join().statusCode()).isEqualTo(200);
            conferir(b.consultar("andando").join(), 200, AUTORIZADO);
            assertThat(c.chamadas()).as("so a do pagamento").hasSize(1);

            b.esperarParar();
            assertThat(consultasRegistradas(b)).hasSize(4).allSatisfy(l -> {
                assertThat(l[3]).as("sem admissao, admitido_ns fica vazio").isEmpty();
                assertThat(List.of(l[7], l[8])).as("tentativas e tempo_c_us").containsExactly("0", "0");
            });
        }
    }

    @Test
    void reqM02_reqT03_passaPelaAdmissao() throws Exception {
        int limite = ((Number) ArquivosDoProjeto.tecnica("admissao").get("limite")).intValue();
        c.recomecar(2500, 0);
        try (var b = com("admissao", "GATEWAY_TIMEOUT_RESPOSTA_MS=5000")) {
            assertThat(b.zerar()).isEqualTo(200);
            conferir(b.consultar("consulta-fixa").join(), 200, AUTORIZADO);

            var dentro = b.enviarJuntos("dentro", limite);
            esperar("admissao cheia", () -> c.emAtendimento() == limite);
            conferir(b.consultar("consulta-fixa").join(), 429, "{\"codigo\":\"SOBRECARGA\",\"cobrado\":false}");
            assertThat(c.emAtendimento()).as("ainda cheia depois da recusa").isEqualTo(limite);
            dentro.forEach(CompletableFuture::join);

            b.esperarParar();
            List<String[]> registros = consultasRegistradas(b);
            assertThat(registros).hasSize(2);
            assertThat(registros.get(0)[3]).as("admitido_ns da que entrou").isNotEmpty();
            assertThat(registros.get(1)[3]).as("admitido_ns da recusada").isEmpty();
        }
    }

    @Test
    void reqM02_respondeNoPrazoComOBulkheadCheio() throws Exception {
        int vagas = ((Number) ArquivosDoProjeto.tecnica("bulkhead").get("limite")).intValue();
        c.recomecar(3000, 0);
        try (var b = com("bulkhead", "GATEWAY_TIMEOUT_RESPOSTA_MS=6000")) {
            assertThat(b.zerar()).isEqualTo(200);
            var ocupam = b.enviarJuntos("ocupa", vagas);
            esperar("bulkhead cheio", () -> c.emAtendimento() == vagas);
            assertThat(b.enviar("recusado").join().statusCode()).isEqualTo(503);

            var temposMs = new ArrayList<Long>();
            for (int i = 0; i < 50; i++) {
                long inicioNs = System.nanoTime();
                conferir(b.consultar("consulta-fixa").join(), 200, AUTORIZADO);
                temposMs.add((System.nanoTime() - inicioNs) / 1_000_000);
            }

            assertThat(b.estado("bulkheadEmUso")).as("ainda cheio depois das consultas").isEqualTo(vagas);
            System.out.println("consultas com o bulkhead cheio, ms: " + temposMs);
            assertThat(temposMs).allSatisfy(ms -> assertThat(ms).isLessThanOrEqualTo(ArquivosDoProjeto.sloMs()));
            ocupam.forEach(CompletableFuture::join);
            assertThat(c.chamadas()).as("nenhuma consulta chegou a C").hasSize(vagas);
        }
    }

    private static GatewayDeTeste com(String profiles, String... trocas) {
        var todas = new ArrayList<>(List.of(trocas));
        todas.add("spring.profiles.active=" + profiles);
        return new GatewayDeTeste(c.url(), todas.toArray(String[]::new));
    }

    private static void conferir(HttpResponse<String> r, int http, String corpo) {
        assertThat(r.statusCode()).isEqualTo(http);
        assertThat(r.body()).isEqualTo(corpo);
    }

    /** As linhas de b_requisicoes do tipo CONSULTA, separadas em colunas. */
    private static List<String[]> consultasRegistradas(GatewayDeTeste b) {
        return b.admin("/exportar/requisicoes").lines().map(l -> l.split(",", -1))
                .filter(l -> l[1].equals("CONSULTA")).toList();
    }
}
