package br.usp.experimento.gateway;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Arrays;
import org.apache.catalina.util.ServerInfo;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.tomcat.TomcatWebServer;
import org.springframework.boot.web.server.servlet.context.ServletWebServerApplicationContext;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/** O gateway sobe com Tomcat e fala com o PostgreSQL da mesma imagem do compose.yml. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class ContextoTest {

    @Autowired
    private ServletWebServerApplicationContext contexto;

    @Autowired
    private JdbcTemplate jdbc;

    @DynamicPropertySource
    static void parametros(DynamicPropertyRegistry propriedades) {
        GatewayDeTeste.propriedades().forEach((nome, valor) -> propriedades.add(nome, () -> valor));
    }

    @Test
    void reqV02_sobeComOTomcatDoSpringBoot4() {
        assertThat(contexto.getWebServer()).isInstanceOf(TomcatWebServer.class);
        assertThat(contexto.getWebServer().getPort()).isPositive();
        assertThat(ServerInfo.getServerNumber()).startsWith("11.0.30");
    }

    @Test
    void reqV03_conectaNoPostgres18() {
        assertThat(jdbc.queryForObject("SHOW server_version", String.class)).startsWith("18.7");
    }

    @Test
    void reqV01_naoHaPecaDoResilience4jNoSpring() {
        assertThat(Arrays.stream(contexto.getBeanDefinitionNames()).map(contexto::getType)
                .filter(tipo -> tipo != null && tipo.getName().startsWith("io.github.resilience4j")))
                .isEmpty();
    }
}
