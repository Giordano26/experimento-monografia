package br.usp.experimento.gateway;

import static br.usp.experimento.gateway.GatewayDeTeste.esperar;
import static org.assertj.core.api.Assertions.assertThat;

import br.usp.experimento.adquirente.AdquirenteDeTeste;
import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.concurrent.CompletableFuture;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;

/** As tecnicas, ligadas por profile em B de verdade, contra o C de verdade (SPEC 5 e 12). */
class TecnicasTest {

    /** Profile e nome da mesma tecnica no config.yml. */
    private static final Map<String, String> NOMES = new TreeMap<>(Map.of("admissao", "admissao",
            "bulkhead", "bulkhead", "circuit-breaker", "circuit_breaker", "retry", "retry"));

    private static final String CHEIO = "{\"codigo\":\"BULKHEAD_CHEIO\",\"cobrado\":false}";
    private static final String ABERTO = "{\"codigo\":\"CIRCUITO_ABERTO\",\"cobrado\":false}";
    private static final String SOBRECARGA = "{\"codigo\":\"SOBRECARGA\",\"cobrado\":false}";
    private static final String FALHA = "{\"codigo\":\"FALHA_EXTERNA\",\"cobrado\":false}";

    private static final int LIMITE = parametro("admissao", "limite");
    private static final int FILA = parametro("admissao", "fila");

    private static AdquirenteDeTeste c;

    @BeforeAll
    static void subir() throws Exception {
        c = new AdquirenteDeTeste(300);
    }

    @AfterAll
    static void parar() {
        c.close();
    }

    static List<List<String>> dezesseisCombinacoes() {
        var profiles = List.copyOf(NOMES.keySet());
        var combinacoes = new ArrayList<List<String>>();
        for (int bits = 0; bits < 16; bits++) {
            int b = bits;
            combinacoes.add(profiles.stream().filter(p -> (b >> profiles.indexOf(p) & 1) == 1).toList());
        }
        return combinacoes;
    }

    @ParameterizedTest
    @MethodSource("dezesseisCombinacoes")
    void reqT01_reqB08_combinacaoSobeSoComAsTecnicasPedidasEZeraSemResiduo(List<String> profiles) throws Exception {
        var esperado = new TreeMap<String, Object>(ArquivosDoProjeto.gatewaySemTecnicas());
        esperado.put("profiles", profiles);
        profiles.forEach(p -> esperado.put(NOMES.get(p), ArquivosDoProjeto.tecnica(NOMES.get(p))));
        c.recomecar(5, 0);

        try (var b = com(profiles)) {
            assertThat(b.adminJson("/config")).containsExactlyInAnyOrderEntriesOf(esperado);
            // Sem o profile, a camada nao existe: nao e um limite infinito.
            assertThat(b.temFiltroDeAdmissao()).isEqualTo(profiles.contains("admissao"));
            assertThat(b.tecnicas().admissao() != null).isEqualTo(profiles.contains("admissao"));
            assertThat(b.tecnicas().bulkhead() != null).isEqualTo(profiles.contains("bulkhead"));
            assertThat(b.tecnicas().circuitBreaker() != null).isEqualTo(profiles.contains("circuit-breaker"));
            assertThat(b.tecnicas().retry() != null).isEqualTo(profiles.contains("retry"));

            conferir(b, "ok", 200, "{\"situacao\":\"AUTORIZADO\"}", null, "AUTORIZADO", null, 1);
            b.esperarParar();
            assertThat(b.estado("chamadasNaJanela")).isEqualTo(profiles.contains("circuit-breaker") ? 1 : 0);

            assertThat(b.zerar()).isEqualTo(200);
            conferirTudoEmRepouso(b);
            assertThat(b.adminJson("/config")).containsExactlyInAnyOrderEntriesOf(esperado);
        }
    }

