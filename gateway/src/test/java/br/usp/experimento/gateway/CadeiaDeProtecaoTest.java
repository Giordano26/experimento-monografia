package br.usp.experimento.gateway;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.catchThrowable;

import io.github.resilience4j.bulkhead.Bulkhead;
import io.github.resilience4j.bulkhead.BulkheadFullException;
import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.core.functions.Either;
import io.github.resilience4j.retry.Retry;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

/** Prova, com os parametros do config.yml, a ordem das camadas e o tratamento de excecoes (SPEC 5.1 e 5.2). */
class CadeiaDeProtecaoTest {

    private final Bulkhead bulkhead = novoBulkhead();
    private final CircuitBreaker circuitBreaker = novoCircuitBreaker();
    private final Retry retry = novoRetry();
    private final AtomicInteger chamadas = new AtomicInteger();

    @Test
    void reqT02_duasFalhasEUmSucessoContamSeparadosNoCircuitBreaker() {
        var cadeia = new CadeiaDeProtecao(null, circuitBreaker, retry);

        String resposta = cadeia.executar(() -> {
            if (chamadas.incrementAndGet() <= 2) {
                throw new FalhaSemCobranca("FALHA_EXTERNA");
            }
            return "COBRADO";
        });

        assertThat(resposta).isEqualTo("COBRADO");
        assertThat(circuitBreaker.getMetrics().getNumberOfFailedCalls()).isEqualTo(2);
        assertThat(circuitBreaker.getMetrics().getNumberOfSuccessfulCalls()).isEqualTo(1);
    }

    @Test
    void reqT02_bulkheadFicaDentroDoRetryELiberaAVagaNaEspera() {
        var cadeia = new CadeiaDeProtecao(bulkhead, circuitBreaker, retry);
        int limite = bulkhead.getMetrics().getMaxAllowedConcurrentCalls();
        List<Integer> livresNaEspera = new ArrayList<>();
        retry.getEventPublisher().onRetry(e -> livresNaEspera.add(bulkhead.getMetrics().getAvailableConcurrentCalls()));

        catchThrowable(() -> cadeia.executar(this::falharSemCobranca));

        assertThat(livresNaEspera).containsExactly(limite, limite);
    }

    @Test
    void reqT02_bulkheadCheioNaoContaNoCircuitoENaoERepetido() {
        var cadeia = new CadeiaDeProtecao(bulkhead, circuitBreaker, retry);
        encherBulkhead();
        AtomicInteger repeticoes = new AtomicInteger();
        retry.getEventPublisher().onRetry(e -> repeticoes.incrementAndGet());

        for (int i = 0; i < 100; i++) {
            Throwable erro = catchThrowable(() -> cadeia.executar(this::cobrar));
            assertThat(erro).isExactlyInstanceOf(BulkheadFullException.class);
        }

        assertThat(chamadas).hasValue(0);
        assertThat(repeticoes).hasValue(0);
        assertThat(circuitBreaker.getMetrics().getNumberOfBufferedCalls()).isZero();
        assertThat(circuitBreaker.getState()).isEqualTo(CircuitBreaker.State.CLOSED);
    }

    @Test
    void reqT02_bulkheadCheioNoSemiabertoDevolveAPermissao() {
        var cadeia = new CadeiaDeProtecao(bulkhead, circuitBreaker, null);
        encherBulkhead();
        circuitBreaker.transitionToOpenState();
        circuitBreaker.transitionToHalfOpenState();
        int permitidas = inteiro("circuit_breaker", "semiaberto_chamadas");

        for (int i = 0; i < permitidas; i++) {
            assertThat(catchThrowable(() -> cadeia.executar(this::cobrar)))
                    .isExactlyInstanceOf(BulkheadFullException.class);
        }

        assertThat(circuitBreaker.getState()).isEqualTo(CircuitBreaker.State.HALF_OPEN);
        for (int i = 0; i < permitidas; i++) {
            assertThat(circuitBreaker.tryAcquirePermission()).as("chamada de teste %d", i + 1).isTrue();
        }
        assertThat(circuitBreaker.tryAcquirePermission()).isFalse();
    }

    @Test
    void reqT02_semRespostaSaiDoRetryComOMesmoTipoEContaComoFalha() {
        var cadeia = new CadeiaDeProtecao(bulkhead, circuitBreaker, retry);

        Throwable erro = catchThrowable(() -> cadeia.executar(() -> {
            chamadas.incrementAndGet();
            throw new SemResposta();
        }));

        assertThat(erro).isExactlyInstanceOf(SemResposta.class);
        assertThat(chamadas).hasValue(1);
        assertThat(circuitBreaker.getMetrics().getNumberOfFailedCalls()).isEqualTo(1);
    }

    @Test
    void reqT02_circuitoAbertoSaiDoRetryComOMesmoTipo() {
        var cadeia = new CadeiaDeProtecao(bulkhead, circuitBreaker, retry);
        circuitBreaker.transitionToOpenState();

        Throwable erro = catchThrowable(() -> cadeia.executar(this::cobrar));

        assertThat(erro).isExactlyInstanceOf(CallNotPermittedException.class);
        assertThat(chamadas).hasValue(0);
        assertThat(circuitBreaker.getMetrics().getNumberOfNotPermittedCalls()).isEqualTo(1);
    }

