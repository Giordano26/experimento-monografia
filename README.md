# Experimento: admissão, bulkhead, circuit breaker e retry em um gateway de pagamentos

Código e protocolo do experimento da monografia, de Stéfano Giordano (PECE/Poli-USP).

O experimento mede como quatro técnicas de proteção se comportam **em conjunto** no serviço do meio de uma cadeia A → B → C. A falha pode vir da entrada (excesso de clientes em A) ou da saída (lentidão ou erro em C). O produto final são recomendações por origem da falha.

> **Situação em 30/12/2026**
> - O código está pronto: medição, campanha e análise.
> - **A campanha de medição ainda não rodou. Este repositório não contém resultado.**
> - Os números marcados **[SIM]** na especificação são previsões de uma simulação. Eles não são dados.

## Sumário

1. [Por onde começar](#1-por-onde-começar)
2. [O experimento em resumo](#2-o-experimento-em-resumo)
3. [Arquitetura](#3-arquitetura)
4. [Das perguntas às figuras e tabelas](#4-das-perguntas-às-figuras-e-tabelas)
5. [Mapa do repositório](#5-mapa-do-repositório)
6. [Como o experimento roda](#6-como-o-experimento-roda)
7. [O que garante a validade](#7-o-que-garante-a-validade)
8. [Como executar](#8-como-executar)
9. [Limites do estudo](#9-limites-do-estudo)
10. [Glossário](#10-glossário)

---

## 1. Por onde começar

| Quero | Leia |
|---|---|
| Entender o experimento em dez minutos | Seções 2 a 4 deste arquivo |
| Ver as hipóteses e o que significa cada uma falhar | [docs/hipoteses.md](docs/hipoteses.md) |
| Ligar uma afirmação da monografia à medida que a testa | [SPEC, seção 2.1](SPEC.md#21-do-texto-para-o-experimento) |
| Saber por que uma escolha foi feita | [docs/decisoes.md](docs/decisoes.md) |
| Ver como as técnicas são montadas | [CadeiaDeProtecao.java](gateway/src/main/java/br/usp/experimento/gateway/CadeiaDeProtecao.java) |
| Conferir se um requisito tem teste | [docs/cobertura.md](docs/cobertura.md) |
| Conhecer as limitações | [SPEC, seção 14](SPEC.md#14-limitações-a-declarar-no-texto) |
| Repetir o experimento | Seção 8 deste arquivo e [COMECE_AQUI.md](COMECE_AQUI.md) |

A [SPEC.md](SPEC.md) é a fonte única de verdade: código, testes e análise derivam dela. Cada requisito tem um código, como `REQ-B05`. O mesmo código aparece nos testes, nos comentários e nos commits. Para seguir um requisito:

```bash
git grep -n -i -E "req[-_]?b05"        # na spec, no código e nos testes
git log --oneline --grep="REQ-B05"     # nos commits
```

A letra do código indica o assunto:

| Prefixo | Assunto | Prefixo | Assunto |
|---|---|---|---|
| `REQ-A` | gerador de carga (A) | `REQ-M`, `REQ-N` | métricas e análise |
| `REQ-B` | gateway (B) | `REQ-H`, `REQ-Q` | hipóteses e rastreabilidade |
| `REQ-C` | adquirente simulado (C) | `REQ-P` | preparação |
| `REQ-T` | técnicas de proteção | `REQ-F`, `REQ-X` | configuração, comandos e travas |
| `REQ-G`, `REQ-E` | plano e execução da campanha | `REQ-I`, `REQ-V` | infraestrutura e versões |

---

## 2. O experimento em resumo

### Técnicas

As quatro técnicas, ligadas ou desligadas, formam **16 combinações**. A combinação sem nenhuma técnica chama-se `base`. A que tem as quatro chama-se **conjunto**.

| Sigla | Técnica | Parâmetros principais |
|---|---|---|
| `adm` | Controle de admissão | 40 requisições em andamento; até 20 na espera, por no máximo 100 ms |
| `blk` | Bulkhead (semáforo) | 40 chamadas simultâneas a C, sem espera |
| `cb` | Circuit breaker | abre com 30% de falhas em 10 s; fica 5 s aberto |
| `rt` | Retry | até 3 tentativas, com espera crescente e variação aleatória |

Os *timeouts* ficam ligados em todas as combinações. O limiar de 30% do circuit breaker foi escolhido para expor a interação com o retry e **não é recomendação**. Por isso, o cenário SC4 é medido também com 50%.

### Cenários

A carga é um múltiplo de **x**, a capacidade medida de C saudável, em pagamentos por segundo.

| Cenário | Origem da falha | Carga | Estado de C |
|---|---|---|---|
| **S0** | nenhuma | 0,8x | saudável |
| **SA1** | entrada: excesso sustentado | 1,5x | saudável |
| **SA2** | entrada: pico | 1,5x por 30 s; depois 0,8x | saudável |
| **SC1** | saída: C lento, com perda de capacidade | 0,8x | atendimento de 500 ms por 120 s; depois saudável |
| **SC2** | saída: C lento, sem perda de capacidade | 0,8x | +600 ms na rede |
| **SC3** | saída: falha parcial baixa | 0,8x | 10% de erro |
| **SC4** | saída: falha parcial alta | 0,8x | 40% de erro |

Há também testes **complementares**: uma curva de carga (0,5x a 2,0x) e a sensibilidade a dois parâmetros, o limite da admissão e o limiar do circuit breaker.

### Tamanho da campanha

| Parte | Testes |
|---|---|
| Matriz: 16 combinações × 7 cenários × 5 rodadas | 560 |
| Complementares: 19 testes × 4 repetições | 76 |
| **Total**, em 4 baterias de 159 testes, uma por noite | **636** |

### Medidas principais

- **y, fração útil:** pagamentos com sucesso em até 1 s ÷ pagamentos ofertados.
- **r, cobranças sem confirmação:** pagamentos que C cobrou, mas cuja confirmação não chegou ao cliente ÷ pagamentos ofertados.
- **Consultas no prazo:** consultas, que não dependem de C, respondidas em até 1 s ÷ consultas ofertadas.
- **Tempo de recuperação:** quanto B demora para voltar ao normal depois que a causa acaba.

As definições completas estão na [SPEC, seção 9.2](SPEC.md#92-definições).

---

## 3. Arquitetura

```mermaid
flowchart LR
    A["A: clientes<br/>k6"] -->|"POST /pagamentos<br/>GET /pagamentos/{id}"| B["B: gateway<br/>Spring Boot + Resilience4j"]
    B -->|"POST /cobrancas"| C["C: adquirente simulado<br/>HttpServer do JDK"]
    B --> P[("PostgreSQL<br/>em memória")]
    O["Orquestrador<br/>Python"] -.->|"lista de chegadas"| A
    O -.->|"zera, confere e exporta"| B
    O -.->|"agenda de falhas"| C
```

- **A** é um modelo aberto: envia nos instantes planejados, sem esperar as respostas. O orquestrador sorteia as chegadas com semente fixa. Assim, na mesma rodada e no mesmo cenário, todas as combinações recebem a mesma sequência.
- **B** é o sistema em estudo. Cada técnica é um *profile* do Spring. Sem o *profile*, a camada não existe.
- **C** tem 30 vagas e atende em 105 ms, em média. Ele segue uma agenda de falhas recebida antes do teste. C cobra mesmo que B já tenha desistido de esperar.
- **Cada parte roda em um contêiner** com CPUs e memória próprias. O orquestrador roda fora dos contêineres.

### Caminho de um pagamento em B

```mermaid
flowchart LR
    R["Registro"] --> ADM["Admissão"] --> G1["Grava<br/>RECEBIDO"] --> RT["Retry"] --> CB["Circuit<br/>breaker"] --> BLK["Bulkhead"] --> H["HTTP para C<br/>com timeouts"] --> G2["Grava o<br/>estado final"] --> RESP["Responde"]
```

| Etapa | Código |
|---|---|
| Marca entrada e saída | [RegistroDeRequisicoes.java](gateway/src/main/java/br/usp/experimento/gateway/RegistroDeRequisicoes.java) |
| Admissão | [FiltroDeAdmissao.java](gateway/src/main/java/br/usp/experimento/gateway/FiltroDeAdmissao.java) e [Admissao.java](gateway/src/main/java/br/usp/experimento/gateway/Admissao.java) |
| Fluxo do pagamento e da consulta | [Pagamentos.java](gateway/src/main/java/br/usp/experimento/gateway/Pagamentos.java) |
| Ordem de retry, circuit breaker e bulkhead | [CadeiaDeProtecao.java](gateway/src/main/java/br/usp/experimento/gateway/CadeiaDeProtecao.java) |
| Criação das técnicas, com os parâmetros | [Tecnicas.java](gateway/src/main/java/br/usp/experimento/gateway/Tecnicas.java) |
| Chamada a C e o que se sabe da cobrança | [ClienteC.java](gateway/src/main/java/br/usp/experimento/gateway/ClienteC.java) |
| Gravação no banco | [Banco.java](gateway/src/main/java/br/usp/experimento/gateway/Banco.java) |

**Resposta desconhecida.** B só afirma "não cobrado" quando tem certeza. Se C não responde a tempo, B devolve `DESCONHECIDO` e não repete a chamada, porque a cobrança pode ter ocorrido. A tabela completa de respostas está na [SPEC, seção 5.3](SPEC.md#53-api-de-b-porta-18080).

---

## 4. Das perguntas às figuras e tabelas

As figuras e tabelas ainda não existem: a análise as gera depois da campanha.

| ID | Pergunta | Hipóteses | Onde sai a resposta |
|---|---|---|---|
| P0 | Excesso em A e lentidão em C levam B ao mesmo estado (*pool* cheio)? | H0 | Fig. 0 |
| P1 | Sem proteção, perde-se mais que o excedente? | H1 | Fig. 1, Fig. 2, Tab. 1 |
| P2 | Que efeito cada técnica tem sozinha? | H3, H4, H5 | Fig. 2, Tab. 1, Tab. 4 |
| P3 | Que pares se complementam, se sobrepõem ou se atrapalham? | H2, H6 | Fig. 3, Tab. 2 |
| P4 | O que cada técnica acrescenta ou retira do conjunto? | H7 | Fig. 5 |
| P5 | Quantas cobranças ficam sem confirmação? | H8 | Fig. 6 |
| P6 | B se recupera quando a causa acaba? | H9 | Fig. 4 |
| P7 | As conclusões dependem da calibração? | H7, H10 | Fig. 1, Fig. 3, Tab. 3 |
| P8 | Que combinação recomendar para cada origem, e a origem basta para decidir? | H11, H12 | Tab. 5, Tab. 6 |

A Tab. 6 traz o veredito de todas as hipóteses. O apêndice traz a validade dos testes, as refações e os efeitos de noite e de ordem.

| Passo da análise | Regra na SPEC | Código |
|---|---|---|
| Cruzar os registros de A, B e C | [9.2](SPEC.md#92-definições) | [reconciliacao.py](analise/reconciliacao.py) |
| Calcular as métricas de um teste | [9.1](SPEC.md#91-categorias-em-a) e [9.2](SPEC.md#92-definições) | [metricas.py](analise/metricas.py) |
| Reunir as medidas e as rodadas comuns | [9.6](SPEC.md#96-repetições-blocos-e-incerteza) | [medidas.py](analise/medidas.py) |
| Classificar os pares e medir contribuições | [9.4](SPEC.md#94-efeito-individual) a [9.6](SPEC.md#96-repetições-blocos-e-incerteza) | [classificacao.py](analise/classificacao.py) |
| Dar o veredito das hipóteses | [9.7](SPEC.md#97-regras-das-hipóteses) | [hipoteses.py](analise/hipoteses.py) |
| Recomendar uma combinação | [9.8](SPEC.md#98-recomendações) | [recomendacao.py](analise/recomendacao.py) |
| Gerar figuras, tabelas e apêndice | [9.9](SPEC.md#99-figuras-e-tabelas) | [figuras.py](analise/figuras.py), [tabelas.py](analise/tabelas.py), [apendice.py](analise/apendice.py) |

O comando `./exp analisar` começa em [analisar.py](analise/analisar.py). Todas as contas passam por [calculos.py](analise/calculos.py), e as figuras e tabelas leem dali.

---

## 5. Mapa do repositório

```
experimento-monografia/
├── SPEC.md               especificação: a fonte única de verdade
├── config.yml            parâmetros do experimento
├── compose.yml           contêineres, com CPU, memória e opções da JVM
├── exp                   comando único do projeto
├── gerador/              A: script do k6
├── gateway/              B: Java, Spring Boot e Resilience4j
├── adquirente/           C: Java, só com o JDK
├── experimento/          orquestrador em Python
├── analise/              métricas, classificação, figuras e tabelas
├── testes/               testes em Python
├── scripts/              ajustes do Linux e leitura do estado do Windows
├── docs/                 hipóteses, decisões, cobertura e medidas do ambiente
├── campanha/             dados brutos (fora do git)
└── saida/                figuras e tabelas geradas (fora do git)
```

### Documentos

| Arquivo | Conteúdo |
|---|---|
| [SPEC.md](SPEC.md) | Objetivo, hipóteses, arquitetura, cenários, execução, validade, análise e limitações |
| [docs/hipoteses.md](docs/hipoteses.md) | As 13 hipóteses, H0 a H12, registradas antes de qualquer execução |
| [docs/decisoes.md](docs/decisoes.md) | O que a SPEC não fixou, com data e motivo |
| [docs/cobertura.md](docs/cobertura.md) | Cada requisito e o teste que o confere; divergências; o que não foi verificado |
| [docs/ambiente.md](docs/ambiente.md) | Versões exatas, imagens, limites dos contêineres e medidas de C |
| [docs/gerador.md](docs/gerador.md) | Validação do gerador de carga |
| [docs/para_o_texto.md](docs/para_o_texto.md) | O que a monografia precisa declarar |
| [docs/perguntas_da_banca.md](docs/perguntas_da_banca.md) | Perguntas difíceis e a resposta que o projeto sustenta |
| [COMECE_AQUI.md](COMECE_AQUI.md) | Guia de operação, da instalação às figuras |
| [TAREFAS.md](TAREFAS.md) | As 16 fases em que o código foi construído |
| [CLAUDE.md](CLAUDE.md) | Regras dadas ao Claude Code, o assistente de IA usado para escrever o código |

### `experimento/`: orquestrador

| Assunto | Arquivos |
|---|---|
| Comandos | [cli.py](experimento/cli.py), [status.py](experimento/status.py), [progresso.py](experimento/progresso.py) |
| Parâmetros e critérios fixos | [configuracao.py](experimento/configuracao.py), [criterios.py](experimento/criterios.py) |
| Ordem dos testes e lista de chegadas | [plano.py](experimento/plano.py), [chegadas.py](experimento/chegadas.py) |
| Um teste, do começo ao fim | [execucao.py](experimento/execucao.py), [coletor.py](experimento/coletor.py), [validade.py](experimento/validade.py) |
| Preparação e calibração | [preparacao.py](experimento/preparacao.py), [calibracao.py](experimento/calibracao.py), [relatorio_preparacao.py](experimento/relatorio_preparacao.py) |
| Campanha: gravação, retomada e noites | [campanha.py](experimento/campanha.py), [bateria.py](experimento/bateria.py), [noite.py](experimento/noite.py), [relatorio.py](experimento/relatorio.py) |
| Proteções da campanha | [liberacao.py](experimento/liberacao.py), [travas.py](experimento/travas.py), [backup.py](experimento/backup.py) |
| Estado do computador | [maquina.py](experimento/maquina.py), [conferencia.py](experimento/conferencia.py) |
| Ensaio curto | [ensaio.py](experimento/ensaio.py) |

### A e C

| Parte | Arquivos |
|---|---|
| A: espera o instante, envia e anota | [gerador.js](gerador/gerador.js) |
| C: rotas HTTP | [Adquirente.java](adquirente/src/main/java/br/usp/experimento/adquirente/Adquirente.java) |
| C: vagas, fila, cobrança, falha e lentidão | [Atendimento.java](adquirente/src/main/java/br/usp/experimento/adquirente/Atendimento.java) |
| C: o que muda e quando | [Agenda.java](adquirente/src/main/java/br/usp/experimento/adquirente/Agenda.java) |

### Testes

| Onde | O que confere |
|---|---|
| [gateway/src/test](gateway/src/test/java/br/usp/experimento/gateway) | B de verdade contra C de verdade, ordem das camadas e respostas |
| [adquirente/src/test](adquirente/src/test/java/br/usp/experimento/adquirente) | Comportamento de C |
| [testes/](testes) | Gerador, orquestrador, validade, queda e retomada, análise |

---

## 6. Como o experimento roda

```mermaid
flowchart LR
    C1["Construir<br/>as imagens"] --> C2["Preparar:<br/>medir x e δ"] --> C3["Revisar<br/>e liberar"] --> C4["4 baterias,<br/>uma por noite"] --> C5["Analisar"]
```

1. **Preparação.** Mede a capacidade x, a variação normal de y e a duração real. Os testes dela não entram na análise.
2. **Revisão e liberação.** O autor revisa o relatório e libera. Um *hash* trava parâmetros, calibração, plano, código e imagens. Se algo mudar, as baterias ficam bloqueadas.
3. **Baterias.** Cada noite começa com uma conferência da máquina. O relatório da noite só mostra funcionamento: ele não traz y nem r por combinação.
4. **Análise.** Só roda com a campanha terminada. A opção `--parcial` permite antes, marca toda saída como "PARCIAL" e registra o uso.

### Um teste

1. Recria B, se a combinação mudou, e aquece a JVM.
2. Zera B e C, e confere o estado inicial.
3. Envia 30 s de aquecimento a 0,8x, com C saudável.
4. Aplica a falha e mede (120 s; 150 s em SA2). Em SC1, acompanha mais 120 s de recuperação.
5. Espera as chamadas pendentes terminarem.
6. Exporta os registros, julga a validade e grava.

O passo a passo está na [SPEC, seção 8.2](SPEC.md#82-passos-de-um-teste).

### Arquivos de um teste

Cada teste grava oito arquivos `.csv.gz` e um `manifesto.json`. O manifesto guarda a combinação, o cenário, as sementes, o commit, as imagens e a validade.

| Origem | Arquivos |
|---|---|
| A | `a_pagamentos`, `a_consultas` |
| B | `b_requisicoes`, `b_amostras`, `b_banco` |
| C | `c_chamadas`, `c_amostras` |
| Contêineres | `recursos` (CPU, memória e relógio) |

As colunas estão na [SPEC, seção 7.4](SPEC.md#74-arquivos-de-um-teste).

---

## 7. O que garante a validade

| Risco | Como o experimento trata | Onde ver |
|---|---|---|
| Ajustar a hipótese ao resultado | Hipóteses e regras de veredito registradas antes dos dados | [docs/hipoteses.md](docs/hipoteses.md) |
| Descartar um teste porque o resultado pareceu estranho | 14 critérios de validade, que nunca olham y nem r | [validade.py](experimento/validade.py) |
| Mudar parâmetro no meio da coleta | *Hash* que bloqueia as baterias | [liberacao.py](experimento/liberacao.py) |
| Favorecer uma técnica pela ordem ou pela hora | Plano determinístico e equilibrado por quarto da noite | [plano.py](experimento/plano.py) |
| Comparar combinações sob cargas diferentes | Mesmas chegadas para todas, por semente | [chegadas.py](experimento/chegadas.py) |
| Esconder o atraso do gerador | Latência contada do instante planejado | [metricas.py](analise/metricas.py) |
| Perder ou duplicar teste em uma queda | O estado vem sempre do disco, com SHA-256 de cada arquivo | [campanha.py](experimento/campanha.py) |
| Erro de contagem entre A, B e C | Reconciliação pagamento por pagamento | [reconciliacao.py](analise/reconciliacao.py) |
| Repetição ou limite escondido nas bibliotecas | Desligados e conferidos por teste | [GatewayBaseTest.java](gateway/src/test/java/br/usp/experimento/gateway/GatewayBaseTest.java) |

**Incerteza.** São cinco repetições, e a análise não usa teste de significância. Uma diferença só conta se passar da margem δ, de no mínimo 0,05. Uma conclusão que muda ao retirar qualquer rodada aparece como **inconclusiva**. O motivo está na [SPEC, seção 9.6](SPEC.md#96-repetições-blocos-e-incerteza).

**Mudança declarada.** A regra de recomendação por origem mudou antes de qualquer dado, mas depois da simulação. O registro está em [docs/decisoes.md](docs/decisoes.md).

---

## 8. Como executar

### Requisitos

- Ubuntu 24.04. O ambiente do estudo é o WSL2, em um Ryzen 5 3600X com 16 GB.
- 10 CPUs visíveis no Linux e 10 GB de memória. Cada contêiner fica preso a CPUs fixas, da 0 à 8.
- Docker Engine com Compose, Java 21, Maven, Python 3.12 e git.
- Os ajustes de rede e de relógio do [COMECE_AQUI.md](COMECE_AQUI.md), seção 1.4.

As versões exatas estão em [docs/ambiente.md](docs/ambiente.md).

### Conferir o código

```bash
git clone https://github.com/Giordano26/experimento-monografia.git
cd experimento-monografia
./exp construir          # cria o ambiente Python, compila e gera as imagens
mvn -q verify            # testes Java
.venv/bin/pytest -q      # testes Python; parte deles sobe contêineres
./exp ensaio             # ~8 min: base e conjunto em S0, SA1 e SC1, com tempos curtos
```

No terminal, os comandos demorados mostram um painel no rodapé. Em `ensaio`, `preparar` e `bateria`, ele traz o teste e a fase atuais, quantos faltam, o fim previsto e o uso de CPU, memória e disco, com o que sobra. Nos outros, traz a etapa, o tempo e o uso da máquina. Ele não mostra resultado.

O ensaio confere o caminho completo e grava em `saida/ensaio/`. **Ele não gera dado válido.**

### Todos os comandos

| Comando | O que faz |
|---|---|
| `./exp verificar` | Confere a máquina; não mede nada. Lê também o estado do Windows |
| `./exp construir` | Compila e gera as imagens |
| `./exp ensaio` | Teste curto, de ponta a ponta |
| `./exp preparar` | Preparação completa (~1,5 h) |
| `./exp relatorio preparacao` ou `bateria N` | Gera de novo o relatório |
| `./exp liberar --hash H` | Trava a configuração e libera as baterias |
| `./exp bateria N` ou `extra` | Começa ou continua uma bateria (~10 h) |
| `./exp pausar` | Para ao fim do teste atual |
| `./exp status` | Mostra a situação e o próximo passo |
| `./exp backup` | Copia a campanha e confere a cópia |
| `./exp analisar` | Gera figuras, tabelas e apêndice em `saida/analise/` |

`preparar`, `liberar` e `bateria` pedem confirmação digitada em um terminal. Para repetir a campanha inteira, siga o [COMECE_AQUI.md](COMECE_AQUI.md).

---

## 9. Limites do estudo

Cada limite traz o motivo da escolha e o que **não** se pode concluir por causa dele.

| Limite | Por que ficou assim | O que não se pode concluir |
|---|---|---|
| **A falha total de C não é medida** | Com C fora do ar, nenhum pagamento tem sucesso: y = 0 nas 16 combinações. A métrica principal não distinguiria nenhuma técnica (ver abaixo) | Que o circuit breaker é pouco útil em geral. As conclusões valem para lentidão e falha **parcial** |
| **Falhas simultâneas em A e C não são medidas** | O estudo pergunta pelo efeito de cada origem. Com as duas juntas, não se saberia a qual delas atribuir a perda | Como as técnicas agem quando as duas falhas coincidem |
| **C é simulado, e tudo roda na mesma máquina** | A simulação permite repetir a mesma falha em todas as combinações e saber exatamente o que C cobrou | Que os valores absolutos se repetem em produção. O que interessa é a comparação entre combinações |
| **O banco fica em memória** | O disco não é objeto de estudo e seria fonte de ruído | O efeito de um banco lento |
| **B tem uma só dependência externa** | O estudo trata de uma cadeia de três elos, A → B → C | Quanto o bulkhead isola várias dependências. A consulta mostra só parte disso |
| **Os parâmetros são fixos** | Variar todos multiplicaria os testes. A sensibilidade cobre os dois ligados às interações previstas: limite da admissão (SC1) e limiar do circuit breaker (SC4) | Que os valores usados são ideais. O limiar de 30% serve para expor a interação e não é recomendação |
| **A fila do Tomcat fica no valor padrão** | É a configuração de um serviço Spring Boot sem ajuste | O tamanho do colapso com outra fila: ele depende dela |
| **Os clientes não repetem** | Isola o efeito do retry de B | Quanto a repetição dos clientes agrava a sobrecarga |
| **As falhas de C são independentes entre si** | Um sorteio por chamada mantém a taxa de erro controlada | O efeito de falhas em rajada, comuns na prática |
| **São cinco repetições, em uma máquina** | A campanha já ocupa quatro noites, com ~39 h de medição | Significância estatística. A decisão usa a margem δ e a estabilidade |
| **As recomendações contam situações testadas** | A frequência de cada falha varia de um sistema para outro, e o estudo não a mede | Que a combinação recomendada é a melhor em qualquer sistema |


---

## 10. Glossário

| Termo | Significado |
|---|---|
| A, B, C | clientes simulados, gateway e sistema de pagamento externo simulado |
| Combinação | quais técnicas estão ligadas em B, como `adm+blk` |
| `t@N` | a técnica `t` com o parâmetro N no lugar do valor padrão, como `cb@50` |
| Cenário | a carga de A e o estado de C |
| Teste | uma combinação em um cenário, uma vez |
| Rodada | as 16 combinações nos 7 cenários |
| Bateria | o que roda em uma noite |
| Coorte | os pagamentos planejados para dentro da janela medida |
| x | capacidade medida de C saudável, em pagamentos/s |
| δ | menor diferença de y tratada como relevante |
| Serve | a combinação fica a no máximo δ do maior y daquele cenário |
