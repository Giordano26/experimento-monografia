package br.usp.experimento.gateway;

import static br.usp.experimento.gateway.GatewayDeTeste.esperar;
import static org.assertj.core.api.Assertions.assertThat;

import br.usp.experimento.adquirente.AdquirenteDeTeste;
import java.net.http.HttpResponse;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/** B sem tecnicas (combinacao base) contra o C de verdade (SPEC 5 e 12). */
class GatewayBaseTest {

    private static final int VAGAS_DE_C = 300;
    private static final int THREADS = parametro("threads_max");

    private static AdquirenteDeTeste c;
    private static GatewayDeTeste b;

    @BeforeAll
    static void subir() throws Exception {
        c = new AdquirenteDeTeste(VAGAS_DE_C);
        b = new GatewayDeTeste(c.url());
    }

    @AfterAll
    static void parar() {
        b.close();
        c.close();
    }

    @AfterEach
    void nadaFicaEmAndamento() throws Exception {
        esperar("B parado", () -> b.estado("emAndamento") + b.estado("threadsOcupadas") + b.estado("filaTomcat") == 0);
    }

    @Test
    void reqB05_naoHaRepeticaoEscondida() throws Exception {
        c.recomecar(5, 1.0);

        List<HttpResponse<String>> respostas = esperarTodas(b.enviarJuntos("b05", 50));

        assertThat(respostas).allSatisfy(r -> assertThat(r.statusCode()).isEqualTo(502));
        assertThat(c.chamadas()).hasSize(50);
    }

    @Test
    void reqB04_naoHaLimiteEscondidoAntesDeC() throws Exception {
        c.recomecar(900, 0);

        var respostas = b.enviarJuntos("b04", THREADS);

        esperar(THREADS + " em atendimento em C", () -> c.emAtendimento() == THREADS);
        esperarTodas(respostas);
        assertThat(c.chamadas()).hasSize(THREADS);
    }

    @Test
    void reqB03_nenhumaConexaoDoBancoFicaPresaEnquantoCAtende() throws Exception {
        c.recomecar(800, 0);
        int maisQueOPool = 2 * parametro("pool_banco");

        var respostas = b.enviarJuntos("b03", maisQueOPool);

        esperar("todos em C", () -> c.emAtendimento() == maisQueOPool);
        Map<String, Object> estado = b.adminJson("/estado");
        assertThat(estado).containsEntry("poolBancoEmUso", 0).containsEntry("poolBancoEsperando", 0)
                .containsEntry("poolHttpEmUso", maisQueOPool);
        assertThat(c.emAtendimento()).as("ainda em C depois da leitura").isEqualTo(maisQueOPool);
        esperarTodas(respostas);
    }

    @Test
    void reqB06_adminRespondeComBSaturado() throws Exception {
        c.recomecar(3000, 0); // B desiste em 1 s: a fila anda uma leva por segundo
        var respostas = b.enviarJuntos("b06", THREADS + 1200);

        esperar("fila de 1.000", () -> b.estado("filaTomcat") >= 1000);
        long antesNs = System.nanoTime();
        Map<String, Object> estado = b.adminJson("/estado");
        long duracaoMs = (System.nanoTime() - antesNs) / 1_000_000;

        System.out.println("admin com B saturado: " + duracaoMs + " ms; " + estado);
        assertThat(estado).containsEntry("threadsOcupadas", THREADS);
        assertThat((int) estado.get("filaTomcat")).isGreaterThanOrEqualTo(1000);
        assertThat(duracaoMs).isLessThan(500);
        esperarTodas(respostas);
    }

    @Test
    void reqB07_cCobrou() throws Exception {
        c.recomecar(5, 0);
        conferir("b07-ok", 200, "{\"situacao\":\"AUTORIZADO\"}", "AUTORIZADO", null);
        assertThat(c.chamadas()).hasSize(1).first().asString().contains(",b07-ok,").endsWith(",0,1,0");
    }

    @Test
    void reqB07_cFalhouENaoCobrou() throws Exception {
        c.recomecar(5, 1.0);
        conferir("b07-falha", 502, "{\"codigo\":\"FALHA_EXTERNA\",\"cobrado\":false}", "NAO_COBRADO", "FALHA_EXTERNA");
    }

    @Test
    void reqB07_reqC03_semRespostaEDesconhecidoEACobrancaAcontece() throws Exception {
        c.recomecar(1500, 0);
        conferir("b07-sem", 202, "{\"situacao\":\"DESCONHECIDO\"}", "DESCONHECIDO", null);

        esperar("C terminar", () -> !c.chamadas().isEmpty());
        assertThat(c.chamadas()).hasSize(1).first().asString().contains(",b07-sem,").endsWith(",0,1,0");
    }

    @Test
    void reqB07_pedidoInvalidoNaoChegaAoBancoNemAC() throws Exception {
        c.recomecar(5, 0);
        String valido = "{\"idPagamento\":\"b07-inv\",\"valorCentavos\":1000}";

        assertThat(b.enviar("b07-inv", "{}").join().statusCode()).isEqualTo(400);
        assertThat(b.enviar("b07-inv", valido.replace("1000", "0")).join().statusCode()).isEqualTo(400);
        assertThat(b.enviar("outro-id", valido).join().statusCode()).isEqualTo(400);

        assertThat(c.chamadas()).isEmpty();
        assertThat(b.jdbc().queryForObject("SELECT count(*) FROM pagamento WHERE id_pagamento IN ('b07-inv','outro-id')",
                Integer.class)).isZero();
    }

