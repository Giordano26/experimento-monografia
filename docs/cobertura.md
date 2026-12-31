# Cobertura dos requisitos (fase 15)

Situação em 29/12/2026. A SPEC define 94 REQ, e todos estão na tabela.

- **Teste** é um arquivo de `testes/` (`test_*`) ou uma classe Java (`*Test`). O nome do caso traz o REQ: `test_req_b05_...` ou `reqB05_...`.
- **"Em cada teste"** quer dizer que um critério VAL confere isso de novo em cada teste do experimento.
- **Coberto** quer dizer que o teste existe e passou. Não quer dizer que o experimento já rodou: ver "O que não foi verificado".

## REQ → teste → situação

| REQ | O que exige | Onde se confere | Situação |
|---|---|---|---|
| REQ-H01 | hipóteses copiadas da spec e vereditos | test_esqueleto (`h01_hipoteses_sao_copia`), test_hipoteses | coberto |
| REQ-Q01 | toda figura cita AFn e toda AFn tem saída | test_analisar (`q01_*`) | coberto |
| REQ-V01 | Resilience4j sem starter nem anotação | ContextoTest, test_esqueleto | coberto |
| REQ-V02 | starters do Spring Boot 4 | ContextoTest, test_esqueleto | coberto |
| REQ-V03 | versões exatas e digest | ContextoTest, test_esqueleto | coberto |
| REQ-I01 | cpuset, memória e JVM por contêiner | test_esqueleto (`docker inspect`) | coberto |
| REQ-I02 | rede do host, portas só em 127.0.0.1 | AdquirenteTest, test_esqueleto, test_gateway (`ss`, as cinco portas) | coberto |
| REQ-I03 | `nofile` 100000 | test_esqueleto (`docker inspect`) | coberto |
| REQ-I04 | PostgreSQL em tmpfs, com os dois ajustes | test_esqueleto (tmpfs), test_gateway (valores lidos no banco) | coberto |
| REQ-I05 | ajustes do Linux | test_esqueleto (arquivo), test_maquina, `./exp verificar` (valores em uso) | coberto |
| REQ-C01 | 30 vagas, fila FIFO, sem limite antes | AdquirenteTest, test_adquirente (17.000 chamadas; 112 ms) | coberto |
| REQ-C02 | tempo log-normal, média e CV | AgendaTest, test_adquirente; VAL06 em cada teste | coberto |
| REQ-C03 | cobra mesmo se B desiste | AdquirenteTest, GatewayBaseTest | coberto |
| REQ-C04 | falha parcial | AdquirenteTest; VAL05 em cada teste | coberto |
| REQ-C05 | modos `servico` e `rede` | AdquirenteTest, test_adquirente | coberto |
| REQ-C06 | agenda em instantes absolutos | AdquirenteTest, AgendaTest, test_execucao | coberto |
| REQ-C07 | sementes próprias para tempo e falha | AdquirenteTest | coberto |
| REQ-C08 | não elimina repetição | AdquirenteTest | coberto |
| REQ-C09 | modo de drenagem | AdquirenteTest; VAL04 e VAL07 em cada teste | coberto |
| REQ-B01 | uma thread de plataforma por requisição | GatewayBaseTest | coberto |
| REQ-B02 | Tomcat com valores padrão escritos | GatewayBaseTest, test_gateway; `GET /config` em cada teste | coberto |
| REQ-B03 | conexão do banco livre durante C | GatewayBaseTest | coberto |
| REQ-B04 | nenhum limite escondido | GatewayBaseTest, test_gateway; VAL08 em cada teste | coberto |
| REQ-B05 | nenhuma repetição escondida | GatewayBaseTest. VAL09 não vê chamadas a mais em C | coberto |
| REQ-B06 | administração em porta própria | GatewayBaseTest | coberto |
| REQ-B07 | `cobrado:false` só quando B sabe | GatewayBaseTest, FalhasDeConexaoTest, TecnicasTest, test_gateway | coberto |
| REQ-T01 | parâmetros iguais em todas as combinações | TecnicasTest, test_configuracao, test_gateway | coberto |
| REQ-T02 | ordem das camadas | CadeiaDeProtecaoTest, TecnicasTest | coberto |
| REQ-T03 | admissão antes de tudo | AdmissaoTest, ConsultaTest, TecnicasTest | coberto |
| REQ-T04 | chamada lenta inerte, sem transição automática | TecnicasTest | coberto |
| REQ-T05 | B desiste antes de A | PrazosTest | coberto |
| REQ-T06 | espera do retry | CadeiaDeProtecaoTest, TecnicasTest | coberto |
| REQ-B08 | zerar sem resíduo | TecnicasTest, test_gateway; VAL04 em cada teste | coberto |
| REQ-B09 | amostras a cada 100 ms | GatewayBaseTest | coberto |
| REQ-A01 | lista de chegadas | test_chegadas, test_gerador | coberto |
| REQ-A02 | envio aberto e usuários virtuais | test_chegadas, test_gerador; VAL02 em cada teste | coberto |
| REQ-A03 | fluxo de consultas | test_chegadas, test_consulta | coberto |
| REQ-A04 | desiste em 5 s e não repete | test_gerador | coberto |
| REQ-A05 | `idPagamento` | test_chegadas, test_gerador | coberto |
| REQ-A06 | saída e `resultado` | test_chegadas, test_gerador; VAL01 em cada teste | coberto |
| REQ-A07 | chamada do k6 e dono do arquivo | test_gerador | coberto |
| REQ-A08 | relógio | test_chegadas, test_adquirente, test_gerador, test_execucao, test_validade; VAL11 em cada teste | coberto |
| REQ-A09 | validação do gerador | test_gerador; números em `docs/gerador.md` | coberto |
| REQ-E01 | drenagem não muda a contagem | test_execucao, com carga curta e com as conexões presas no Linux simuladas | coberto |
| REQ-G01 | plano determinístico | test_plano | coberto |
| REQ-G02 | `plano.csv` | test_plano | coberto |
| REQ-G03 | SHA-256 de referência | test_plano | coberto |
| REQ-G04 | nomes de pasta | test_configuracao, test_plano | coberto |
| REQ-G05 | sementes | test_chegadas, test_execucao, test_bateria | coberto |
| REQ-E02 | estado vem do disco | test_campanha, test_bateria | coberto |
| REQ-E03 | ordem de gravação | test_campanha, test_bateria (queda em cada `fsync` e `rename`) | coberto |
| REQ-E04 | interrompidos | test_campanha, test_bateria, test_noite, test_execucao, test_relatorio | coberto |
| REQ-E05 | começar e continuar | test_bateria | coberto |
| REQ-E06 | estados do teste | test_campanha, test_bateria | coberto |
| REQ-E07 | refações no fim | test_campanha, test_bateria | coberto |
| REQ-E08 | limite de tempo | test_bateria, test_noite | coberto |
| REQ-E09 | bateria extra | test_bateria, test_relatorio | coberto |
| REQ-E10 | pausar e Ctrl+C | test_travas, test_noite, test_conferencia | coberto |
| REQ-E11 | instância única | test_travas | coberto |
| REQ-E12 | backup | test_backup, test_noite, test_conferencia, test_relatorio | coberto |
| REQ-E13 | três inválidos seguidos | test_bateria | coberto |
| REQ-M04 | invariantes | test_reconciliacao, test_bateria, test_campanha, test_conferencia, test_ensaio, test_relatorio | coberto |
| REQ-E14 | inválidos por célula | test_relatorio, test_analisar | coberto |
| REQ-M01 | coorte pelo instante planejado | test_metricas, test_calculos | coberto |
| REQ-M02 | consultas no prazo | ConsultaTest, test_consulta, test_metricas | coberto |
| REQ-N01 | δ | test_preparacao, test_calculos | coberto |
| REQ-N02 | arredondar a 6 casas | test_classificacao (11 casos e 10.000 sorteios) | coberto |
| REQ-N03 | contraste I | test_classificacao | coberto |
| REQ-N14 | limiar ao lado do circuit breaker | test_analisar | coberto |
| REQ-N04 | pontos, média, mínimo e máximo | test_classificacao, test_recomendacao | coberto |
| REQ-N05 | inconclusivo | test_classificacao, test_hipoteses | coberto |
| REQ-N06 | mesmas rodadas dos dois lados | test_classificacao, test_hipoteses, test_recomendacao, test_calculos | coberto |
| REQ-N07 | efeito de noite | test_analisar | coberto |
| REQ-N08 | complementares com as rodadas 1 a 4 | test_classificacao, test_hipoteses, test_tabelas | coberto |
| REQ-N09 | resíduos | test_analisar, test_bateria | coberto |
| REQ-N13 | recomendação | test_recomendacao, test_analisar, test_calculos | coberto |
| REQ-N10 | figuras | test_analisar | coberto |
| REQ-N11 | analisar repetível | test_analisar, test_calculos | coberto |
| REQ-N12 | recusa antes do fim; `--parcial` | test_analisar | coberto |
| REQ-F01 | configuração por ambiente e `GET /config` | test_configuracao, test_gateway, test_execucao | coberto |
| REQ-F02 | x da calibração | test_configuracao, test_ensaio, test_preparacao, test_noite | coberto |
| REQ-F03 | hash da configuração | test_liberacao, test_execucao, test_preparacao, test_analisar | coberto |
| REQ-X01 | baterias bloqueadas | test_liberacao, test_noite | coberto |
| REQ-X02 | relatório sem veredito | test_preparacao, test_relatorio_preparacao | coberto |
| REQ-X03 | mudança bloqueia | test_liberacao, test_noite | coberto |
| REQ-X04 | confirmação e terminal | test_travas, test_noite, test_preparacao | coberto |
| REQ-X05 | `construir` recusa depois de liberar | test_liberacao, test_esqueleto | coberto |
| REQ-X06 | painel que só informa | test_progresso, test_ensaio | em parte: só no `ensaio`; faltam os outros comandos |
| REQ-P01 | `calibracao.json` | test_preparacao, test_relatorio_preparacao | coberto |
| REQ-P02 | preparação fora da análise | test_preparacao | coberto |
| REQ-P03 | x fora da faixa segue | test_preparacao | coberto |
| REQ-P04 | queda de propósito | test_preparacao, test_execucao | coberto |
| REQ-P05 | inválido refeito uma vez | test_preparacao, test_execucao, test_validade | coberto |
| REQ-P06 | `--do-zero` e continuar | test_preparacao | coberto |

