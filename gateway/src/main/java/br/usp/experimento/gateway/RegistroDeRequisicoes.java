package br.usp.experimento.gateway;

import jakarta.servlet.Filter;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.ServletRequest;
import jakarta.servlet.ServletResponse;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/** Primeiro filtro de B: marca a entrada e a saida de cada requisicao e guarda uma linha de b_requisicoes. */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
class RegistroDeRequisicoes implements Filter {

    private static final String CABECALHO_ID = "X-Id-Pagamento";
    private static final String ID_VALIDO = "[\\w.-]{1,80}"; // o que REQ-A05 gera; dispensa aspas no CSV e no JSON

    private record Linha(Requisicao requisicao, long saidaNs, int http) {
    }

    private final AtomicInteger emAndamento = new AtomicInteger();
    private final List<Linha> linhas = new ArrayList<>(); // sempre com ela travada

    @Override
    public void doFilter(ServletRequest pedido, ServletResponse resposta, FilterChain resto)
            throws IOException, ServletException {
        long entradaNs = System.nanoTime();
        emAndamento.incrementAndGet();
        var http = (HttpServletRequest) pedido;
        String id = http.getHeader(CABECALHO_ID);
        var requisicao = new Requisicao(id != null && id.matches(ID_VALIDO) ? id : "",
                http.getMethod().equals("GET") ? "CONSULTA" : "PAGAMENTO", entradaNs);
        pedido.setAttribute(Requisicao.ATRIBUTO, requisicao);
        int status = 500; // vale se sair por excecao: o Tomcat so escreve o 500 depois
        try {
            resto.doFilter(pedido, resposta);
            status = ((HttpServletResponse) resposta).getStatus();
        } finally {
            var linha = new Linha(requisicao, System.nanoTime(), status);
            synchronized (linhas) {
                linhas.add(linha);
            }
            emAndamento.decrementAndGet();
        }
    }

    int emAndamento() {
        return emAndamento.get();
    }

    int registros() {
        synchronized (linhas) {
            return linhas.size();
        }
    }

    void limpar() {
        synchronized (linhas) {
            linhas.clear();
        }
    }

    String csv() {
        List<Linha> copia;
        synchronized (linhas) {
            copia = List.copyOf(linhas);
        }
        var csv = new StringBuilder(
                "id_pagamento,tipo,entrada_thread_ns,admitido_ns,saida_ns,http,codigo,tentativas,tempo_c_us\n");
        for (Linha l : copia) {
            Requisicao r = l.requisicao();
            csv.append(r.idPagamento).append(',').append(r.tipo).append(',').append(r.entradaNs)
                    .append(',').append(r.admitidoNs == null ? "" : r.admitidoNs).append(',')
                    .append(l.saidaNs()).append(',').append(l.http()).append(',')
                    .append(r.codigo == null ? "" : r.codigo).append(',').append(r.tentativas).append(',')
                    .append(r.tempoCNs / 1000).append('\n');
        }
        return csv.toString();
    }
}
