package br.usp.experimento.gateway;

/** C nao cobrou, com certeza: resposta 5xx ou falha ao conectar (SPEC 5.1). Pode ser repetida. */
public class FalhaSemCobranca extends RuntimeException {

    private final String codigo;

    public FalhaSemCobranca(String codigo) {
        super(codigo);
        this.codigo = codigo;
    }

    public String codigo() {
        return codigo;
    }
}
