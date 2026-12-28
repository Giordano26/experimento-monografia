package br.usp.experimento.gateway;

import java.io.IOException;
import java.net.BindException;
import java.net.ConnectException;
import java.net.NoRouteToHostException;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import org.apache.hc.client5.http.ConnectTimeoutException;
import org.apache.hc.client5.http.classic.methods.HttpPost;
import org.apache.hc.client5.http.config.ConnectionConfig;
import org.apache.hc.client5.http.config.RequestConfig;
import org.apache.hc.client5.http.impl.classic.CloseableHttpClient;
import org.apache.hc.client5.http.impl.classic.HttpClients;
import org.apache.hc.client5.http.impl.io.PoolingHttpClientConnectionManager;
import org.apache.hc.client5.http.impl.io.PoolingHttpClientConnectionManagerBuilder;
import org.apache.hc.core5.http.ConnectionRequestTimeoutException;
import org.apache.hc.core5.http.ContentType;
import org.apache.hc.core5.http.io.entity.StringEntity;
import org.apache.hc.core5.pool.PoolStats;
import org.apache.hc.core5.util.TimeValue;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** Chama C por HTTP e diz o que se sabe da cobranca (SPEC 5.1). */
@Component
class ClienteC {

    static final String FALHA_EXTERNA = "FALHA_EXTERNA";
    static final String C_INACESSIVEL = "C_INACESSIVEL";

    private final String url;
    private final PoolingHttpClientConnectionManager pool;
    private final ConnectionConfig conexao;
    private final RequestConfig pedido;
    private final CloseableHttpClient http;

    ClienteC(@Value("${gateway.url-c}") String url, @Value("${gateway.pool-http}") int conexoes,
            @Value("${gateway.timeout-conexao-ms}") long timeoutConexaoMs,
            @Value("${gateway.timeout-resposta-ms}") long timeoutRespostaMs,
            @Value("${gateway.timeout-obter-conexao-ms}") long timeoutObterConexaoMs) {
        this.url = url;
        conexao = ConnectionConfig.custom().setConnectTimeout(timeoutConexaoMs, TimeUnit.MILLISECONDS).build();
        pedido = RequestConfig.custom()
                .setResponseTimeout(timeoutRespostaMs, TimeUnit.MILLISECONDS)
                .setConnectionRequestTimeout(timeoutObterConexaoMs, TimeUnit.MILLISECONDS).build();
        pool = PoolingHttpClientConnectionManagerBuilder.create()
                .setMaxConnTotal(conexoes)
                .setMaxConnPerRoute(conexoes) // o padrao, 5, seria um bulkhead escondido (REQ-B04)
                .setDefaultConnectionConfig(conexao).build();
        http = HttpClients.custom().setConnectionManager(pool).setDefaultRequestConfig(pedido)
                .disableAutomaticRetries() // o padrao repete todo 503, ate em POST (REQ-B05)
                .build();
    }

    /** Volta sem erro se C cobrou. */
    void cobrar(String idPagamento, long valorCentavos) {
        var post = new HttpPost(url);
        post.setEntity(new StringEntity("{\"idPagamento\":\"%s\",\"valorCentavos\":%d}"
                .formatted(idPagamento, valorCentavos), ContentType.APPLICATION_JSON));
        int status;
        try {
            status = http.execute(post, resposta -> resposta.getCode());
        } catch (IOException e) {
            throw traduzir(e);
        }
        if (status >= 500) {
            throw new FalhaSemCobranca(FALHA_EXTERNA);
        }
        if (status != 200) { // C nunca faz isso; na duvida, nao se afirma "nao cobrado" (REQ-B07)
            throw new SemResposta();
        }
    }

    /**
     * So e "nao cobrado" o que falhou antes do envio. Todo o resto e "sem resposta".
     * ConnectTimeoutException estende SocketTimeoutException: por isso a pergunta e pela de conexao.
     */
    static RuntimeException traduzir(IOException e) {
        boolean antesDoEnvio = e instanceof ConnectTimeoutException      // nao abriu a tempo
                || e instanceof ConnectException                         // recusada
                || e instanceof ConnectionRequestTimeoutException        // pool sem conexao livre
                || e instanceof BindException                            // sem porta local livre
                || e instanceof NoRouteToHostException;
        return antesDoEnvio ? new FalhaSemCobranca(C_INACESSIVEL) : new SemResposta();
    }

    /** So as ociosas; quem zera ja conferiu que nao ha chamada em andamento (REQ-B08). */
    void fecharConexoesOciosas() {
        pool.closeIdle(TimeValue.ZERO_MILLISECONDS);
    }

    PoolStats usoDoPool() {
        return pool.getTotalStats();
    }

    /** Lidos dos objetos em uso, com os nomes do config.yml. */
    Map<String, Object> parametros() {
        var p = new LinkedHashMap<String, Object>();
        p.put("pool_http", Math.min(pool.getMaxTotal(), pool.getDefaultMaxPerRoute()));
        p.put("timeout_conexao_ms", conexao.getConnectTimeout().toMilliseconds());
        p.put("timeout_resposta_ms", pedido.getResponseTimeout().toMilliseconds());
        p.put("timeout_obter_conexao_ms", pedido.getConnectionRequestTimeout().toMilliseconds());
        return p;
    }
}
