package br.usp.experimento.gateway;

import io.github.resilience4j.bulkhead.Bulkhead;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.retry.Retry;
import java.util.function.Supplier;

/**
 * Unico lugar que define a ordem das camadas (REQ-T02).
 * De fora para dentro: Retry, CircuitBreaker, Bulkhead, HTTP. Camada nula nao existe.
 */
public class CadeiaDeProtecao {

    private final Bulkhead bulkhead;
    private final CircuitBreaker circuitBreaker;
    private final Retry retry;

    public CadeiaDeProtecao(Bulkhead bulkhead, CircuitBreaker circuitBreaker, Retry retry) {
        this.bulkhead = bulkhead;
        this.circuitBreaker = circuitBreaker;
        this.retry = retry;
    }

    public <T> T executar(Supplier<T> chamadaHttp) {
        Supplier<T> c = chamadaHttp;
        if (bulkhead != null)       c = Bulkhead.decorateSupplier(bulkhead, c);
        if (circuitBreaker != null) c = CircuitBreaker.decorateSupplier(circuitBreaker, c);
        if (retry != null)          c = Retry.decorateSupplier(retry, c);
        return c.get();
    }
}
