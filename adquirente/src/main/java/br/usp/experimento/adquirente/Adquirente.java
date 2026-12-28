package br.usp.experimento.adquirente;

import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;

/** Sistema C. Na fase 0, so a rota de saude da administracao; a cobranca vem na fase 1. */
public class Adquirente {

    private static final int PORTA_ADMIN = 18083;

    public static void main(String[] args) throws IOException {
        iniciarAdmin(PORTA_ADMIN);
        System.out.println("adquirente no ar");
    }

    static HttpServer iniciarAdmin(int porta) throws IOException {
        HttpServer servidor = HttpServer.create(new InetSocketAddress("127.0.0.1", porta), 0);
        servidor.createContext("/saude", troca -> {
            byte[] corpo = "{\"pronto\":true}".getBytes(StandardCharsets.UTF_8);
            troca.getResponseHeaders().set("Content-Type", "application/json");
            troca.sendResponseHeaders(200, corpo.length);
            troca.getResponseBody().write(corpo);
            troca.close();
        });
        servidor.start();
        return servidor;
    }
}
