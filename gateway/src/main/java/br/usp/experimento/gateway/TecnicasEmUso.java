package br.usp.experimento.gateway;

import io.github.resilience4j.bulkhead.Bulkhead;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.retry.Retry;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.core.env.Environment;
import org.springframework.core.env.Profiles;
import org.springframework.stereotype.Component;

/**
 * As tecnicas ligadas pelos profiles. Tecnica desligada e nula: a camada nao existe (SPEC 5.2).
 * Todo estado de tecnica vive nestes objetos, e a zeragem cria outros (REQ-B08).
 */
@Component
class TecnicasEmUso {

    static final String ADMISSAO = "admissao";
    static final String BULKHEAD = "bulkhead";
    static final String CIRCUIT_BREAKER = "circuit-breaker";
    static final String RETRY = "retry";

    record Conjunto(Admissao admissao, Bulkhead bulkhead, CircuitBreaker circuitBreaker, Retry retry,
            CadeiaDeProtecao cadeia) {
    }

    private final Environment ambiente;
    private final ParametrosDasTecnicas parametros;
    private volatile Conjunto atual;

    TecnicasEmUso(Environment ambiente, ParametrosDasTecnicas parametros) {
        this.ambiente = ambiente;
        this.parametros = parametros;
        recriar();
    }

    Conjunto atual() {
        return atual;
    }

    final void recriar() {
        var a = parametros.admissao();
        var b = parametros.bulkhead();
        var c = parametros.circuitBreaker();
        var r = parametros.retry();
        Admissao admissao = ligada(ADMISSAO) ? new Admissao(a.limite(), a.fila(), a.esperaMs()) : null;
        Bulkhead bulkhead = ligada(BULKHEAD) ? Tecnicas.bulkhead(b.limite(), b.esperaMs()) : null;
        CircuitBreaker circuitBreaker = ligada(CIRCUIT_BREAKER) ? Tecnicas.circuitBreaker(c.janelaS(),
                c.minimoChamadas(), c.limiarPct(), c.abertoS(), c.semiabertoChamadas()) : null;
        Retry retry = ligada(RETRY)
                ? Tecnicas.retry(r.tentativas(), r.esperaMs(), r.multiplicador(), r.variacao()) : null;
        atual = new Conjunto(admissao, bulkhead, circuitBreaker, retry,
                new CadeiaDeProtecao(bulkhead, circuitBreaker, retry));
    }

    private boolean ligada(String profile) {
        return ambiente.acceptsProfiles(Profiles.of(profile));
    }

    /** So as tecnicas ligadas, com os nomes do config.yml e os valores lidos dos objetos em uso. */
    Map<String, Object> emVigor() {
        Conjunto t = atual;
        var p = new LinkedHashMap<String, Object>();
        if (t.admissao() != null) {
            p.put("admissao", Map.of("limite", t.admissao().limite(), "fila", t.admissao().fila(),
                    "espera_ms", t.admissao().esperaMs()));
        }
        if (t.bulkhead() != null) {
            var c = t.bulkhead().getBulkheadConfig();
            p.put("bulkhead", Map.of("limite", c.getMaxConcurrentCalls(),
                    "espera_ms", c.getMaxWaitDuration().toMillis()));
        }
        if (t.circuitBreaker() != null) {
            var c = t.circuitBreaker().getCircuitBreakerConfig();
            p.put("circuit_breaker", Map.of("janela_s", c.getSlidingWindowSize(),
                    "minimo_chamadas", c.getMinimumNumberOfCalls(),
                    "limiar_pct", (int) c.getFailureRateThreshold(),
                    "aberto_s", c.getWaitIntervalFunctionInOpenState().apply(1) / 1000,
                    "semiaberto_chamadas", c.getPermittedNumberOfCallsInHalfOpenState()));
        }
        if (t.retry() != null) {
            // O Resilience4j nao devolve os numeros da funcao de espera: estes tres sao os usados para cria-la.
            var r = parametros.retry();
            p.put("retry", Map.of("tentativas", t.retry().getRetryConfig().getMaxAttempts(),
                    "espera_ms", r.esperaMs(), "multiplicador", r.multiplicador(), "variacao", r.variacao()));
        }
        return p;
    }
}