    @Test
    void reqT03_reqB07_recusaNaAdmissaoNaoTemEfeito() throws Exception {
        c.recomecar(2500, 0);
        // Espera longa so neste teste: da tempo de encher a fila e prova que a 21a nao espera.
        try (var b = com(List.of("admissao"), "GATEWAY_ADMISSAO_ESPERA_MS=10000",
                "GATEWAY_TIMEOUT_RESPOSTA_MS=5000")) {
            var dentro = b.enviarJuntos("dentro", LIMITE);
            esperar("admissao cheia", () -> c.emAtendimento() == LIMITE);
            var fila = b.enviarJuntos("fila", FILA);
            esperar("espera cheia", () -> b.estado("admissaoEsperando") == FILA);
            assertThat(b.estado("admissaoEmUso")).isEqualTo(LIMITE);

            HttpResponse<String> recusada = b.enviar("recusada", "isto nao e JSON").join(); // 400, se lesse o corpo
            HttpResponse<String> consulta = b.consultar("consulta-fixa").join();
            assertThat(c.emAtendimento()).as("ainda cheia depois das recusas").isEqualTo(LIMITE);

            assertThat(List.of(recusada, consulta)).allSatisfy(r -> conferirResposta(r, 429, SOBRECARGA, "1"));
            String[] registro = b.registro("recusada");
            assertThat(registro[3]).as("admitido_ns").isEmpty();
            assertThat(List.of(registro[5], registro[6], registro[7])).containsExactly("429", "SOBRECARGA", "0");
            assertThat(tempoEmBMs(registro)).as("recusada na hora").isLessThan(100);
            assertThat(b.jdbc().queryForObject("SELECT count(*) FROM pagamento", Integer.class)).isEqualTo(LIMITE);

            assertThat(todas(dentro)).allSatisfy(r -> assertThat(r.statusCode()).isEqualTo(200));
            assertThat(todas(fila)).allSatisfy(r -> assertThat(r.statusCode()).isEqualTo(200));
            assertThat(c.chamadas()).hasSize(LIMITE + FILA).noneMatch(l -> l.contains("recusada"));
            String[] daFila = b.registro("fila-0");
            assertThat(Long.parseLong(daFila[3])).isBetween(Long.parseLong(daFila[2]), Long.parseLong(daFila[4]));
            b.esperarParar();
            assertThat(b.estado("admissaoEmUso") + b.estado("admissaoEsperando")).isZero();
        }
    }

    @Test
    void reqT03_quemEsperaERecusadoEm100ms() throws Exception {
        c.recomecar(2500, 0);
        try (var b = com(List.of("admissao"), "GATEWAY_TIMEOUT_RESPOSTA_MS=5000")) {
            var dentro = b.enviarJuntos("dentro", LIMITE);
            esperar("admissao cheia", () -> c.emAtendimento() == LIMITE);

            conferirResposta(b.enviar("esperou").join(), 429, SOBRECARGA, "1");

            double ms = tempoEmBMs(b.registro("esperou"));
            System.out.println("recusa depois da espera: " + ms + " ms");
            assertThat(ms).isBetween(100.0, 150.0);
            todas(dentro);
        }
    }

    @Test
    void reqT02_semRespostaNaoSeRepete() throws Exception {
        c.recomecar(1500, 0);
        try (var b = com(List.of("retry"))) {
            conferir(b, "sem", 202, "{\"situacao\":\"DESCONHECIDO\"}", null, "DESCONHECIDO", null, 1);
            Thread.sleep(500); // passaria da primeira espera do retry, que e de ate 150 ms
            esperar("C terminar", () -> c.emAtendimento() == 0);
            assertThat(c.chamadas()).hasSize(1);
        }
    }