**VAL01 a VAL14** (SPEC 8.6): cada um tem em `test_validade` um caso que passa e um que falha. Os 14 também rodam em contêiner, em `test_execucao`.
**Cenários da SPEC 12:** todos têm teste. **11 casos da classificação:** `test_classificacao`.
**Cópias exatas da SPEC**, conferidas por comparação de texto: `config.yml` (10), `docs/hipoteses.md` (1.1), ajustes do Linux (REQ-I05) e o esqueleto de `gerador/gerador.js` (6).

**Lacunas achadas nesta fase e fechadas com teste novo em `test_gateway`:**
- REQ-I02: só se conferia que C escuta em 127.0.0.1. Agora se conferem as cinco portas, com B e o banco no ar.
- REQ-I04: ninguém conferia `synchronous_commit` nem `max_wal_size`.

## Divergências entre a SPEC e o código

### Decididas pelo autor em 29/12/2026

O autor aceitou a sugestão nas 11. A nº 1 já está no código; as outras não mudam nada.

| Nº | SPEC | Código | Efeito | Decisão |
|---|---|---|---|---|
| 1 | 2.1: AF2 mede "y, vazão de C" | Nenhuma figura ou tabela mostrava a vazão de C | AF2 ficava apoiada só em y | **Feito:** a Tab. 1 mostra os atendimentos de C por segundo em S0 e SC1 |
| 2 | 2.1: AF13 mede "y, latência" | A 9.9 não põe latência em saída nenhuma. A fase 14 pôs a p50 dos sucessos na Tab. 3 | Nenhum; é um acréscimo | Aceita |
| 3 | 8.2, passo 3: enviar a agenda a C e depois iniciar o k6 | `execucao.executar` inicia o k6 e envia a agenda logo depois | Nenhum achado: o primeiro envio só sai 5 s depois | Aceita |
| 4 | REQ-P05: se o inválido se repetir, "o programa segue" | Sem uma das três medidas de x, a preparação para no passo 3 | Os passos seguintes usam o x medido. O relatório sai com o motivo | Aceita |
| 5 | 11.1 não diz o que fazer se a máquina reprova | A preparação para no passo 1 | Evita 90 minutos de medida suspeita | Aceita |
| 6 | REQ-P04: o vigia "é aberto por `preparar`" | O vigia é o próprio `preparar`, e os passos rodam em um processo filho | O mesmo teste de queda, com o terminal preso até o fim | Aceita |
| 7 | 7.4: `b_amostras` tem os campos de `GET /estado` | `linhasNoBanco` fica vazio nas amostras | Contar linhas a cada 100 ms pesaria no banco. Nenhuma conta usa o campo | Aceita |
| 8 | REQ-T05: pior caso de B = 4,3 s | A conta não inclui até 250 ms de espera do pool HTTP por tentativa. Com ela, seriam 5,05 s | VAL08 reprova o teste em que essa espera ocorrer | Aceita; declarar no texto (já está em `para_o_texto.md`) |
| 9 | REQ-Q01: a Tab. 6 cita "todas" as AFn | Na conferência, a Tab. 6 conta só para AF17 | Com "todas", a conferência nunca falharia | Aceita |
| 10 | 13: lista de módulos | Há módulos a mais em `experimento/` e em `analise/` | Só organização | Aceita |
| 11 | 10: critérios ficam só em `criterios.py` | Os textos fixos dos dois relatórios repetem limites (por exemplo, "262,5-290") | As contas usam `config.yml` e `criterios.py`. Se um limite mudasse, só o texto ficaria velho | Aceita: nada muda depois da liberação |