    @Test
    void reqT02_excecaoInesperadaContaComoFalhaENaoComoSucesso() {
        var cadeia = new CadeiaDeProtecao(null, circuitBreaker, retry);

        Throwable erro = catchThrowable(() -> cadeia.executar(() -> {
            chamadas.incrementAndGet();
            throw new IllegalStateException("defeito");
        }));

        assertThat(erro).isExactlyInstanceOf(IllegalStateException.class);
        assertThat(chamadas).hasValue(1);
        assertThat(circuitBreaker.getMetrics().getNumberOfFailedCalls()).isEqualTo(1);
        assertThat(circuitBreaker.getMetrics().getNumberOfSuccessfulCalls()).isZero();
    }

    @Test
    void reqT02_semTecnicasACadeiaSoChama() {
        var cadeia = new CadeiaDeProtecao(null, null, null);

        assertThat(catchThrowable(() -> cadeia.executar(this::falharSemCobranca)))
                .isExactlyInstanceOf(FalhaSemCobranca.class);
        assertThat(chamadas).hasValue(1);
    }

    @Test
    void reqT06_tresTentativasSaoTresChamadasComAsEsperasPrevistas() {
        List<Long> instantesNs = new ArrayList<>();
        List<Long> esperasMs = new ArrayList<>();
        retry.getEventPublisher().onRetry(e -> esperasMs.add(e.getWaitInterval().toMillis()));
        var cadeia = new CadeiaDeProtecao(null, null, retry);

        Throwable erro = catchThrowable(() -> cadeia.executar(() -> {
            instantesNs.add(System.nanoTime());
            throw new FalhaSemCobranca("FALHA_EXTERNA");
        }));

        assertThat(erro).isExactlyInstanceOf(FalhaSemCobranca.class);
        assertThat(instantesNs).hasSize(3);
        assertThat(esperasMs).hasSize(2);
        assertThat(esperasMs.get(0)).isBetween(50L, 151L);
        assertThat(esperasMs.get(1)).isBetween(100L, 301L);
        // A espera aconteceu de verdade: nunca menos que o sorteado.
        for (int i = 0; i < 2; i++) {
            long medidaMs = (instantesNs.get(i + 1) - instantesNs.get(i)) / 1_000_000;
            assertThat(medidaMs).isGreaterThanOrEqualTo(esperasMs.get(i));
        }
    }

    @Test
    void reqT06_esperasSorteadasFicamNaFaixaEVariam() {
        assertThat(sortearEsperas(1)).allSatisfy(ms -> assertThat(ms).isBetween(50L, 151L))
                .anySatisfy(ms -> assertThat(ms).isLessThan(60L))
                .anySatisfy(ms -> assertThat(ms).isGreaterThan(140L));
        assertThat(sortearEsperas(2)).allSatisfy(ms -> assertThat(ms).isBetween(100L, 301L))
                .anySatisfy(ms -> assertThat(ms).isLessThan(120L))
                .anySatisfy(ms -> assertThat(ms).isGreaterThan(280L));
    }

    private List<Long> sortearEsperas(int tentativa) {
        var intervalo = retry.getRetryConfig().getIntervalBiFunction();
        List<Long> esperas = new ArrayList<>();
        for (int i = 0; i < 10_000; i++) {
            esperas.add(intervalo.apply(tentativa, Either.left(new FalhaSemCobranca("FALHA_EXTERNA"))));
        }
        return esperas;
    }

    private String cobrar() {
        chamadas.incrementAndGet();
        return "COBRADO";
    }

    private String falharSemCobranca() {
        chamadas.incrementAndGet();
        throw new FalhaSemCobranca("FALHA_EXTERNA");
    }

    private void encherBulkhead() {
        while (bulkhead.tryAcquirePermission()) {
            // ocupa todas as vagas
        }
    }

    private static Bulkhead novoBulkhead() {
        return Tecnicas.bulkhead(inteiro("bulkhead", "limite"), inteiro("bulkhead", "espera_ms"));
    }

    private static CircuitBreaker novoCircuitBreaker() {
        String t = "circuit_breaker";
        return Tecnicas.circuitBreaker(inteiro(t, "janela_s"), inteiro(t, "minimo_chamadas"),
                inteiro(t, "limiar_pct"), inteiro(t, "aberto_s"), inteiro(t, "semiaberto_chamadas"));
    }

    private static Retry novoRetry() {
        Map<String, Object> r = ArquivosDoProjeto.tecnica("retry");
        return Tecnicas.retry(inteiro("retry", "tentativas"), inteiro("retry", "espera_ms"),
                ((Number) r.get("multiplicador")).doubleValue(), ((Number) r.get("variacao")).doubleValue());
    }

    private static int inteiro(String tecnica, String chave) {
        return ((Number) ArquivosDoProjeto.tecnica(tecnica).get(chave)).intValue();
    }
}
