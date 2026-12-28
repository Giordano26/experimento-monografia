package br.usp.experimento.gateway;

import io.github.resilience4j.bulkhead.Bulkhead;
import io.github.resilience4j.bulkhead.BulkheadConfig;
import io.github.resilience4j.bulkhead.BulkheadFullException;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig;
import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig.SlidingWindowType;
import io.github.resilience4j.core.IntervalFunction;
import io.github.resilience4j.retry.Retry;
import io.github.resilience4j.retry.RetryConfig;
import java.time.Duration;

/** Cria os objetos do Resilience4j. Os numeros vem do config.yml (SPEC 5.2). */
final class Tecnicas {

    private Tecnicas() {
    }

    static Bulkhead bulkhead(int limite, int esperaMs) {
        return Bulkhead.of("c", BulkheadConfig.custom()
                .maxConcurrentCalls(limite)
                .maxWaitDuration(Duration.ofMillis(esperaMs))
                .build());
    }

    static CircuitBreaker circuitBreaker(int janelaS, int minimoChamadas, int limiarPct, int abertoS,
            int semiabertoChamadas) {
        return CircuitBreaker.of("c", CircuitBreakerConfig.custom()
                .slidingWindowType(SlidingWindowType.TIME_BASED)
                .slidingWindowSize(janelaS)
                .minimumNumberOfCalls(minimoChamadas)
                .failureRateThreshold(limiarPct)
                .waitDurationInOpenState(Duration.ofSeconds(abertoS))
                .permittedNumberOfCallsInHalfOpenState(semiabertoChamadas)
                // REQ-T04: chamada lenta inerte; so sai de aberto quando chega uma chamada
                .slowCallRateThreshold(100)
                .slowCallDurationThreshold(Duration.ofSeconds(60))
                .automaticTransitionFromOpenToHalfOpenEnabled(false)
                // Sem recordExceptions de proposito: assim toda excecao nao ignorada conta como falha.
                .ignoreExceptions(BulkheadFullException.class)
                .build());
    }

    static Retry retry(int tentativas, int esperaMs, double multiplicador, double variacao) {
        return Retry.of("c", RetryConfig.custom()
                .maxAttempts(tentativas) // inclui a primeira chamada
                .intervalFunction(IntervalFunction.ofExponentialRandomBackoff(esperaMs, multiplicador, variacao))
                .retryExceptions(FalhaSemCobranca.class)
                .build());
    }
}