Os motivos de 4 a 10 estão em `docs/decisoes.md`.

### Decididas pelo autor em fases anteriores

- REQ-A09: o ±5% do coeficiente de variação vale para os intervalos planejados (fase 2).
- Queda de B, C ou k6: o programa refaz o teste sozinho, até três quedas seguidas (fase 9).
- 9.8: combinações empatadas em cenários diferentes saem todas (fase 13).
- REQ-N06: um `FALHOU` tira a rodada das 16 combinações naquele cenário (fase 13).

## `COMECE_AQUI.md`

Todo subcomando de `./exp` citado no guia existe. Correções aplicadas em 29/12/2026, com o aval do autor:

| Seção | Antes | Agora |
|---|---|---|
| 3, Rodar | Não diz o que `./exp verificar` mostra | "Tem de aparecer **MAQUINA PRONTA**. Se aparecer **NÃO RODE**, corrija o que ele listar e rode de novo." |
| 3, Rodar | Não fala da confirmação de `preparar` | "Ele pede para você digitar `preparar`." |
| 3, Rodar | Não diz o que fazer se a preparação parar | "Se parar no meio, corrija o que ele disser e rode `./exp preparar` de novo. Ele continua de onde parou." |
| 4 | "Digite a confirmação" | "Digite `rodar`" |
| 4, tabela | Só Ctrl+C para pausar | Acrescentar: "ou, em outra janela do Ubuntu, `./exp pausar`" |
| 6 | "Figuras e tabelas ficam em `saida/`" | "Figuras e tabelas ficam em `saida/analise/`" |
| 7 | "Defeito: duplicidade" ou "falso não cobrado" | "DEFEITO DE CODIGO", que é o texto que o programa mostra |

