package br.usp.experimento.gateway;

import static br.usp.experimento.gateway.GatewayDeTeste.esperar;
import static org.assertj.core.api.Assertions.assertThat;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

/** O semaforo da admissao, sozinho (REQ-T03). */
class AdmissaoTest {

    @Test
    void reqT03_quemEsperaEntraPorOrdemDeChegada() throws Exception {
        var admissao = new Admissao(1, 5, 10_000);
        assertThat(admissao.entrar()).isTrue();
        List<Integer> ordem = Collections.synchronizedList(new ArrayList<>());
        var threads = new ArrayList<Thread>();
        for (int i = 0; i < 5; i++) {
            int n = i;
            threads.add(Thread.ofPlatform().start(() -> {
                if (admissao.entrar()) {
                    ordem.add(n);
                    admissao.sair();
                }
            }));
            esperar(n + " na espera", () -> admissao.esperando() == n + 1);
        }

        admissao.sair();
        for (Thread t : threads) {
            t.join();
        }

        assertThat(ordem).containsExactly(0, 1, 2, 3, 4);
        assertThat(admissao.emUso() + admissao.esperando()).isZero();
    }

    @Test
    void reqT03_nuncaPassaDoLimiteEDevolveTodasAsVagas() throws Exception {
        var admissao = new Admissao(40, 20, 100);
        var dentro = new AtomicInteger();
        var maximo = new AtomicInteger();
        var threads = new ArrayList<Thread>();
        for (int i = 0; i < 200; i++) {
            threads.add(Thread.ofPlatform().start(() -> {
                for (int j = 0; j < 50; j++) {
                    if (admissao.entrar()) {
                        maximo.accumulateAndGet(dentro.incrementAndGet(), Math::max);
                        dormir1ms();
                        dentro.decrementAndGet();
                        admissao.sair();
                    }
                }
            }));
        }
        for (Thread t : threads) {
            t.join();
        }

        assertThat(maximo).hasValue(40);
        assertThat(admissao.emUso()).isZero();
        assertThat(admissao.esperando()).isZero();
    }

    private static void dormir1ms() {
        try {
            Thread.sleep(1);
        } catch (InterruptedException e) {
            throw new IllegalStateException(e);
        }
    }
}