    @Test
    void reqB01_umaThreadDePlataformaPorRequisicao() throws Exception {
        c.recomecar(800, 0);
        var respostas = b.enviarJuntos("b01", 30);
        esperar("30 em C", () -> c.emAtendimento() == 30);

        // getAllStackTraces so enxerga threads de plataforma.
        long presas = Thread.getAllStackTraces().values().stream()
                .filter(pilha -> Arrays.stream(pilha).anyMatch(q -> q.getClassName().equals(ClienteC.class.getName())))
                .count();

        assertThat(presas).isEqualTo(30);
        assertThat(b.estado("threadsOcupadas")).isEqualTo(30);
        esperarTodas(respostas);
    }

    @Test
    void reqB02_reqB04_configMostraOsValoresEfetivosIguaisAosDoConfigYml() {
        var esperado = new java.util.TreeMap<String, Object>(ArquivosDoProjeto.gatewaySemTecnicas());
        esperado.put("profiles", List.of());

        assertThat(b.adminJson("/config")).containsExactlyInAnyOrderEntriesOf(esperado);
    }

    @Test
    void reqB09_amostrasACada100msComOsCamposDoEstado() throws Exception {
        c.recomecar(800, 0);
        long inicioNs = System.nanoTime();
        esperarTodas(b.enviarJuntos("b09", 100));

        List<String> csv = b.admin("/exportar/amostras").lines().toList();
        List<String> colunas = List.of(csv.getFirst().split(","));
        assertThat(colunas).startsWith("t_ns");
        assertThat(colunas.subList(1, colunas.size())).containsExactly("emAndamento", "threadsOcupadas", "filaTomcat",
                "admissaoEmUso", "admissaoEsperando", "bulkheadEmUso", "circuito", "chamadasNaJanela", "poolHttpEmUso",
                "poolHttpEsperando", "poolBancoEmUso", "poolBancoEsperando", "linhasNoBanco", "registros");
        assertThat(b.adminJson("/estado").keySet()).containsExactlyElementsOf(colunas.subList(1, colunas.size()));

        List<String[]> amostras = csv.stream().skip(1).map(l -> l.split(",", -1))
                .filter(l -> Long.parseLong(l[0]) >= inicioNs).toList();
        double mediaMs = (Long.parseLong(amostras.getLast()[0]) - Long.parseLong(amostras.getFirst()[0]))
                / 1e6 / (amostras.size() - 1);
        assertThat(mediaMs).isBetween(99.0, 115.0);
        assertThat(amostras).anySatisfy(l -> assertThat(l[colunas.indexOf("threadsOcupadas")]).isEqualTo("100"));
    }

    @Test
    void reqB07_exportaUmaLinhaPorRequisicaoEOBancoConfere() throws Exception {
        c.recomecar(50, 0);
        long antesNs = System.nanoTime();
        b.enviar("exp-1").join();
        long depoisNs = System.nanoTime();
        esperar("registro gravado", () -> b.admin("/exportar/requisicoes").contains("exp-1,"));

        List<String> csv = b.admin("/exportar/requisicoes").lines().toList();
        assertThat(csv.getFirst())
                .isEqualTo("id_pagamento,tipo,entrada_thread_ns,admitido_ns,saida_ns,http,codigo,tentativas,tempo_c_us");
        String[] r = csv.stream().filter(l -> l.startsWith("exp-1,")).findFirst().orElseThrow().split(",", -1);
        assertThat(r).hasSize(9);
        assertThat(r[1]).isEqualTo("PAGAMENTO");
        assertThat(Long.parseLong(r[2])).isBetween(antesNs, depoisNs);
        assertThat(r[3]).as("sem admissao, fica vazio").isEmpty();
        assertThat(Long.parseLong(r[4])).isGreaterThan(Long.parseLong(r[2]));
        assertThat(List.of(r[5], r[6], r[7])).containsExactly("200", "", "1");
        assertThat(Long.parseLong(r[8])).isBetween(50_000L, (Long.parseLong(r[4]) - Long.parseLong(r[2])) / 1000);

        List<String> banco = b.admin("/exportar/banco").lines().toList();
        assertThat(banco.getFirst())
                .isEqualTo("id_pagamento,valor_centavos,estado,codigo,tentativas,recebido_ns,finalizado_ns");
        assertThat(banco).anySatisfy(l -> assertThat(l).startsWith("exp-1,1000,AUTORIZADO,,1," + r[2] + ","));
        assertThat(b.estado("linhasNoBanco")).isEqualTo(banco.size() - 1);
    }

    @Test
    void reqB06_adminDizQueEstaProntoERecusaRotaErrada() {
        assertThat(b.adminJson("/saude")).containsExactly(Map.entry("pronto", true));
        assertThat(org.assertj.core.api.Assertions.catchThrowable(() -> b.admin("/inventada"))).hasMessageContaining("404");
    }

    /** Uma linha da tabela da SPEC 5.3: resposta, corpo, banco e uma so tentativa. */
    private static void conferir(String id, int http, String corpo, String estado, String codigo) {
        HttpResponse<String> r = b.enviar(id).join();

        assertThat(r.statusCode()).isEqualTo(http);
        assertThat(r.body()).isEqualTo(corpo);
        assertThat(r.headers().firstValue("Retry-After")).isEmpty();
        assertThat(b.linha(id)).containsEntry("estado", estado).containsEntry("codigo", codigo)
                .containsEntry("tentativas", 1).containsEntry("valor_centavos", 1000L);
        assertThat((long) b.linha(id).get("finalizado_ns")).isGreaterThan((long) b.linha(id).get("recebido_ns"));
    }

    private static List<HttpResponse<String>> esperarTodas(List<CompletableFuture<HttpResponse<String>>> respostas) {
        return respostas.stream().map(CompletableFuture::join).toList();
    }

    private static int parametro(String nome) {
        return (int) ArquivosDoProjeto.gatewaySemTecnicas().get(nome);
    }
}
