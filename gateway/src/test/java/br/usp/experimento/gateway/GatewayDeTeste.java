package br.usp.experimento.gateway;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.function.BooleanSupplier;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.web.server.servlet.context.ServletWebServerApplicationContext;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.jdbc.core.JdbcTemplate;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;
import tools.jackson.databind.json.JsonMapper;

/** O sistema B de verdade, em portas livres, com os parametros do config.yml e o PostgreSQL do compose.yml. */
final class GatewayDeTeste implements AutoCloseable {

    /** Um so para todos os testes. O Testcontainers o remove ao fim da JVM. */
    static final PostgreSQLContainer BANCO = new PostgreSQLContainer(
            DockerImageName.parse(ArquivosDoProjeto.imagemDoPostgres()).asCompatibleSubstituteFor("postgres"));

    private final HttpClient cliente = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).build();
    private final ConfigurableApplicationContext contexto;
    private final int portaPagamentos;
    private final int portaAdmin;

    /** trocas: "nome=valor", para mudar um parametro so neste teste. */
    GatewayDeTeste(String urlC, String... trocas) {
        var argumentos = new ArrayList<String>();
        propriedades().forEach((nome, valor) -> argumentos.add("--" + nome + "=" + valor));
        argumentos.addAll(List.of("--server.port=0", "--gateway.url-c=" + urlC));
        Arrays.stream(trocas).forEach(troca -> {
            argumentos.removeIf(a -> a.startsWith("--" + troca.split("=")[0] + "="));
            argumentos.add("--" + troca);
        });
        contexto = new SpringApplicationBuilder(Gateway.class).run(argumentos.toArray(String[]::new));
        portaPagamentos = ((ServletWebServerApplicationContext) contexto).getWebServer().getPort();
        portaAdmin = contexto.getBean(Administracao.class).porta();
        jdbc().execute("TRUNCATE pagamento");
    }

    /** O que o orquestrador passa a B, mais o banco de teste e uma porta livre para o admin. */
    static Map<String, String> propriedades() {
        BANCO.start();
        Map<String, String> p = ArquivosDoProjeto.variaveisDoGateway();
        p.put("spring.datasource.url", BANCO.getJdbcUrl());
        p.put("spring.datasource.username", BANCO.getUsername());
        p.put("spring.datasource.password", BANCO.getPassword());
        p.put("gateway.porta-admin", "0");
        return p;
    }

    CompletableFuture<HttpResponse<String>> enviar(String id) {
        return enviar(id, "{\"idPagamento\":\"" + id + "\",\"valorCentavos\":1000}");
    }

    CompletableFuture<HttpResponse<String>> enviar(String id, String corpo) {
        var pedido = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + portaPagamentos + "/pagamentos"))
                .header("Content-Type", "application/json").header("X-Id-Pagamento", id)
                .POST(HttpRequest.BodyPublishers.ofString(corpo)).build();
        return cliente.sendAsync(pedido, HttpResponse.BodyHandlers.ofString());
    }

    /** n pagamentos ao mesmo tempo, com ids prefixo-0, prefixo-1... */
    List<CompletableFuture<HttpResponse<String>>> enviarJuntos(String prefixo, int n) {
        var respostas = new ArrayList<CompletableFuture<HttpResponse<String>>>();
        for (int i = 0; i < n; i++) {
            respostas.add(enviar(prefixo + "-" + i));
        }
        return respostas;
    }

    CompletableFuture<HttpResponse<String>> consultar(String id) {
        var pedido = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + portaPagamentos + "/pagamentos/" + id))
                .build();
        return cliente.sendAsync(pedido, HttpResponse.BodyHandlers.ofString());
    }

    String admin(String caminho) {
        HttpResponse<String> r = chamarAdmin("GET", caminho);
        if (r.statusCode() != 200) {
            throw new AssertionError(caminho + " devolveu " + r.statusCode() + ": " + r.body());
        }
        return r.body();
    }

    /** POST /zerar: devolve o status. */
    int zerar() {
        return chamarAdmin("POST", "/zerar").statusCode();
    }

    private HttpResponse<String> chamarAdmin(String metodo, String caminho) {
        try {
            var pedido = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + portaAdmin + caminho))
                    .method(metodo, HttpRequest.BodyPublishers.noBody()).build();
            return cliente.send(pedido, HttpResponse.BodyHandlers.ofString());
        } catch (IOException | InterruptedException e) {
            throw new AssertionError(caminho + " nao respondeu", e);
        }
    }

    /** Uma linha de b_requisicoes, ja separada em colunas. Espera ela ser gravada. */
    String[] registro(String id) throws InterruptedException {
        esperar("registro de " + id, () -> admin("/exportar/requisicoes").contains("\n" + id + ","));
        return admin("/exportar/requisicoes").lines().filter(l -> l.startsWith(id + ",")).findFirst().orElseThrow()
                .split(",", -1);
    }

    void esperarParar() throws InterruptedException {
        esperar("B parado", () -> estado("emAndamento") + estado("threadsOcupadas") + estado("filaTomcat") == 0);
    }

    /** As tecnicas em uso agora. A zeragem troca todas. */
    TecnicasEmUso.Conjunto tecnicas() {
        return contexto.getBean(TecnicasEmUso.class).atual();
    }

    boolean temFiltroDeAdmissao() {
        return contexto.getBeanNamesForType(FiltroDeAdmissao.class).length > 0;
    }

    int conexoesOciosasComC() {
        return contexto.getBean(ClienteC.class).usoDoPool().getAvailable();
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> adminJson(String caminho) {
        return new JsonMapper().readValue(admin(caminho), Map.class);
    }

    int estado(String campo) {
        return ((Number) adminJson("/estado").get(campo)).intValue();
    }

    /** A linha do pagamento no banco. */
    Map<String, Object> linha(String id) {
        return jdbc().queryForMap("SELECT * FROM pagamento WHERE id_pagamento = ?", id);
    }

    JdbcTemplate jdbc() {
        return contexto.getBean(JdbcTemplate.class);
    }

    static void esperar(String oQue, BooleanSupplier condicao) throws InterruptedException {
        long fimNs = System.nanoTime() + 15_000_000_000L;
        while (!condicao.getAsBoolean()) {
            if (System.nanoTime() > fimNs) {
                throw new AssertionError("nao aconteceu em 15 s: " + oQue);
            }
            Thread.sleep(5);
        }
    }

    @Override
    public void close() {
        contexto.close();
    }
}