    @Test
    void reqT02_ordemDasCamadasDuasFalhasEUmSucesso() throws Exception {
        c.recomecarComSequencia(5, true, true, false);
        try (var b = com(List.of("circuit-breaker", "retry"))) {
            conferir(b, "tres", 200, "{\"situacao\":\"AUTORIZADO\"}", null, "AUTORIZADO", null, 3);

            var medidas = b.tecnicas().circuitBreaker().getMetrics();
            assertThat(medidas.getNumberOfFailedCalls()).isEqualTo(2);
            assertThat(medidas.getNumberOfSuccessfulCalls()).isEqualTo(1);
            assertThat(c.chamadas()).hasSize(3);
        }
    }

    @Test
    void reqT06_tresTentativasComAsEsperasPrevistasVistasPorC() throws Exception {
        c.recomecar(5, 1.0);
        try (var b = com(List.of("retry"))) {
            conferir(b, "falha", 502, FALHA, null, "NAO_COBRADO", "FALHA_EXTERNA", 3);

            List<long[]> chamadas = c.chamadas().stream().map(l -> l.split(","))
                    .map(l -> new long[] {Long.parseLong(l[2]), Long.parseLong(l[4])}).toList(); // chegada e fim
            assertThat(chamadas).hasSize(3);
            // Folga de 50 ms para a ida e a volta pela rede.
            assertThat((chamadas.get(1)[0] - chamadas.get(0)[1]) / 1e6).isBetween(50.0, 201.0);
            assertThat((chamadas.get(2)[0] - chamadas.get(1)[1]) / 1e6).isBetween(100.0, 351.0);
        }
    }

    @Test
    void reqT02_falhaAoConectarSeRepeteEContaNoCircuito() throws Exception {
        int portaSemNinguem;
        try (var s = new java.net.ServerSocket(0)) {
            portaSemNinguem = s.getLocalPort();
        }
        try (var b = new GatewayDeTeste("http://127.0.0.1:" + portaSemNinguem + "/cobrancas",
                "spring.profiles.active=circuit-breaker,retry")) {
            conferir(b, "fora", 502, "{\"codigo\":\"C_INACESSIVEL\",\"cobrado\":false}", null, "NAO_COBRADO",
                    "C_INACESSIVEL", 3);
            assertThat(b.tecnicas().circuitBreaker().getMetrics().getNumberOfFailedCalls()).isEqualTo(3);
        }
    }

    @Test
    void reqT02_repeticaoBarradaPeloCircuitoContinuaNaoCobrada() throws Exception {
        c.recomecar(5, 1.0);
        try (var b = com(List.of("circuit-breaker", "retry"), "GATEWAY_CIRCUIT_BREAKER_MINIMO_CHAMADAS=1")) {
            conferir(b, "barrada", 503, ABERTO, "5", "NAO_COBRADO", "CIRCUITO_ABERTO", 1);
            assertThat(c.chamadas()).hasSize(1);
        }
    }

    @Test
    void reqT02_bulkheadCheioNaoRepeteNemContaNoCircuito() throws Exception {
        int vagas = parametro("bulkhead", "limite");
        c.recomecar(3000, 0);
        try (var b = com(List.of("bulkhead", "circuit-breaker", "retry"), "GATEWAY_TIMEOUT_RESPOSTA_MS=6000")) {
            var ocupam = b.enviarJuntos("ocupa", vagas);
            esperar("bulkhead cheio", () -> c.emAtendimento() == vagas);
            assertThat(b.estado("bulkheadEmUso")).isEqualTo(vagas);

            List<HttpResponse<String>> recusas = todas(b.enviarJuntos("cheio", 100));

            assertThat(c.emAtendimento()).as("ainda cheio depois das recusas").isEqualTo(vagas);
            assertThat(recusas).allSatisfy(r -> conferirResposta(r, 503, CHEIO, "1"));
            assertThat(b.estado("chamadasNaJanela")).isZero();
            assertThat(b.linha("cheio-0")).containsEntry("estado", "NAO_COBRADO")
                    .containsEntry("codigo", "BULKHEAD_CHEIO").containsEntry("tentativas", 0);

            assertThat(todas(ocupam)).allSatisfy(r -> assertThat(r.statusCode()).isEqualTo(200));
            assertThat(c.chamadas()).hasSize(vagas);
            assertThat(b.tecnicas().circuitBreaker().getMetrics().getNumberOfSuccessfulCalls()).isEqualTo(vagas);
            assertThat(b.tecnicas().circuitBreaker().getMetrics().getNumberOfFailedCalls()).isZero();
        }
    }

