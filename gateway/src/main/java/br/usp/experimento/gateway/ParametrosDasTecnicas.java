package br.usp.experimento.gateway;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** Parametros das tecnicas, vindos do config.yml. Sao os mesmos em todas as combinacoes (REQ-T01). */
@ConfigurationProperties("gateway")
record ParametrosDasTecnicas(Admissao admissao, Bulkhead bulkhead, CircuitBreaker circuitBreaker, Retry retry) {

    record Admissao(int limite, int fila, int esperaMs) {
    }

    record Bulkhead(int limite, int esperaMs) {
    }

    record CircuitBreaker(int janelaS, int minimoChamadas, int limiarPct, int abertoS, int semiabertoChamadas) {
    }

    record Retry(int tentativas, int esperaMs, double multiplicador, double variacao) {
    }
}