## O que não foi verificado

**Só o autor pode rodar.** A lógica foi testada com execução simulada:
- `./exp preparar`, `./exp liberar` e `./exp bateria` de verdade, inclusive a confirmação digitada;
- x, δ e referências medidos na preparação: os números de hoje vêm do `x_nominal`;
- a conferência da noite (SPEC 11.3) com teste de verdade.

**Só aparece na campanha:**
- uma noite inteira: duração real, limite de 12 h, memória e disco depois de 159 testes;
- os cenários SA2, SC2, SC3, SC4 e a curva com a duração inteira e os contêineres reais. O ensaio só roda S0, SA1 e SC1, encurtados;
- as 16 combinações sob carga. O ensaio só roda `base` e o conjunto;
- `./exp analisar` e `./exp relatorio` sobre dados reais. Foram testados com dados inventados;
- `./exp backup` para `C:\experimento-backup`. A pasta ainda não existe, e o teste copia para uma pasta temporária;
- queda de luz de verdade. Os testes usam `SIGKILL`, que não perde o que ainda está na memória do sistema.

**Conferir na preparação** (lista da revisão geral de 30/12/2026):
- VAL09 é 0, e não negativo, nos `manifesto.json`. O relatório só mostra o maior valor;
- W[c] da `base` em SC2 perto de 710 ms. É o que mostra que o atraso de rede aconteceu;
- em SC2, a `base` com o *pool* cheio em menos de 5% do tempo (H0). Com x perto de 290, um modelo da revisão deu até 4,3%;
- a drenagem em SA1 bem abaixo de 120 s.

