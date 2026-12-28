package br.usp.experimento.adquirente;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import org.junit.jupiter.api.Test;

class AdquirenteTest {

    @Test
    void reqI02_adminRespondeEm127001() throws Exception {
        var admin = Adquirente.iniciarAdmin(0); // 0: porta livre qualquer
        try (var cliente = HttpClient.newHttpClient()) {
            var uri = URI.create("http://127.0.0.1:" + admin.getAddress().getPort() + "/saude");
            var resposta = cliente.send(HttpRequest.newBuilder(uri).build(), HttpResponse.BodyHandlers.ofString());

            assertEquals(200, resposta.statusCode());
            assertEquals("{\"pronto\":true}", resposta.body());
            assertEquals("127.0.0.1", admin.getAddress().getAddress().getHostAddress());
        } finally {
            admin.stop(0);
        }
    }
}