    @Test
    void reqT02_reqT04_circuitoAbreEBulkheadCheioNoSemiabertoDevolveAPermissao() throws Exception {
        int minimo = parametro("circuit_breaker", "minimo_chamadas");
        int deTeste = parametro("circuit_breaker", "semiaberto_chamadas");
        c.recomecar(5, 1.0);
        try (var b = com(List.of("bulkhead", "circuit-breaker"))) {
            for (int i = 0; i < minimo; i++) {
                assertThat(b.adminJson("/estado")).containsEntry("circuito", "FECHADO");
                assertThat(b.enviar("abre-" + i).join().statusCode()).isEqualTo(502);
            }
            assertThat(b.adminJson("/estado")).containsEntry("circuito", "ABERTO");
            conferir(b, "aberto", 503, ABERTO, "5", "NAO_COBRADO", "CIRCUITO_ABERTO", 0);
            assertThat(c.chamadas()).hasSize(minimo);

            Thread.sleep(parametro("circuit_breaker", "aberto_s") * 1000L + 200);
            assertThat(b.adminJson("/estado")).as("so muda quando chega uma chamada (REQ-T04)")
                    .containsEntry("circuito", "ABERTO");

            var bulkhead = b.tecnicas().bulkhead();
            int ocupadas = 0;
            while (bulkhead.tryAcquirePermission()) {
                ocupadas++;
            }
            for (int i = 0; i < deTeste; i++) {
                conferirResposta(b.enviar("semi-" + i).join(), 503, CHEIO, "1");
            }
            assertThat(b.adminJson("/estado")).containsEntry("circuito", "SEMIABERTO");

            for (int i = 0; i < ocupadas; i++) {
                bulkhead.releasePermission();
            }
            c.recomecar(200, 0);
            var aceitas = b.enviarJuntos("teste", deTeste);
            esperar("todas as de teste em C", () -> c.emAtendimento() == deTeste);
            assertThat(todas(aceitas)).allSatisfy(r -> assertThat(r.statusCode()).isEqualTo(200));
            assertThat(b.adminJson("/estado")).containsEntry("circuito", "FECHADO");
        }
    }

    @Test
    void reqT04_chamadaLentaInerteESemTransicaoAutomatica() {
        try (var b = com(List.of("circuit-breaker"))) {
            CircuitBreakerConfig config = b.tecnicas().circuitBreaker().getCircuitBreakerConfig();
            assertThat(config.getSlowCallRateThreshold()).isEqualTo(100f);
            assertThat(config.getSlowCallDurationThreshold()).isEqualTo(Duration.ofSeconds(60));
            assertThat(config.isAutomaticTransitionFromOpenToHalfOpenEnabled()).isFalse();
        }
    }

