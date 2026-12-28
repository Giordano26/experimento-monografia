package br.usp.experimento.adquirente;

import java.io.IOException;
import java.util.List;

/** O sistema C de verdade, em portas livres, com tempo fixo. Fica neste pacote para alcancar as classes de C. */
public final class AdquirenteDeTeste implements AutoCloseable {

    private final Atendimento atendimento;
    private final Adquirente adquirente;

    public AdquirenteDeTeste(int vagas) throws IOException {
        atendimento = new Atendimento(vagas, 1, 0);
        adquirente = new Adquirente(atendimento, 0, 0);
    }

    /** Espera acabar o que restou do teste anterior, zera e passa a se comportar assim. */
    public void recomecar(double mediaMs, double erro) throws InterruptedException {
        while (!atendimento.zerar()) {
            Thread.sleep(20);
        }
        var sempre = new Agenda.Trecho(Long.MIN_VALUE, Long.MAX_VALUE, mediaMs, 0, erro);
        atendimento.definirAgenda(new Agenda(1, 2, List.of(sempre)));
    }

    public String url() {
        return "http://127.0.0.1:" + adquirente.enderecoCobrancas().getPort() + "/cobrancas";
    }

    /** Linhas de c_chamadas, sem o cabecalho. So as que ja terminaram o atendimento. */
    public List<String> chamadas() {
        return atendimento.csvChamadas().lines().skip(1).toList();
    }

    public int emAtendimento() {
        return Integer.parseInt(atendimento.estado().replaceAll(".*\"emAtendimento\":(\\d+).*", "$1"));
    }

    @Override
    public void close() {
        adquirente.parar();
    }
}
