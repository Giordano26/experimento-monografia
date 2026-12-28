package br.usp.experimento.gateway;

import java.util.Optional;
import org.springframework.boot.jdbc.autoconfigure.DataSourceProperties;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.stereotype.Component;

/**
 * Tabela pagamento. Cada comando e uma transacao propria e devolve a conexao na hora (REQ-B03).
 * O admin usa conexao fora do pool: nao espera atras dos pagamentos e nao aparece na medida do pool.
 */
@Component
class Banco {

    private static final String COLUNAS =
            "id_pagamento,valor_centavos,estado,codigo,tentativas,recebido_ns,finalizado_ns";

    private final JdbcTemplate pagamentos;
    private final JdbcTemplate admin;

    Banco(JdbcTemplate pagamentos, DataSourceProperties endereco) {
        this.pagamentos = pagamentos;
        this.admin = new JdbcTemplate(new DriverManagerDataSource(
                endereco.determineUrl(), endereco.determineUsername(), endereco.determinePassword()));
    }

    void receber(String idPagamento, long valorCentavos, long recebidoNs) {
        pagamentos.update("INSERT INTO pagamento (id_pagamento, valor_centavos, estado, recebido_ns) "
                + "VALUES (?, ?, 'RECEBIDO', ?)", idPagamento, valorCentavos, recebidoNs);
    }

    void finalizar(String idPagamento, String estado, String codigo, int tentativas, long finalizadoNs) {
        pagamentos.update("UPDATE pagamento SET estado = ?, codigo = ?, tentativas = ?, finalizado_ns = ? "
                + "WHERE id_pagamento = ?", estado, codigo, tentativas, finalizadoNs, idPagamento);
    }

    /** O estado do pagamento, ou vazio se ele nao existe. Usa o mesmo pool dos pagamentos. */
    Optional<String> estado(String idPagamento) {
        return pagamentos.queryForList("SELECT estado FROM pagamento WHERE id_pagamento = ?", String.class,
                idPagamento).stream().findFirst();
    }

    /** Esvazia a tabela e recria a linha que as consultas leem (SPEC 5.4). */
    void zerar() {
        admin.execute("TRUNCATE pagamento");
        long agoraNs = System.nanoTime();
        admin.update("INSERT INTO pagamento (id_pagamento, valor_centavos, estado, recebido_ns, finalizado_ns) "
                + "VALUES ('consulta-fixa', 1000, 'AUTORIZADO', ?, ?)", agoraNs, agoraNs);
    }

    int linhas() {
        return admin.queryForObject("SELECT count(*) FROM pagamento", Integer.class);
    }

    String csv() {
        var csv = new StringBuilder(COLUNAS).append('\n');
        admin.query("SELECT " + COLUNAS + " FROM pagamento ORDER BY recebido_ns, id_pagamento", linha -> {
            for (int i = 1; i <= 7; i++) {
                String valor = linha.getString(i);
                csv.append(valor == null ? "" : valor).append(i < 7 ? ',' : '\n');
            }
        });
        return csv.toString();
    }
}