    @Test
    void reqB08_zerarNaoDeixaResiduo() throws Exception {
        c.recomecar(5, 1.0);
        try (var b = com(List.of("bulkhead", "circuit-breaker", "retry"))) {
            todas(b.enviarJuntos("antes", 500));
            b.esperarParar();
            assertThat(b.adminJson("/estado")).containsEntry("circuito", "ABERTO").containsEntry("linhasNoBanco", 500)
                    .containsEntry("registros", 500);
            assertThat(b.conexoesOciosasComC()).isPositive();
            var antes = b.tecnicas();
            long zeragemNs = System.nanoTime();

            assertThat(b.zerar()).isEqualTo(200);

            conferirTudoEmRepouso(b);
            assertThat(b.conexoesOciosasComC()).isZero();
            assertThat(b.linha("consulta-fixa")).containsEntry("estado", "AUTORIZADO");
            assertThat(b.admin("/exportar/requisicoes").lines()).as("so o cabecalho").hasSize(1);
            assertThat(b.admin("/exportar/amostras").lines().skip(1))
                    .allSatisfy(l -> assertThat(Long.parseLong(l.split(",")[0])).isGreaterThan(zeragemNs));
            // Objetos novos, e nao reset() nos antigos.
            assertThat(b.tecnicas().bulkhead()).isNotSameAs(antes.bulkhead());
            assertThat(b.tecnicas().circuitBreaker()).isNotSameAs(antes.circuitBreaker());
            assertThat(b.tecnicas().retry()).isNotSameAs(antes.retry());

            c.recomecar(5, 0);
            conferir(b, "depois", 200, "{\"situacao\":\"AUTORIZADO\"}", null, "AUTORIZADO", null, 1);
        }
    }

    @Test
    void reqB08_zerarComRequisicaoEmAndamentoDevolve409ENaoMudaNada() throws Exception {
        c.recomecar(800, 0);
        try (var b = com(List.of("admissao", "bulkhead", "circuit-breaker", "retry"))) {
            var andando = b.enviar("andando");
            esperar("em C", () -> c.emAtendimento() == 1);
            var antes = b.tecnicas();

            assertThat(b.zerar()).isEqualTo(409);

            assertThat(b.tecnicas()).isSameAs(antes);
            assertThat(b.linha("andando")).containsEntry("estado", "RECEBIDO");
            assertThat(andando.join().statusCode()).isEqualTo(200);
            b.esperarParar();
            assertThat(b.zerar()).isEqualTo(200);
        }
    }

    private static GatewayDeTeste com(List<String> profiles, String... trocas) {
        var todas = new ArrayList<>(List.of(trocas));
        todas.add("spring.profiles.active=" + String.join(",", profiles));
        return new GatewayDeTeste(c.url(), todas.toArray(String[]::new));
    }

    /** Uma linha da tabela da SPEC 5.3: resposta, cabecalho e o que ficou no banco. */
    private static void conferir(GatewayDeTeste b, String id, int http, String corpo, String retryAfter,
            String estado, String codigo, int tentativas) {
        conferirResposta(b.enviar(id).join(), http, corpo, retryAfter);
        assertThat(b.linha(id)).containsEntry("estado", estado).containsEntry("codigo", codigo)
                .containsEntry("tentativas", tentativas);
    }

    private static void conferirResposta(HttpResponse<String> r, int http, String corpo, String retryAfter) {
        assertThat(r.statusCode()).isEqualTo(http);
        assertThat(r.body()).isEqualTo(corpo);
        assertThat(r.headers().firstValue("Retry-After").orElse(null)).isEqualTo(retryAfter);
    }

    /** GET /estado igual ao da SPEC 5.5, campo a campo. */
    private static void conferirTudoEmRepouso(GatewayDeTeste b) {
        Map<String, Object> estado = b.adminJson("/estado");
        assertThat(estado).containsEntry("circuito", "FECHADO").containsEntry("linhasNoBanco", 1);
        estado.remove("circuito");
        estado.remove("linhasNoBanco");
        assertThat(estado).hasSize(12).allSatisfy((campo, valor) -> assertThat(valor).as(campo).isEqualTo(0));
    }

    private static double tempoEmBMs(String[] registro) {
        return (Long.parseLong(registro[4]) - Long.parseLong(registro[2])) / 1e6;
    }

    private static List<HttpResponse<String>> todas(List<CompletableFuture<HttpResponse<String>>> respostas) {
        return respostas.stream().map(CompletableFuture::join).toList();
    }

    private static int parametro(String tecnica, String chave) {
        return ((Number) ArquivosDoProjeto.tecnica(tecnica).get(chave)).intValue();
    }
}
