package br.usp.experimento.gateway;

/** O que se anota de uma requisicao enquanto ela passa por B. So a thread dela escreve aqui. */
class Requisicao {

    /** Nome do atributo do servlet que a leva do filtro ao controlador. */
    static final String ATRIBUTO = "requisicao";

    final String idPagamento;
    final String tipo;
    final long entradaNs;
    Long admitidoNs; // nulo se nao ha admissao ou se ela recusou
    String codigo; // nulo se nao houve
    int tentativas;
    long tempoCNs; // soma das chamadas a C

    Requisicao(String idPagamento, String tipo, long entradaNs) {
        this.idPagamento = idPagamento;
        this.tipo = tipo;
        this.entradaNs = entradaNs;
    }
}
