package br.usp.experimento.gateway;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.yaml.snakeyaml.Yaml;

/** Le config.yml e compose.yml, para os testes nao repetirem valores. */
final class ArquivosDoProjeto {

    private ArquivosDoProjeto() {
    }

    /** Uma tecnica da secao "gateway" do config.yml, por exemplo "retry". */
    static Map<String, Object> tecnica(String nome) {
        return mapa(mapa(ler("config.yml").get("gateway")).get(nome));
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
