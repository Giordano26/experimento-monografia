package br.usp.experimento.gateway;

import io.github.resilience4j.bulkhead.BulkheadFullException;
import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/**
 * POST /pagamentos: grava RECEBIDO, cobra em C, grava o estado final e responde.
 * GET /pagamentos/{id}: so le o banco (SPEC 5.3).
 */
@RestController
class Pagamentos {

    record Pedido(String idPagamento, long valorCentavos) {
    }

    record Situacao(String situacao) {
    }

    record Recusa(String codigo, boolean cobrado) {
    }

    private final Banco banco;
    private final ClienteC clienteC;
    private final TecnicasEmUso tecnicas;

    Pagamentos(Banco banco, ClienteC clienteC, TecnicasEmUso tecnicas) {
        this.banco = banco;
        this.clienteC = clienteC;
        this.tecnicas = tecnicas;
    }

    @PostMapping("/pagamentos")
    ResponseEntity<Object> pagar(@RequestBody Pedido pedido,
            @RequestAttribute(Requisicao.ATRIBUTO) Requisicao requisicao) {
        String id = requisicao.idPagamento; // o do cabecalho, ja conferido; o do corpo tem de ser igual
        if (id.isEmpty() || !id.equals(pedido.idPagamento()) || pedido.valorCentavos() <= 0) {
            return ResponseEntity.badRequest().build();
        }
        banco.receber(id, pedido.valorCentavos(), requisicao.entradaNs);

        String estado;
        ResponseEntity<Object> resposta;
        try {
            tecnicas.atual().cadeia().executar(() -> chamarC(pedido, requisicao));
            estado = "AUTORIZADO";
            resposta = ResponseEntity.ok(new Situacao(estado));
        } catch (FalhaSemCobranca e) {
            estado = "NAO_COBRADO";
            requisicao.codigo = e.codigo();
            resposta = ResponseEntity.status(502).body(new Recusa(requisicao.codigo, false));
        } catch (BulkheadFullException e) {
            estado = "NAO_COBRADO";
            requisicao.codigo = "BULKHEAD_CHEIO";
            resposta = recusaLocal(requisicao.codigo, "1");
        } catch (CallNotPermittedException e) {
            estado = "NAO_COBRADO";
            requisicao.codigo = "CIRCUITO_ABERTO";
            resposta = recusaLocal(requisicao.codigo, "5");
        } catch (SemResposta e) {
            estado = "DESCONHECIDO";
            resposta = ResponseEntity.status(202).body(new Situacao(estado));
        }
        banco.finalizar(id, estado, requisicao.codigo, requisicao.tentativas, System.nanoTime());
        return resposta;
    }

    /** Nao chama C. A admissao, quando ligada, ja agiu no filtro. */
    @GetMapping("/pagamentos/{id}")
    ResponseEntity<Situacao> consultar(@PathVariable("id") String id) {
        return ResponseEntity.of(banco.estado(id).map(Situacao::new));
    }

    /** Se houve tentativa antes, ela falhou sem cobranca: so essas se repetem. Por isso "cobrado" e sempre false. */
    private static ResponseEntity<Object> recusaLocal(String codigo, String retryAfter) {
        return ResponseEntity.status(503).header("Retry-After", retryAfter).body(new Recusa(codigo, false));
    }

    /** Uma tentativa. O valor devolvido nao importa: sem excecao, C cobrou. */
    private Void chamarC(Pedido pedido, Requisicao requisicao) {
        long inicioNs = System.nanoTime();
        requisicao.tentativas++;
        try {
            clienteC.cobrar(pedido.idPagamento(), pedido.valorCentavos());
            return null;
        } finally {
            requisicao.tempoCNs += System.nanoTime() - inicioNs;
        }
    }
}
