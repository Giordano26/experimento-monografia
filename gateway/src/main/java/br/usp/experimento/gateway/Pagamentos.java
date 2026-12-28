package br.usp.experimento.gateway;

import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/** POST /pagamentos: grava RECEBIDO, cobra em C, grava o estado final e responde (SPEC 5.3). */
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
    private final CadeiaDeProtecao cadeia = new CadeiaDeProtecao(null, null, null); // tecnicas: fase 4

    Pagamentos(Banco banco, ClienteC clienteC) {
        this.banco = banco;
        this.clienteC = clienteC;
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
            cadeia.executar(() -> chamarC(pedido, requisicao));
            estado = "AUTORIZADO";
            resposta = ResponseEntity.ok(new Situacao(estado));
        } catch (FalhaSemCobranca e) {
            estado = "NAO_COBRADO";
            requisicao.codigo = e.codigo();
            resposta = ResponseEntity.status(502).body(new Recusa(e.codigo(), false));
        } catch (SemResposta e) {
            estado = "DESCONHECIDO";
            resposta = ResponseEntity.status(202).body(new Situacao(estado));
        }
        banco.finalizar(id, estado, requisicao.codigo, requisicao.tentativas, System.nanoTime());
        return resposta;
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
