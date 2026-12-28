package br.usp.experimento.gateway;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.EnableConfigurationProperties;

/** Sistema B: recebe o pagamento, grava, cobra em C, grava o resultado e responde (SPEC 5). */
@SpringBootApplication
@EnableConfigurationProperties(ParametrosDasTecnicas.class)
public class Gateway {

    public static void main(String[] args) {
        SpringApplication.run(Gateway.class, args);
    }
}
