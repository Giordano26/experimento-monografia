package br.usp.experimento.adquirente;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** O que muda em C e quando, em instantes absolutos do relogio monotonico (REQ-C06). */
record Agenda(long sementeTempo, long sementeFalha, List<Trecho> trechos) {

    /** Vale de inicioNs (inclusive) a fimNs (exclusive). mediaMs e o atendimento; redeMs, o atraso depois dele. */
    record Trecho(long inicioNs, long fimNs, double mediaMs, double redeMs, double erro) {

        Trecho {
            if (fimNs < inicioNs || !(mediaMs > 0) || !(redeMs >= 0) || !(erro >= 0 && erro <= 1)) {
                throw new IllegalArgumentException("trecho invalido na agenda");
            }
        }
    }

    private static final Pattern OBJETO = Pattern.compile("\\{[^{}]*}");

    /** O trecho que vale no instante dado. Fora de todos, C e saudavel. */
    Trecho em(long instanteNs, Trecho saudavel) {
        for (Trecho t : trechos) {
            if (t.inicioNs <= instanteNs && instanteNs < t.fimNs) {
                return t;
            }
        }
        return saudavel;
    }

    /** Le o JSON da SPEC 4.2. O JDK nao tem leitor de JSON, e C so usa o JDK: bastam expressoes regulares. */
    static Agenda ler(String json) {
        int lista = json.indexOf("\"trechos\"");
        if (lista < 0) {
            throw new IllegalArgumentException("falta trechos na agenda");
        }
        var trechos = new ArrayList<Trecho>();
        Matcher objetos = OBJETO.matcher(json.substring(lista));
        while (objetos.find()) {
            String t = objetos.group();
            trechos.add(new Trecho(Long.parseLong(numero(t, "inicioNs")), Long.parseLong(numero(t, "fimNs")),
                    Double.parseDouble(numero(t, "mediaMs")), Double.parseDouble(numero(t, "redeMs")),
                    Double.parseDouble(numero(t, "erro"))));
        }
        return new Agenda(Long.parseLong(numero(json, "sementeTempo")),
                Long.parseLong(numero(json, "sementeFalha")), List.copyOf(trechos));
    }

    private static String numero(String json, String campo) {
        Matcher m = Pattern.compile("\"" + campo + "\"\\s*:\\s*(-?[0-9][0-9.eE+-]*)").matcher(json);
        if (!m.find()) {
            throw new IllegalArgumentException("falta " + campo + " na agenda");
        }
        return m.group(1);
    }
}
