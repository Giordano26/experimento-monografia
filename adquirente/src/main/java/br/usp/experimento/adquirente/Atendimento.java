package br.usp.experimento.adquirente;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import java.util.concurrent.Semaphore;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * O que C faz com cada chamada: espera uma vaga, atende, cobra ou falha, libera a vaga
 * e, em lentidao de rede, atrasa a resposta. Quem chama fica bloqueado ate o fim.
 */
class Atendimento {

    /** Uma linha de c_chamadas (SPEC 7.4). */
    record Chamada(int seq, String idPagamento, long chegadaNs, long inicioNs, long fimNs,
                   boolean falhou, boolean drenagem) {
    }

    /** Uma linha de c_amostras (SPEC 7.4). */
    record Amostra(long tNs, int emAtendimento, int naFila, int aguardandoRede) {
    }

    private static final double DRENAGEM_MS = 1;               // REQ-C09
    private static final int SEM_LIMITE_DE_VAGAS = 1_000_000;  // REQ-C09
    private static final long INTERVALO_AMOSTRAS_MS = 100;     // SPEC 3.3
    /** Enquanto nenhuma agenda chega, C e saudavel e as sementes sao estas. */
    private static final Agenda SEM_AGENDA = new Agenda(0, 1, List.of());

    private final int numeroDeVagas;
    private final double cv;
    private final Agenda.Trecho saudavel;

    private final AtomicInteger naFila = new AtomicInteger();
    private final AtomicInteger emAtendimento = new AtomicInteger();
    private final AtomicInteger aguardandoRede = new AtomicInteger();

    // Trocados so com o objeto travado (synchronized).
    private volatile Semaphore vagas;
    private volatile Agenda agenda;
    private volatile boolean drenando;
    private Random sorteioTempo;
    private Random sorteioFalha;
    private int proximaSeq;
    private List<Chamada> chamadas;
    private List<Amostra> amostras;

    Atendimento(int numeroDeVagas, double mediaMs, double cv) {
        this.numeroDeVagas = numeroDeVagas;
        this.cv = cv;
        this.saudavel = new Agenda.Trecho(0, 0, mediaMs, 0, 0);
        zerar();
    }

    /** Atende uma chamada ate o fim. Devolve true se cobrou. */
    boolean atender(String idPagamento) {
        long chegadaNs = System.nanoTime();
        int seq;
        double z;
        double sorteDaFalha;
        synchronized (this) { // a n-esima chamada leva o n-esimo sorteio de cada gerador (REQ-C07)
            seq = proximaSeq++;
            z = sorteioTempo.nextGaussian();
            sorteDaFalha = sorteioFalha.nextDouble();
            naFila.incrementAndGet();
        }

        Semaphore vagas = this.vagas;
        vagas.acquireUninterruptibly();
        emAtendimento.incrementAndGet(); // antes de sair da fila: a chamada nunca some da contagem
        naFila.decrementAndGet();

        long inicioNs = System.nanoTime();
        boolean drenagem = drenando;
        Agenda.Trecho trecho = agenda.em(inicioNs, saudavel);
        boolean falhou = sorteDaFalha < trecho.erro();
        dormir(drenagem ? DRENAGEM_MS : tempoMs(trecho.mediaMs(), cv, z));
        long fimNs = System.nanoTime();
        synchronized (this) {
            chamadas.add(new Chamada(seq, idPagamento, chegadaNs, inicioNs, fimNs, falhou, drenagem));
        }

        boolean atrasoDeRede = trecho.redeMs() > 0;
        if (atrasoDeRede) {
            aguardandoRede.incrementAndGet();
        }
        emAtendimento.decrementAndGet();
        vagas.release();
        if (atrasoDeRede) { // depois de liberar a vaga: a capacidade nao muda (REQ-C05)
            dormir(trecho.redeMs());
            aguardandoRede.decrementAndGet();
        }
        return !falhou;
    }

    /** Log-normal com media m e coeficiente de variacao cv; z e normal padrao (REQ-C02). */
    static double tempoMs(double m, double cv, double z) {
        double variancia = Math.log(1 + cv * cv);
        return m * Math.exp(Math.sqrt(variancia) * z - variancia / 2);
    }

    synchronized void definirAgenda(Agenda nova) {
        agenda = nova;
        sorteioTempo = new Random(nova.sementeTempo());
        sorteioFalha = new Random(nova.sementeFalha());
    }

    synchronized void drenar() {
        if (!drenando) {
            drenando = true;
            vagas.release(SEM_LIMITE_DE_VAGAS); // solta a fila inteira
        }
    }

    /** Volta ao estado inicial. Devolve false, sem mudar nada, se houver chamada em andamento. */
    final synchronized boolean zerar() {
        if (naFila.get() + emAtendimento.get() + aguardandoRede.get() > 0) {
            return false;
        }
        vagas = new Semaphore(numeroDeVagas, true); // justo: fila FIFO (REQ-C01)
        drenando = false;
        definirAgenda(SEM_AGENDA);
        proximaSeq = 0;
        chamadas = new ArrayList<>();
        amostras = new ArrayList<>();
        return true;
    }

    /** Amostra o estado em uma thread propria, ate o programa acabar. */
    void iniciarAmostras() {
        Thread.ofPlatform().daemon().name("amostras").start(() -> {
            while (true) {
                synchronized (this) {
                    amostras.add(new Amostra(System.nanoTime(), emAtendimento.get(), naFila.get(),
                            aguardandoRede.get()));
                }
                dormir(INTERVALO_AMOSTRAS_MS);
            }
        });
    }

    synchronized String estado() {
        return ("{\"emAtendimento\":%d,\"naFila\":%d,\"aguardandoRede\":%d,\"registros\":%d,"
                + "\"agendaAtiva\":%b,\"drenando\":%b}").formatted(emAtendimento.get(), naFila.get(),
                aguardandoRede.get(), chamadas.size(), agenda != SEM_AGENDA, drenando);
    }

    String csvChamadas() {
        var csv = new StringBuilder("seq,id_pagamento,chegada_ns,inicio_ns,fim_ns,falhou,cobrou,drenagem\n");
        for (Chamada c : copiaDasChamadas()) {
            csv.append(c.seq()).append(',').append(c.idPagamento()).append(',').append(c.chegadaNs()).append(',')
                    .append(c.inicioNs()).append(',').append(c.fimNs()).append(',').append(c.falhou() ? 1 : 0)
                    .append(',').append(c.falhou() ? 0 : 1).append(',').append(c.drenagem() ? 1 : 0).append('\n');
        }
        return csv.toString();
    }

    String csvAmostras() {
        var csv = new StringBuilder("t_ns,em_atendimento,na_fila,aguardando_rede\n");
        for (Amostra a : copiaDasAmostras()) {
            csv.append(a.tNs()).append(',').append(a.emAtendimento()).append(',').append(a.naFila()).append(',')
                    .append(a.aguardandoRede()).append('\n');
        }
        return csv.toString();
    }

    // Copia com o objeto travado; o texto e montado fora da trava, para nao segurar quem chama.
    private synchronized List<Chamada> copiaDasChamadas() {
        return List.copyOf(chamadas);
    }

    private synchronized List<Amostra> copiaDasAmostras() {
        return List.copyOf(amostras);
    }

    private static void dormir(double ms) {
        try {
            Thread.sleep(Duration.ofNanos(Math.round(ms * 1e6)));
        } catch (InterruptedException e) {
            throw new IllegalStateException("ninguem interrompe o atendimento em C (REQ-C03)", e);
        }
    }
}
