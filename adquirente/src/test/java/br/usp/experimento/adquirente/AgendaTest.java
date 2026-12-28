package br.usp.experimento.adquirente;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.util.List;
import java.util.Random;
import org.junit.jupiter.api.Test;

class AgendaTest {

    private static final Agenda.Trecho SAUDAVEL = new Agenda.Trecho(0, 0, 105, 0, 0);

    @Test
    void reqC02_mediaECoeficienteDeVariacaoDe100MilSorteios() {
        var sorteio = new Random(20261228);
        int n = 100_000;
        double soma = 0;
        double somaQuadrados = 0;
        for (int i = 0; i < n; i++) {
            double ms = Atendimento.tempoMs(105, 0.2, sorteio.nextGaussian());
            soma += ms;
            somaQuadrados += ms * ms;
        }
        double media = soma / n;
        double cv = Math.sqrt(somaQuadrados / n - media * media) / media;

        assertEquals(105, media, 105 * 0.01);
        assertEquals(0.2, cv, 0.2 * 0.01);
    }

    @Test
    void reqC06_leSementesETrechosComoOPythonOsEscreve() {
        var agenda = Agenda.ler("""
                {"sementeTempo": -9223372036854775808, "sementeFalha": 2, "trechos": [
                 {"inicioNs": 10, "fimNs": 9223372036854775807, "mediaMs": 500, "redeMs": 0, "erro": 1e-05},
                 {"erro": 0.4, "redeMs": 600.5, "mediaMs": 105.0, "fimNs": 10, "inicioNs": 5}]}""");

        assertEquals(new Agenda(Long.MIN_VALUE, 2, List.of(
                new Agenda.Trecho(10, Long.MAX_VALUE, 500, 0, 0.00001),
                new Agenda.Trecho(5, 10, 105, 600.5, 0.4))), agenda);
    }

    @Test
    void reqC06_agendaSemTrechosEAceita() {
        assertEquals(new Agenda(1, 2, List.of()),
                Agenda.ler("{\"sementeTempo\":1,\"sementeFalha\":2,\"trechos\":[]}"));
    }

    @Test
    void reqC06_agendaIncompletaOuAbsurdaERecusada() {
        for (String corpo : List.of(
                "",
                "{\"sementeTempo\":1,\"sementeFalha\":2}",
                "{\"sementeTempo\":1,\"trechos\":[]}",
                "{\"sementeTempo\":1,\"sementeFalha\":2,\"trechos\":[{\"inicioNs\":0,\"fimNs\":9}]}",
                trecho(9, 0, 105, 0, 0),
                trecho(0, 9, 0, 0, 0),
                trecho(0, 9, 105, -1, 0),
                trecho(0, 9, 105, 0, 1.1))) {
            assertThrows(IllegalArgumentException.class, () -> Agenda.ler(corpo), corpo);
        }
    }

    @Test
    void reqC06_foraDosTrechosCESaudavel() {
        var lento = new Agenda.Trecho(100, 200, 500, 0, 0);
        var agenda = new Agenda(1, 2, List.of(lento));

        assertEquals(SAUDAVEL, agenda.em(99, SAUDAVEL));
        assertEquals(lento, agenda.em(100, SAUDAVEL));
        assertEquals(lento, agenda.em(199, SAUDAVEL));
        assertEquals(SAUDAVEL, agenda.em(200, SAUDAVEL));
    }

    private static String trecho(long inicio, long fim, double media, double rede, double erro) {
        return ("{\"sementeTempo\":1,\"sementeFalha\":2,\"trechos\":[{\"inicioNs\":%d,\"fimNs\":%d,"
                + "\"mediaMs\":%s,\"redeMs\":%s,\"erro\":%s}]}").formatted(inicio, fim, media, rede, erro);
    }
}
