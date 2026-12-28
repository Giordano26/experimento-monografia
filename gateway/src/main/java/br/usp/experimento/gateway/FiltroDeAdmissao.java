package br.usp.experimento.gateway;

import jakarta.servlet.Filter;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.ServletRequest;
import jakarta.servlet.ServletResponse;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import org.springframework.context.annotation.Profile;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/**
 * Aplica a admissao a pagamentos e consultas, logo depois do registro e antes de tudo o mais:
 * a recusa nao le o corpo, nao grava no banco e nao chama C (REQ-T03). Sem o profile, nao existe.
 */
@Component
@Profile(TecnicasEmUso.ADMISSAO)
@Order(Ordered.HIGHEST_PRECEDENCE + 1)
class FiltroDeAdmissao implements Filter {

    private static final String CODIGO = "SOBRECARGA";

    private final TecnicasEmUso tecnicas;

    FiltroDeAdmissao(TecnicasEmUso tecnicas) {
        this.tecnicas = tecnicas;
    }

    @Override
    public void doFilter(ServletRequest pedido, ServletResponse resposta, FilterChain resto)
            throws IOException, ServletException {
        var requisicao = (Requisicao) pedido.getAttribute(Requisicao.ATRIBUTO);
        Admissao admissao = tecnicas.atual().admissao(); // a mesma na entrada e na saida
        if (!admissao.entrar()) {
            requisicao.codigo = CODIGO;
            recusar((HttpServletResponse) resposta);
            return;
        }
        try {
            requisicao.admitidoNs = System.nanoTime();
            resto.doFilter(pedido, resposta);
        } finally {
            admissao.sair();
        }
    }

    private static void recusar(HttpServletResponse resposta) throws IOException {
        resposta.setStatus(429);
        resposta.setHeader("Retry-After", "1");
        resposta.setContentType("application/json");
        resposta.getWriter().write("{\"codigo\":\"" + CODIGO + "\",\"cobrado\":false}");
    }
}
