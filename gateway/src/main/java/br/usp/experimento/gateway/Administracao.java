package br.usp.experimento.gateway;

import com.sun.net.httpserver.HttpServer;
import jakarta.annotation.PreDestroy;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Supplier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.boot.tomcat.TomcatWebServer;
import org.springframework.boot.web.server.context.WebServerApplicationContext;
import org.springframework.context.event.EventListener;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/** Admin de B (SPEC 5.5), em servidor e porta proprios: responde mesmo com o Tomcat saturado (REQ-B06). */
@Component
class Administracao {

    private final int portaPedida;
    private final Environment ambiente;
    private final Estado estado;
    private final RegistroDeRequisicoes requisicoes;
    private final Banco banco;
    private final JsonMapper json;
    private final ExecutorService threads = Executors.newFixedThreadPool(2);
    private HttpServer servidor;

    /** Porta 0 significa uma porta livre qualquer (testes). */
    Administracao(@Value("${gateway.porta-admin}") int porta, Environment ambiente, Estado estado,
            RegistroDeRequisicoes requisicoes, Banco banco, JsonMapper json) {
        this.portaPedida = porta;
        this.ambiente = ambiente;
        this.estado = estado;
        this.requisicoes = requisicoes;
        this.banco = banco;
        this.json = json;
    }

    /** So sobe com B pronto; por isso GET /saude nao precisa conferir nada. */
    @EventListener
    void iniciar(ApplicationReadyEvent pronto) throws IOException {
        var web = (WebServerApplicationContext) pronto.getApplicationContext();
        estado.iniciar((TomcatWebServer) web.getWebServer());

        servidor = HttpServer.create(new InetSocketAddress("127.0.0.1", portaPedida), 0);
        servidor.setExecutor(threads);
        consulta("/saude", "application/json", () -> "{\"pronto\":true}");
        consulta("/config", "application/json", () -> json.writeValueAsString(config()));
        consulta("/estado", "application/json", () -> json.writeValueAsString(estado.agora()));
        consulta("/exportar/requisicoes", "text/csv", requisicoes::csv);
        consulta("/exportar/amostras", "text/csv", estado::csvAmostras);
        consulta("/exportar/banco", "text/csv", banco::csv);
        servidor.start();
    }

    @PreDestroy
    void parar() {
        if (servidor != null) {
            servidor.stop(0);
            estado.parar();
        }
        threads.shutdown();
    }

    int porta() {
        return servidor.getAddress().getPort();
    }

    private Map<String, Object> config() {
        var config = new LinkedHashMap<String, Object>();
        config.put("profiles", List.of(ambiente.getActiveProfiles()));
        config.putAll(estado.parametros());
        return config;
    }

    private void consulta(String caminho, String tipo, Supplier<String> conteudo) {
        servidor.createContext(caminho, troca -> {
            try (troca) {
                if (!troca.getRequestMethod().equals("GET")) {
                    troca.sendResponseHeaders(405, -1);
                    return;
                }
                byte[] corpo = conteudo.get().getBytes(StandardCharsets.UTF_8);
                troca.getResponseHeaders().set("Content-Type", tipo);
                troca.sendResponseHeaders(200, corpo.length);
                troca.getResponseBody().write(corpo);
            }
        });
    }
}
