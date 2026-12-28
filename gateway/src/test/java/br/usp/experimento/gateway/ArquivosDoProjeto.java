package br.usp.experimento.gateway;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.TreeMap;
import org.yaml.snakeyaml.Yaml;

/** Le config.yml e compose.yml, para os testes nao repetirem valores. */
final class ArquivosDoProjeto {

    private ArquivosDoProjeto() {
    }

    /** Uma tecnica da secao "gateway" do config.yml, por exemplo "retry". */
    static Map<String, Object> tecnica(String nome) {
        return mapa(mapa(ler("config.yml").get("gateway")).get(nome));
    }

    /** Os parametros simples da secao "gateway", sem as tecnicas. */
    static Map<String, Object> gatewaySemTecnicas() {
        var simples = new TreeMap<>(mapa(ler("config.yml").get("gateway")));
        simples.values().removeIf(valor -> valor instanceof Map);
        return simples;
    }

    /** Toda a secao "gateway", com os nomes que B recebe: GATEWAY_THREADS_MAX, GATEWAY_RETRY_TENTATIVAS... */
    static Map<String, String> variaveisDoGateway() {
        var variaveis = new TreeMap<String, String>();
        mapa(ler("config.yml").get("gateway")).forEach((nome, valor) -> {
            String variavel = "GATEWAY_" + nome.toUpperCase();
            if (valor instanceof Map) {
                mapa(valor).forEach((chave, v) -> variaveis.put(variavel + "_" + chave.toUpperCase(), v.toString()));
            } else {
                variaveis.put(variavel, valor.toString());
            }
        });
        return variaveis;
    }

    static int desistenciaDeAMs() {
        return (int) mapa(ler("config.yml").get("gerador")).get("desistencia_ms");
    }

    static long sloMs() {
        return (int) mapa(ler("config.yml").get("metrica")).get("slo_ms");
    }

    static String imagemDoPostgres() {
        return (String) mapa(mapa(ler("compose.yml").get("services")).get("postgres")).get("image");
    }

    private static Map<String, Object> ler(String arquivo) {
        // O Maven roda os testes dentro de gateway/.
        try {
            return new Yaml().load(Files.readString(Path.of("..", arquivo)));
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> mapa(Object o) {
        return (Map<String, Object>) o;
    }
}
