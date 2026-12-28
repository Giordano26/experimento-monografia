package br.usp.experimento.gateway;

import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

/** Controle de admissao (REQ-T03): ate `limite` em andamento e ate `fila` esperando, por no maximo `esperaMs`. */
class Admissao {

    private final int limite;
    private final int fila;
    private final int esperaMs;
    private final Semaphore vagas;
    private final Semaphore lugaresNaEspera;

    Admissao(int limite, int fila, int esperaMs) {
        this.limite = limite;
        this.fila = fila;
        this.esperaMs = esperaMs;
        this.vagas = new Semaphore(limite, true); // justo: entra por ordem de chegada
        this.lugaresNaEspera = new Semaphore(fila);
    }

    /** Devolve false se recusou. Quem recebe true tem de chamar sair(). */
    boolean entrar() {
        try {
            // Com prazo zero, e nao tryAcquire(): sem prazo, ele furaria a fila de quem espera.
            if (vagas.tryAcquire(0, TimeUnit.MILLISECONDS)) {
                return true;
            }
            if (!lugaresNaEspera.tryAcquire()) {
                return false; // espera cheia: recusa na hora
            }
            try {
                return vagas.tryAcquire(esperaMs, TimeUnit.MILLISECONDS);
            } finally {
                lugaresNaEspera.release();
            }
        } catch (InterruptedException e) { // so quando B esta sendo desligado
            Thread.currentThread().interrupt();
            return false;
        }
    }

    void sair() {
        vagas.release();
    }

    int emUso() {
        return limite - vagas.availablePermits();
    }

    int esperando() {
        return fila - lugaresNaEspera.availablePermits();
    }

    int limite() {
        return limite;
    }

    int fila() {
        return fila;
    }

    int esperaMs() {
        return esperaMs;
    }
}
