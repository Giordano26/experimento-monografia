package br.usp.experimento.gateway;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Map;
import org.junit.jupiter.api.Test;

class PrazosTest {

    /** A conta da SPEC, com os valores do config.yml. A espera na fila do Tomcat fica de fora, como la. */
    @Test
    void reqT05_bDesisteAntesDeA() {
        Map<String, Object> g = ArquivosDoProjeto.gatewaySemTecnicas();
        Map<String, Object> retry = ArquivosDoProjeto.tecnica("retry");
        int tentativas = (int) retry.get("tentativas");
        double esperas = 0;
        for (int i = 0; i < tentativas - 1; i++) {
            esperas += (int) retry.get("espera_ms") * Math.pow((double) retry.get("multiplicador"), i)
                    * (1 + (double) retry.get("variacao"));
        }
        double piorCasoMs = tentativas * ((int) g.get("timeout_conexao_ms") + (int) g.get("timeout_resposta_ms"))
                + esperas + (int) ArquivosDoProjeto.tecnica("admissao").get("espera_ms");

        assertThat(piorCasoMs).isEqualTo(4300);
        assertThat(piorCasoMs).isLessThan(ArquivosDoProjeto.desistenciaDeAMs());
    }
}
