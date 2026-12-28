package br.usp.experimento.gateway;

import com.zaxxer.hikari.HikariDataSource;
import com.zaxxer.hikari.HikariPoolMXBean;
import io.github.resilience4j.bulkhead.Bulkhead;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.apache.coyote.AbstractProtocol;
import org.apache.hc.core5.pool.PoolStats;
import org.apache.tomcat.util.threads.ThreadPoolExecutor; // nao e a de java.util.concurrent (REQ-B09)
import org.springframework.boot.tomcat.TomcatWebServer;
import org.springframework.stereotype.Component;

/** Le o estado e os parametros de B nos objetos em uso, e guarda uma amostra a cada 100 ms (REQ-B09). */
@Component
class Estado {

    private static final long INTERVALO_AMOSTRAS_MS = 100;

    private record Amostra(long tNs, Map<String, Object> campos) {
    }

    private final RegistroDeRequisicoes requisicoes;
    private final ClienteC clienteC;
    private final HikariDataSource poolBanco;
    private final Banco banco;
    private final TecnicasEmUso tecnicas;
    private final List<Amostra> amostras = new ArrayList<>(); // sempre com ela travada
    private AbstractProtocol<?> conector;
    private ThreadPoolExecutor threads;
    private Thread amostrador;

    Estado(RegistroDeRequisicoes requisicoes, ClienteC clienteC, HikariDataSource poolBanco, Banco banco,
            TecnicasEmUso tecnicas) {
        this.requisicoes = requisicoes;
        this.clienteC = clienteC;
        this.poolBanco = poolBanco;
        this.banco = banco;
        this.tecnicas = tecnicas;
    }

    /** O executor do Tomcat so existe depois que o servidor sobe. */
    void iniciar(TomcatWebServer servidor) {
        conector = (AbstractProtocol<?>) servidor.getTomcat().getConnector().getProtocolHandler();
        threads = (ThreadPoolExecutor) conector.getExecutor();
        amostrador = Thread.ofPlatform().daemon().name("amostras").start(this::amostrar);
    }

    void parar() {
        amostrador.interrupt();
    }

    private void amostrar() {
        try {
            while (true) {
                var amostra = new Amostra(System.nanoTime(), campos("")); // contar linhas pesaria no banco
                synchronized (amostras) {
                    amostras.add(amostra);
                }
                Thread.sleep(INTERVALO_AMOSTRAS_MS);
            }
        } catch (InterruptedException e) {
            // parar() foi chamado
        }
    }

    /** O corpo de GET /estado. */
    Map<String, Object> agora() {
        return campos(banco.linhas());
    }

    private Map<String, Object> campos(Object linhasNoBanco) {
        PoolStats http = clienteC.usoDoPool();
        HikariPoolMXBean conexoes = poolBanco.getHikariPoolMXBean();
        TecnicasEmUso.Conjunto t = tecnicas.atual();
        var c = new LinkedHashMap<String, Object>();
        c.put("emAndamento", requisicoes.emAndamento());
        c.put("threadsOcupadas", threads.getActiveCount());
        c.put("filaTomcat", threads.getQueue().size());
        // Sem a tecnica, o campo mostra o valor de repouso.
        c.put("admissaoEmUso", t.admissao() == null ? 0 : t.admissao().emUso());
        c.put("admissaoEsperando", t.admissao() == null ? 0 : t.admissao().esperando());
        c.put("bulkheadEmUso", t.bulkhead() == null ? 0 : emUso(t.bulkhead().getMetrics()));
        c.put("circuito", t.circuitBreaker() == null ? "FECHADO" : nome(t.circuitBreaker().getState()));
        c.put("chamadasNaJanela", t.circuitBreaker() == null ? 0
                : t.circuitBreaker().getMetrics().getNumberOfBufferedCalls());
        c.put("poolHttpEmUso", http.getLeased());
        c.put("poolHttpEsperando", http.getPending());
        c.put("poolBancoEmUso", conexoes.getActiveConnections());
        c.put("poolBancoEsperando", conexoes.getThreadsAwaitingConnection());
        c.put("linhasNoBanco", linhasNoBanco);
        c.put("registros", requisicoes.registros());
        return c;
    }

    private static int emUso(Bulkhead.Metrics bulkhead) {
        return bulkhead.getMaxAllowedConcurrentCalls() - bulkhead.getAvailableConcurrentCalls();
    }

    private static String nome(CircuitBreaker.State estado) {
        return switch (estado) {
            case CLOSED -> "FECHADO";
            case OPEN -> "ABERTO";
            case HALF_OPEN -> "SEMIABERTO";
            default -> throw new IllegalStateException("estado que B nunca usa: " + estado);
        };
    }

    /** Inclui quem espera na fila do Tomcat e a thread que ainda nao chegou ao primeiro filtro. */
    boolean haRequisicaoEmAndamento() {
        return requisicoes.emAndamento() + threads.getActiveCount() + threads.getQueue().size() > 0;
    }

    void limparAmostras() {
        synchronized (amostras) {
            amostras.clear();
        }
    }

    /** Parametros efetivos, com os nomes do config.yml. */
    Map<String, Object> parametros() {
        var p = new LinkedHashMap<String, Object>();
        p.put("threads_max", threads.getMaximumPoolSize());
        p.put("max_connections", conector.getMaxConnections());
        p.put("accept_count", conector.getAcceptCount());
        p.put("pool_banco", poolBanco.getMaximumPoolSize());
        p.putAll(clienteC.parametros());
        p.putAll(tecnicas.emVigor());
        return p;
    }

    String csvAmostras() {
        List<Amostra> copia;
        synchronized (amostras) {
            copia = List.copyOf(amostras);
        }
        var csv = new StringBuilder("t_ns,").append(String.join(",", campos("").keySet())).append('\n');
        for (Amostra a : copia) {
            csv.append(a.tNs()).append(',').append(a.campos().values().stream().map(Object::toString)
                    .collect(Collectors.joining(","))).append('\n');
        }
        return csv.toString();
    }
}
