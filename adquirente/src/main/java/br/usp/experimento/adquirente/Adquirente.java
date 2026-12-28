package br.usp.experimento.adquirente;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Sistema C: adquirente simulado. Aqui fica so o HTTP; o comportamento esta em Atendimento. */
public class Adquirente {

    private static final int PORTA_COBRANCAS = 18081; // REQ-I02
    private static final int PORTA_ADMIN = 18083;     // REQ-I02
    private static final int BACKLOG = 4096;          // REQ-C01
    private static final Pattern ID_PAGAMENTO = Pattern.compile("\"idPagamento\"\\s*:\\s*\"([\\w.-]+)\"");

    private record Resposta(int http, String corpo) {
    }

    private interface Acao {
        Resposta executar(String corpo);
    }

    private final Atendimento atendimento;
    private final HttpServer cobrancas;
    private final HttpServer admin;

    public static void main(String[] args) throws IOException {
        var atendimento = new Atendimento(Integer.parseInt(variavel("ADQUIRENTE_VAGAS")),
                Double.parseDouble(variavel("ADQUIRENTE_MEDIA_MS")), Double.parseDouble(variavel("ADQUIRENTE_CV")));
        new Adquirente(atendimento, PORTA_COBRANCAS, PORTA_ADMIN);
        System.out.println("adquirente no ar");
    }

    /** Porta 0 significa uma porta livre qualquer (testes). */
    Adquirente(Atendimento atendimento, int portaCobrancas, int portaAdmin) throws IOException {
        this.atendimento = atendimento;
        atendimento.iniciarAmostras();

        cobrancas = HttpServer.create(new InetSocketAddress("127.0.0.1", portaCobrancas), BACKLOG);
        cobrancas.setExecutor(Executors.newVirtualThreadPerTaskExecutor()); // nada limita antes das vagas (REQ-C01)
        rota(cobrancas, "POST", "/cobrancas", this::cobrar);
        cobrancas.start();

        admin = HttpServer.create(new InetSocketAddress("127.0.0.1", portaAdmin), 0);
        admin.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        rota(admin, "GET", "/saude", corpo -> new Resposta(200, "{\"pronto\":true}"));
        rota(admin, "POST", "/zerar", corpo -> atendimento.zerar()
                ? new Resposta(200, "{}") : new Resposta(409, "{\"erro\":\"ha chamada em andamento\"}"));
        rota(admin, "POST", "/agenda", corpo -> {
            atendimento.definirAgenda(Agenda.ler(corpo));
            return new Resposta(200, "{}");
        });
        rota(admin, "POST", "/drenar", corpo -> {
            atendimento.drenar();
            return new Resposta(200, "{}");
        });
        rota(admin, "GET", "/estado", corpo -> new Resposta(200, atendimento.estado()));
        rota(admin, "GET", "/exportar/chamadas", corpo -> new Resposta(200, atendimento.csvChamadas()));
        rota(admin, "GET", "/exportar/amostras", corpo -> new Resposta(200, atendimento.csvAmostras()));
        admin.start();
    }

    InetSocketAddress enderecoCobrancas() {
        return cobrancas.getAddress();
    }

    InetSocketAddress enderecoAdmin() {
        return admin.getAddress();
    }

    void parar() {
        cobrancas.stop(0);
        admin.stop(0);
    }

    private Resposta cobrar(String corpo) {
        Matcher id = ID_PAGAMENTO.matcher(corpo);
        if (!id.find()) {
            throw new IllegalArgumentException("falta idPagamento");
        }
        return atendimento.atender(id.group(1))
                ? new Resposta(200, "{\"situacao\":\"COBRADO\"}") : new Resposta(503, "{\"situacao\":\"FALHA\"}");
    }

    private static void rota(HttpServer servidor, String metodo, String caminho, Acao acao) {
        servidor.createContext(caminho, troca -> {
            String corpo = new String(troca.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            Resposta resposta;
            if (!troca.getRequestMethod().equals(metodo)) {
                resposta = new Resposta(405, "{\"erro\":\"use " + metodo + "\"}");
            } else {
                try {
                    resposta = acao.executar(corpo);
                } catch (IllegalArgumentException e) { // inclui NumberFormatException
                    resposta = new Resposta(400, "{\"erro\":\"pedido invalido\"}");
                }
            }
            responder(troca, caminho.startsWith("/exportar/") ? "text/csv" : "application/json", resposta);
        });
    }

    /** Se quem chamou ja desistiu, a escrita falha e o servidor fecha a conexao. A cobranca ja esta registrada. */
    private static void responder(HttpExchange troca, String tipo, Resposta resposta) throws IOException {
        try (troca) {
            byte[] corpo = resposta.corpo().getBytes(StandardCharsets.UTF_8);
            troca.getResponseHeaders().set("Content-Type", tipo);
            troca.sendResponseHeaders(resposta.http(), corpo.length);
            troca.getResponseBody().write(corpo);
        }
    }

    private static String variavel(String nome) {
        String valor = System.getenv(nome);
        if (valor == null) {
            throw new IllegalStateException("Falta a variavel " + nome + ". Suba C pelo ./exp.");
        }
        return valor;
    }
}