**Fragilidade conhecida:** o teste Java `reqB06_adminRespondeComBSaturado` falha às vezes sem defeito. Não afeta a medida.

**Fora do alcance do agente:**
- os passos do Windows e com `sudo` do `COMECE_AQUI.md`, e a instalação em um computador vazio. Só se conferiu o estado atual;
- se as versões das imagens continuam disponíveis para baixar no futuro.

## Execução em repositório limpo

Clone novo do commit `79e3d28`, em 29/12/2026.

| O que rodou | Resultado |
|---|---|
| `mvn -q verify` | passou |
| pytest, em cinco partes | 642 passaram, nenhum pulado |
| `./exp construir` | passou |
| `./exp ensaio` | 6 de 6 testes válidos em 5,8 min; duplicidade 0; falso "não cobrado" 0 |
| `./exp verificar` | MAQUINA PRONTA |
| `./exp status` | diz que falta a preparação |
| `./exp relatorio`, `analisar`, `backup`, `pausar` | recusam, porque ainda não há campanha, e dizem o próximo passo |
| `./exp preparar`, `liberar`, `bateria` | só `--help`; não rodaram |

Depois das decisões do autor, com a vazão de C na Tab. 1, a suíte rodou de novo na pasta do projeto: `mvn -q verify` passou e 644 testes Python passaram. O ensaio não foi repetido, porque só a análise mudou.

No ensaio, o pior p99 de atraso de envio foi 1,94 ms, e o maior desalinhamento entre A e B foi 0,63 ms.

Em 30/12/2026, depois das correções da revisão geral (`decisoes.md`), 673 testes Python e 85 testes Java passaram. Um teste Java, `reqB06_adminRespondeComBSaturado`, falhou na primeira execução e passou na segunda, sem mudança no Java: ele depende da velocidade com que a fila enche. O ensaio não foi repetido.

No lugar dele, nove testes com duração inteira saíram válidos, com VAL10 em zero e nenhuma invariante violada: `base`, `cb`, `rt` e `cb+rt` em SA1 e `base` em S0, com x = 283; `base` em L200 (três vezes) e em L090, com x = 290. Nos casos que chegam ao teto de conexões, a drenagem levou de 72 a 81 s, contra o limite de 120 s. Nada disso é dado da campanha.
