# SPEC: experimento final da monografia

**Monografia:** Arquitetura de admissão e enfileiramento para gateways de pagamento sob alta demanda (Stéfano Giordano, PECE/Poli-USP)
**Versão:** 1.0, 28/12/2026. Não muda depois da preparação: `versao_spec` entra no hash.
**Papel:** fonte única de verdade. Código, testes e análise derivam deste arquivo. Se o código divergir, o código está errado.

**Como ler**
- `REQ-xxx`: requisito verificável. Todo REQ é citado no nome ou no comentário de ao menos um teste, ou em uma verificação automática da execução.
- **[SIM]**: número previsto por simulação feita só para desenhar o experimento. Nunca é dado da monografia.
- **[CONFERIR]**: não foi possível verificar ao escrever; a fase indicada em `TAREFAS.md` verifica.
- Nomes de código, rotas e arquivos em português, sem acento.

**Termos**

| Termo | Significado |
|---|---|
| A, B, C | clientes (simulados pelo k6), gateway, sistema de pagamento externo (simulado) |
| Combinação | quais técnicas estão ligadas em B. Há 16 |
| `t@N` | a técnica `t` com o parâmetro N no lugar do valor da matriz. Exemplos: `adm@60`, `cb@50` |
| Cenário | a carga de A e o estado de C |
| Teste | uma combinação em um cenário, uma vez |
| Rodada | as 16 combinações nos 7 cenários (112 testes). É também o bloco estatístico |
| Bateria | o que roda em uma noite |
| Coorte | pagamentos que A planejou enviar dentro da janela medida |
| Conjunto | a combinação com as quatro técnicas |
| y | fração útil: sucessos no prazo ÷ pagamentos ofertados |
| r | cobranças sem confirmação ÷ pagamentos ofertados |
| δ | menor diferença de y tratada como relevante (9.3) |
| Serve | a combinação fica a no máximo δ do maior y daquele cenário (9.8) |
| x | capacidade medida de C saudável, em pagamentos/s |

---

## 1. Objetivo, perguntas e hipóteses

Avaliar, em ambiente controlado, como controle de admissão, bulkhead, circuit breaker e retry se comportam **em conjunto** no serviço do meio de uma cadeia (A → B → C), conforme a falha venha da entrada (A) ou da saída (C). Produto final: recomendações por origem da falha.

| ID | Pergunta |
|---|---|
| P0 | Excesso em A e lentidão em C levam B ao mesmo estado (pool cheio)? |
| P1 | Sem proteção, perde-se mais que o excedente, qualquer que seja o lado da falha? |
| P2 | Que efeito cada técnica tem sozinha, em cada origem de falha? |
| P3 | Que pares se complementam, se sobrepõem ou se atrapalham? |
| P4 | O que cada técnica acrescenta ou retira do conjunto completo? |
| P5 | Quantas cobranças ficam sem confirmação, e as técnicas reduzem isso? |
| P6 | B se recupera quando a causa acaba? |
| P7 | As conclusões dependem da calibração? |
| P8 | Que combinação recomendar para cada origem de falha, e a origem basta para decidir? |

### 1.1 Hipóteses

São previsões, não critérios de aceite. Foram registradas antes de qualquer execução, mas depois da simulação que ajudou a desenhar o experimento. Origem: **T** = teoria do texto; **S** = simulação. O limiar δ está na seção 9.

| ID | Hipótese | Previsão [SIM] | Origem | Se falhar, significa |
|---|---|---|---|---|
| H0 | Na `base`, SA1 e SC1 enchem o pool de B; S0 e SC2, não | pool cheio 99% da janela em SA1 e SC1; 0% em S0 e SC2 | T (2.1.3) e S | O "mesmo estado" não ocorre nesta configuração. A frase da 2.1.3 fica restrita à teoria |
| H1 | Na `base`, em SA1 e em SC1, perde-se mais que o excedente | SA1: y ≈ 0,02; se só o excedente se perdesse, 0,67. SC1: 0,00 contra 0,27 | T (1.1, 2.3) e S | A frase central da 1.1 não se sustenta neste ambiente. Conferir a fila de B |
| H2 | Admissão e bulkhead, com o mesmo limite, são redundantes em SA1, SA2 e SC1 | y ≈ 0,67; 0,90; 0,26 para os dois e para o par | T (Little) e S | O lugar onde a técnica atua importa mais do que o número do limite |
| H3 | O bulkhead preserva a consulta que não depende de C; a admissão, não | SC1: 1,00 com `blk`; 0,27 com `adm`. O `cb` sozinho também deve dar 1,00 e é mostrado à parte | T (definição de bulkhead) e S | O isolamento atribuído ao bulkhead não aparece |
| H4 | Admissão e bulkhead prejudicam quando C só fica lento na rede (SC2) | `base` 1,00; com limite 0,25 | T (Little) e S | Os limites têm folga maior que a calculada |
| H5 | Sob 10% de erro (SC3), o retry ajuda e o circuit breaker é indiferente | retry leva y de 0,90 a 0,99 ou mais | S | A repetição custa mais do que rende mesmo com falha baixa |
| H6 | Sob 40% de erro (SC4), o retry sozinho prejudica; com um limitador, ajuda | `base` 0,60; `rt` 0,03; `adm+rt` 0,69; `blk+rt` 0,76 | S | Não há a complementaridade mais forte prevista |
| H7 | Em SC4, o efeito do circuit breaker depende do limiar. Abaixo da taxa de erro, retira o ganho do conjunto; acima, é indiferente | conjunto: 0,05 com limiar 30%; 0,69 com 50%, igual a `adm+blk+rt` | S | O circuit breaker não conflita com o retry, ou o limiar não é a causa |
| H8 | Um limitador reduz as cobranças sem confirmação em SA1 e SC1 | SC1: r de 1,00 para 0,001. SA1: de 0,74 para 0 | T (2.4) e S | As proteções não aliviam o problema funcional |
| H9 | Terminada a lentidão (SC1), a `base` não volta em 120 s; com limitador, volta de imediato; com circuit breaker, em até ~10 s | não volta; 0 s; 5 s | T (2.3.3) e S | A degradação acaba junto com a causa |
| H10 | A admissão com limite 60 ou 80 perde o efeito em SC1; com o bulkhead de 40, o efeito volta | 0,01 e 0,00; com `blk`, 0,27 | T (N < X·T) e S | O limite tolera mais erro de calibração que o previsto |
| H11 | Nenhuma combinação serve nos 7 cenários | limitadores perdem em SC2; combinações sem limitador perdem em SA1 | S | Existe uma combinação que serve em todas as situações |
| H12 | A origem, sozinha, não basta para escolher as técnicas. (a) As combinações que servem em SA1 são as mesmas que servem em SC1, embora as origens sejam diferentes. (b) Nenhuma combinação serve ao mesmo tempo em SC1 e em SC2, embora a origem seja a mesma | (a) as 12 com `adm` ou `blk`, nas duas; (b) 12 contra 4, sem interseção | T (2.1.3, M2) e S | (b) falsa: uma mesma escolha serve às duas lentidões da saída, e a frase "depende de onde ela está" fica como está. Só (a) falsa: "confirmada em parte" |

- **REQ-H01** `docs/hipoteses.md` recebe cópia desta tabela no primeiro commit. A análise lê os IDs e preenche "confirmada", "refutada" ou "inconclusiva" pela regra 9.7 (em H12, também "confirmada em parte"). O arquivo não muda depois da liberação. No mesmo commit, `docs/decisoes.md` começa com o registro da 9.8.

Se H12 se confirmar, a frase da 1.3 da monografia ("depende de onde ela está") fica incompleta, não errada. O texto **não muda agora**; o autor decide com os dados.

### 1.2 O que o Little prova e o que não prova
O experimento usa L = λ·W para dimensionar e para conferir a instrumentação. A igualdade L = X·W é quase uma identidade contábil. **Não apresentar a conferência como resultado.** O que se testa é H0 (o pool enche nos dois casos) e o papel do prazo (H1).

---

## 2. Rastreabilidade

### 2.1 Do texto para o experimento

| ID | Afirmação do texto (seção) | Pergunta | Cenários | Combinações | Métrica | Saída | Seção da monografia |
|---|---|---|---|---|---|---|---|
| AF1 | Passada a capacidade, perde-se mais que o excedente (1.1, 2.3.1) | P1 | SA1, SC1, curva | `base` × ideal | y | Fig. 1, Fig. 2 | 5.1 |
| AF2 | A capacidade de B depende da de C (1.1) | P1 | SC1 | `base`, limitadores | y, vazão de C | Fig. 2, Tab. 1 | 5.1 |
| AF3 | A falha pode vir da entrada ou da saída (1.1, 1.3) | P1, P2 | SA1, SA2; SC1 a SC4 | todas | y | Tab. 1 | 5.2 |
| AF4 | Sob sobrecarga, chamadas expiram antes da resposta (1.1) | P5 | SA1, SC1 | `base` | distribuição das respostas | Fig. 2 | 5.1 |
| AF5 | A cobrança pode ocorrer sem que o cliente saiba (1.1, 2.4) | P5 | SA1, SA2, SC1 | todas | r | Fig. 6 | 5.4 |
| AF6 | Cada técnica cobre uma parte do problema (1.1, 2.5) | P2 | todos | isoladas | y, Δ | Tab. 1, Fig. 2 | 5.2 |
| AF7 | O bulkhead evita que uma parte comprometa o todo (1.1, 2.5.2) | P2 | SA1, SC1, SC2 | todas | consultas no prazo | Tab. 4 | 5.2 |
| AF8 | As técnicas juntas não se somam simplesmente (1.3) | P3 | todos | 6 pares | classificação, contraste I | Fig. 3 | 5.3 |
| AF9 | Umas se complementam, outras são redundantes, outras atrapalham (1.2) | P3, P4 | todos | 16 | classificação, contribuição | Fig. 3, Fig. 5 | 5.3 |
| AF10 | Retry com circuit breaker pode piorar a situação (1.3) | P3 | SC3, SC4 | `rt`, `cb`, `cb+rt`, conjunto; em SC4, também com `cb@50` | y, pressão sobre C | Fig. 3, Tab. 2 | 5.3 |
| AF11 | Excesso em A e lentidão em C levam B ao mesmo estado (2.1.3, M2) | P0 | S0, SA1, SC1, SC2 | `base` | threads ocupadas, fila, W[c] | Fig. 0 | 5.1 (elo de apoio) |
| AF12 | Em modelo aberto, nada em A contém o acúmulo (2.1.2) | P0, P1 | SA1 | `base` | fila no tempo | Fig. 0 | 5.1 |
| AF13 | O pool cheio só derruba a vazão útil quando a espera passa do prazo (M2) | P0, P7 | SC1, SC2, curva | `base`, `adm@60`, `adm@80` | y, latência | Fig. 1, Tab. 3 | 5.1, 5.5 |
| AF14 | Há efeitos na recuperação após um pico (2.3, 2.3.3) | P6 | SA2, SC1 | todas | tempo de recuperação | Fig. 4 | 5.4 |
| AF15 | Limitar a concorrência é a escolha fundamentada (2.1) | P2, P7 | SA1, SC1; SC2 como contraprova | `adm`, `blk` | y | Tab. 1, Tab. 3 | 5.5 |
| AF16 | A calibração relativa muda o resultado (2.6.2) | P7 | SC1, SC4 | sensibilidade | y, classificação | Fig. 3, Tab. 3 | 5.5 |
| AF17 | Saber qual técnica ajuda depende de onde a falha está (1.3) | P8 | todos | 16 | conjunto das que servem | Tab. 5, Tab. 6 (H11, H12) | 5.6 |
| AF18 | O resultado são recomendações por origem da falha (1.2) | P8 | todos | 16 | cobertura, arrependimento, r, consultas | Tab. 5 | 5.6 e 6 |

### 2.2 Do experimento para o texto

| Item medido | Existe por causa de |
|---|---|
| S0 (normal) | AF6, AF9: mostrar que a proteção não custa nada sem falha; controle de tudo |
| SA1 | AF1, AF3, AF4, AF11, AF12 |
| SA2 | AF3, AF14 |
| SC1 | AF2, AF3, AF5, AF11, AF14, AF16 |
| SC2 | AF13, AF15: B lento **sem** perda de capacidade; contraprova dos limitadores |
| SC3, SC4 | AF3, AF8, AF10 |
| Curva de carga | AF1, AF13 |
| Sensibilidade (admissão 60/80; circuit breaker 50%) | AF10, AF16 |
| y; categorias; latência | AF1 a AF4, AF6, AF9 |
| r | AF5 |
| Consultas no prazo | AF7 |
| Threads, fila, W[c] | AF11, AF12 |
| Pressão sobre C e amplificação | AF10 |
| Tempo de recuperação | AF14 |
| CPU, memória, atrasos, L contra X·W | nenhuma afirmação: só validade. **Não vão para o capítulo de resultados** |

**Cenário pouco informativo, mantido:** em S0 a previsão é y ≈ 1,00 nas 16 combinações. Fica porque é o controle, custa ~4 h no total e foi decisão do autor.

### 2.3 Afirmações que o experimento não testa

| Afirmação | Motivo |
|---|---|
| Autoscaling reativo ou preditivo não resolve (1.1) | Vem da literatura. Aqui os recursos são fixos |
| Réplicas de B não ampliam C (1.1) | Dedução. Há uma só instância de B |
| Microsserviços têm dependências complexas (1.1) | Vem da literatura. A cadeia aqui tem três elos |
| O gateway de pagamento é caso representativo (1.1) | Argumento. C é simulado |
| Falha em cascata além de B (2.3.2) | Não há serviço à frente de A |
| Clientes que repetem agravam a sobrecarga (2.1.2) | A não repete, para isolar o retry de B |
| Fechado × aberto (2.1.2) | Só o modelo aberto representa A |
| Efeito dos timeouts (2.5.5) | Ligados em todas as combinações |
| Duplicidade, idempotência e reconciliação | Fora do escopo por decisão do autor. Duplicidade é invariante (zero) |
| Lacuna da literatura (1.3) | É de revisão bibliográfica |
| Falha total de C; falhas em A e C ao mesmo tempo | Não medidas. Declarar como limitação. Com 100% de erro, y = 0 em todas as combinações |

- **REQ-Q01** A análise falha se uma figura ou tabela não citar ao menos um ID AFn, ou se um AFn de 2.1 não tiver saída gerada.

---

## 3. Arquitetura e ambiente

```
 k6 (A) ──HTTP──> gateway (B) ──HTTP──> adquirente (C)
                  Spring Boot            HttpServer do JDK
                       │
                   PostgreSQL
orquestrador e análise: Python, fora dos contêineres
```

### 3.1 Versões

| Componente | Versão | Verificação |
|---|---|---|
| Java | 21 (LTS), pacote `openjdk-21-jdk` do Ubuntu 24.04; imagem `eclipse-temurin:21-jre-noble` | Spring Boot 4.1 aceita Java 17 a 27 (documentação). A imagem exata: **[CONFERIR]**, fase 0 |
| k6 | **2.4.0**, imagem `grafana/k6:2.4.0` por *digest* | o programa foi compilado do repositório oficial e testado (3.2). A imagem: **[CONFERIR]**, fase 0 |
| Spring Boot (só em B) | **4.1.4** | Maven Central, 17/12/2026. A 4.2.1 existe, mas a linha 4.2 tem um mês; a 4.1 já recebeu quatro correções |
| Tomcat, HttpClient 5, driver PostgreSQL, HikariCP | 11.0.30; 5.6.5; 42.7.15; 7.0.2 | os que o Spring Boot 4.1.4 gerencia. Não fixar à mão |
| Resilience4j | **2.4.0**, só `resilience4j-circuitbreaker`, `-bulkhead` e `-retry` | Maven Central, 14/03/2026. Alvo Java 17 |
| PostgreSQL | **18.7** (`postgres:18.7-bookworm`) | 12/11/2026. A 19.0 acabou de sair |
| Testcontainers | 2.0.5 (`testcontainers-postgresql`) | gerenciado pelo Spring Boot |
| Python | 3.12 do Ubuntu 24.04; `pyyaml`, `numpy`, `pandas`, `matplotlib`, `pytest`, `rich` | versões exatas em `requirements.lock` na fase 0; `rich` só para o painel (REQ-X06) |
| Ubuntu | 24.04 no WSL2 | |
| Docker Engine | a do repositório oficial, dentro do Ubuntu | não usar Docker Desktop |

- **REQ-V01** Resilience4j é usado como biblioteca pura, montado em código. **Não** usar o starter `resilience4j-spring-boot4` nem anotações. *Motivo:* a ordem das camadas fica em um ponto só e a compatibilidade com o Spring Boot deixa de ser risco.
- **REQ-V02** Starters do Spring Boot 4: `spring-boot-starter-webmvc` (o antigo `-web` mudou de nome) e `spring-boot-starter-jdbc`. Classes do Tomcat embutido ficam em `org.springframework.boot.tomcat`.
- **REQ-V03** Versões exatas em `pom.xml`, `compose.yml` (imagens por *digest*) e `requirements.lock`. Nada de `latest`.

> **O que não foi testado antes de entregar esta spec.** O par Spring Boot 4.1.4 + Resilience4j 2.4.0 **não foi compilado**: o ambiente em que ela foi escrita não baixa pacotes do Maven Central. As versões foram lidas lá, e o comportamento das exceções, no código-fonte. Contêineres e WSL2 também não foram testados. Por isso a fase 0 é um projeto mínimo que prova a compatibilidade, a ordem das camadas e o tratamento de exceções antes de qualquer outra coisa.

### 3.2 Por que k6, com lista de chegadas própria
O k6 é ferramenta conhecida, que o autor já usa, e deixa pouco código próprio a defender. O que o experimento exige, ele atende:
- **Mesmas chegadas para todas as combinações.** O k6 não sorteia nada: recebe pronta a lista de instantes, gerada por semente (seção 6). As 16 combinações recebem a mesma sequência, o que torna a comparação pareada. O `constant-arrival-rate` do k6 não serve: tem espaçamento fixo, não é Poisson, e repetiria as mesmas chegadas nas 5 rodadas.
- **Um registro por pagamento**, para reconciliar A, B e C.
- **Latência contada desde o instante planejado.** Se o gerador atrasar, o atraso aparece na medida em vez de sumir.

Medido em 2 núcleos divididos com o destino, com o script da seção 6: 566 pagamentos/s (2,0x) mais as consultas, 60 s, 3.623 usuários virtuais: 38.911 registros, nenhum perdido; atraso de envio com p99 de 14 ms e máximo de 46 ms. Em teste equivalente, ~1,3 GB de memória.

### 3.3 Por que não há Prometheus nem Grafana
Nenhuma métrica precisa deles. As de pagamento vêm dos registros individuais. As de estado vêm de amostras de 100 ms gravadas pelo próprio serviço. CPU e memória vêm dos cgroups. Prometheus e Grafana ocupariam memória e CPU na mesma máquina e dariam amostras mais grossas (segundos).

### 3.4 Divisão da máquina (Ryzen 5 3600X, 16 GB)

`.wslconfig`: `processors=10`, `memory=10GB`, `swap=0`. Ficam 2 threads e ~6 GB para o Windows.

| Parte | CPUs do WSL | Memória do contêiner | Heap |
|---|---|---|---|
| B | 0-3 | 2 GB | 1 GB |
| C | 4-5 | 3 GB | 2 GB |
| Gerador (k6) | 6-7 | 2 GB | — |
| PostgreSQL | 8 | 1,5 GB (dados em `tmpfs` de 768 MB) | — |
| Orquestrador, coletor e sistema | 9 | sem limite | — |

Soma dos limites: 8,5 GB dos 10 GB. C recebe 2 GB de heap porque, em SC1 na `base`, a fila de C chega a ~17 mil chamadas **[SIM]**. Medido fora de contêiner, com 17 mil chamadas retidas e heap de 1 GB: 516 MB em uso e maior pausa de 46 ms. A preparação mede o pico real.

- **REQ-I01** `cpuset` e `mem_limit` por contêiner. Em B e C: heap fixo (`-Xms` = `-Xmx`), `-XX:+UseG1GC`, `-XX:+AlwaysPreTouch` e `-Dsun.net.httpserver.nodelay=true` (motivo em REQ-C01; em B vale para a porta de administração). Os três contêineres que gravam ou leem arquivos do projeto rodam com o usuário do autor (`user:`), não como `root`.
- **REQ-I02** Rede do host (`network_mode: host`), só em 127.0.0.1. Portas: PostgreSQL 15432; B 18080 (pagamentos) e 18082 (admin); C 18081 (cobranças) e 18083 (admin).
- **REQ-I03** `ulimit nofile` = 100000 nos contêineres.
- **REQ-I04** PostgreSQL com dados em `tmpfs` e `synchronous_commit=off`, `max_wal_size=256MB`. *Motivo:* o disco não é objeto de estudo e seria fonte de ruído. Declarar no texto.
- **REQ-I05** Ajustes do Linux em `/etc/sysctl.d/99-experimento.conf`:
```
net.ipv4.ip_local_port_range = 10000 65000
net.ipv4.ip_local_reserved_ports = 15432,18080-18083
net.netfilter.nf_conntrack_max = 524288
```
  *Motivo:* cada pagamento abandonado gasta uma conexão nova. Com ~425/s em aberto e 60 s de espera do sistema operacional, são ~26 mil portas; o intervalo padrão tem 28 mil.

### 3.5 Escala da carga
C tem 30 vagas e atende em 105 ms: 30 ÷ 0,105 ≈ 286/s em teoria. Com a imprecisão do relógio, espera-se x ≈ 280.

**Decisão: não reduzir a escala.** O pico planejado (1,5x ≈ 425/s) e o maior ponto da curva (2,0x ≈ 566/s) são pequenos para 4 threads de CPU; quase todo o tempo é espera. A preparação confirma, mostrando a CPU de B em SA1 com a faixa esperada de até 70%.

**Plano B, só se a revisão da preparação concluir que a máquina não aguenta:** dividir tudo por 2 mantém as razões: vagas 15; threads de B 100; limite 20; fila da admissão 10; `max-connections` 4096. T, SLO e tempos não mudam. Exige nova versão da spec e nova preparação.

---

## 4. Sistema C: adquirente simulado

- **REQ-C01** 30 vagas, fila FIFO sem limite (semáforo justo). Nada antes das vagas pode limitar. C usa o `com.sun.net.httpserver.HttpServer` do JDK, com uma thread virtual por chamada e *backlog* de 4096, **sem Spring**. A exigência de Spring Boot é de B; aqui ele gastaria três vezes mais memória justamente no colapso. Na linha de comando de C, **obrigatório**:
```
-Dsun.net.httpserver.nodelay=true
-Dsun.net.httpserver.maxIdleConnections=40000
-Dsun.net.httpserver.idleInterval=3600
```
  *Motivo:* sem a primeira, cada resposta atrasa ~44 ms (medido), o que muda SC2, o tempo de C e toda a calibração. Sem as outras, C fecha as conexões ociosas acima de 200, e B pode ler isso como `DESCONHECIDO`.
- **REQ-C02** Tempo de atendimento log-normal, com média m e coeficiente de variação 0,2: `m · exp(σ·z − σ²/2)`, σ² = ln(1 + 0,2²), z normal padrão. Média saudável: 105 ms.
- **REQ-C03** **A cobrança acontece mesmo que B desista.** Toda chamada recebida é atendida até o fim. A cobrança é registrada ao terminar o atendimento.
- **REQ-C04** Falha parcial: sorteio independente por chamada. A que falha ocupa a vaga pelo tempo normal, responde 503 e **não** cobra.
- **REQ-C05** Lentidão em dois modos: `servico` (média do atendimento sobe; a capacidade cai) e `rede` (a resposta atrasa **depois** de liberar a vaga; a capacidade não muda).
- **REQ-C06** O estado de C segue uma agenda com instantes absolutos, enviada antes do teste. C muda sozinho na hora certa; o orquestrador não envia comando durante a medição. A agenda vale para o instante em que o atendimento começa.
- **REQ-C07** Sorteios da n-ésima chamada saem de geradores `java.util.Random` com sementes próprias para tempo e falha.
- **REQ-C08** C não elimina repetições: duas chamadas com o mesmo `idPagamento` geram duas cobranças.
- **REQ-C09** Modo de drenagem: a partir do comando, cada chamada na fila é atendida em 1 ms, sem limite de vagas. **A agenda continua valendo**, inclusive a taxa de falha do instante. Tem três usos, e só estes: fim de teste, quando A já desistiu de tudo (8.2); aquecimento da JVM de B; teste do gerador (11.1). `/zerar` desliga.

### 4.1 API de C (porta 18081)

`POST /cobrancas` com `{"idPagamento":"...","valorCentavos":1000}`
- 200 `{"situacao":"COBRADO"}`
- 503 `{"situacao":"FALHA"}`

### 4.2 Admin de C (porta 18083)

| Rota | Corpo ou resposta |
|---|---|
| `GET /saude` | 200 `{"pronto":true}` |
| `POST /zerar` | 409 se houver chamada em andamento; senão limpa registros, filas e agenda, e desliga a drenagem |
| `POST /agenda` | `{"sementeTempo":1,"sementeFalha":2,"trechos":[{"inicioNs":0,"fimNs":0,"mediaMs":500,"redeMs":0,"erro":0.0}]}`. Fora dos trechos, C é saudável |
| `POST /drenar` | liga REQ-C09 |
| `GET /estado` | `{"emAtendimento":0,"naFila":0,"aguardandoRede":0,"registros":0,"agendaAtiva":false,"drenando":false}` |
| `GET /exportar/chamadas` | CSV (7.4) |
| `GET /exportar/amostras` | CSV (7.4) |

---

## 5. Sistema B: gateway

Fluxo do pagamento: `admissão → grava RECEBIDO → Retry( CircuitBreaker( Bulkhead( HTTP com timeouts ))) → grava estado final → responde`

- **REQ-B01** Uma thread de plataforma por requisição. Threads virtuais desligadas em B.
- **REQ-B02** Tomcat com os **valores padrão do Spring Boot, escritos na configuração**: `threads.max=200`, `max-connections=8192`, `accept-count=100`. São ameaça à validade declarada: a fila longa é condição para o colapso de H1. Com fila de 50 lugares, a perda desaparece **[SIM]**.
- **REQ-B03** Nenhuma conexão com o banco fica retida durante a chamada a C. Pool do banco: 30.
- **REQ-B04** **Nenhum limite escondido antes das técnicas.** Pool HTTP para C com 400 conexões no total e por rota.
- **REQ-B05** **Nenhuma repetição escondida.** Chamar `disableAutomaticRetries()` no HttpClient 5. *Motivo:* a estratégia padrão repete uma vez toda resposta 503 ou 429, inclusive em POST. Isso ligaria um retry na `base`.
- **REQ-B06** A administração roda em um `com.sun.net.httpserver.HttpServer` próprio, na porta 18082, com 2 threads. *Motivo:* com o Tomcat saturado, uma rota de controle na porta de pagamentos ficaria atrás de milhares de requisições.
- **REQ-B07** `cobrado:false` só é devolvido quando B **sabe** que não houve cobrança: recusa local, falha ao conectar, ou 5xx de C.

### 5.1 Exceções da chamada a C

| O que ocorreu | Exceção de B | Retry repete? | Circuit breaker |
|---|---|---|---|
| Resposta 5xx | `FalhaSemCobranca` | sim | falha |
| Falha ao conectar (recusada ou acima de 250 ms) | `FalhaSemCobranca` | sim | falha |
| Pool HTTP sem conexão livre em 250 ms (`ConnectionRequestTimeoutException`) | `FalhaSemCobranca`, código `C_INACESSIVEL` | sim | falha |
| Sem resposta em 1 s | `SemResposta` | **não** | falha |
| Conexão caiu depois do envio | `SemResposta` | **não** | falha |
| Bulkhead cheio | `BulkheadFullException` | não | **ignorada** |
| Circuito aberto | `CallNotPermittedException` | não | não passa por ele |

Armadilhas, lidas no código-fonte:
- `ConnectTimeoutException` do HttpClient 5 **estende** `SocketTimeoutException`. Tratar a de conexão primeiro.
- No Resilience4j, uma exceção que não é "registrada" nem "ignorada" conta como **sucesso**. `BulkheadFullException` tem de estar em `ignoreExceptions`. Assim ela também devolve a permissão no estado semiaberto.
- `maxAttempts` inclui a primeira chamada.

**Por que o limiar é 30%.** Ele foi posto entre os dois níveis de erro (10% e 40%) para que o circuito fique fechado em SC3 e abra em SC4. Com 50%, o padrão da biblioteca, ele não abriria em nenhum dos dois por erro de C, e a interação com o retry não seria observada. O 30% serve para expor o mecanismo; **não é recomendação**. Por isso SC4 é medido também com 50% (7.2) e os dois resultados aparecem com o mesmo destaque.

### 5.2 Técnicas

Cada técnica é um profile do Spring. Sem o profile, a camada não existe.

| Técnica | Sigla | Profile | Parâmetros da matriz |
|---|---|---|---|
| Admissão | `adm` | `admissao` | 40 em andamento; até 20 esperando por no máximo 100 ms |
| Bulkhead (semáforo) | `blk` | `bulkhead` | 40 chamadas simultâneas a C; espera 0 |
| Circuit breaker | `cb` | `circuit-breaker` | janela de 10 s por tempo; mínimo de 20 chamadas; abre com 30% de falhas; 5 s aberto; 10 chamadas no semiaberto |
| Retry | `rt` | `retry` | 3 tentativas no total; espera de 100 ms e 200 ms, com variação de ±50% |
| Timeouts | sempre | — | conexão 250 ms; resposta 1 s; obter conexão do pool 250 ms |

- **REQ-T01** Os parâmetros são idênticos em todas as combinações da matriz.
- **REQ-T02** Ordem fixa, de fora para dentro: Retry → CircuitBreaker → Bulkhead → HTTP. Montagem em uma única classe, `CadeiaDeProtecao`.
- **REQ-T03** A admissão é um filtro do servlet, antes de ler o corpo, gravar no banco ou chamar C. Vale para pagamentos e consultas. Semáforo justo; quem passa de 20 na espera é recusado na hora.
- **REQ-T04** O critério de chamada lenta do circuit breaker fica inerte (`slowCallRateThreshold=100`, `slowCallDurationThreshold=60s`). `automaticTransitionFromOpenToHalfOpenEnabled=false`.
- **REQ-T05** B desiste antes de A: 3 × (0,25 + 1,0) + 0,45 + 0,1 = **4,3 s < 5 s**. Não inclui a espera na fila do Tomcat, que B não controla.
- **REQ-T06** Espera do retry: `IntervalFunction.ofExponentialRandomBackoff(100, 2.0, 0.5)`.

Esqueleto obrigatório da montagem:
```java
Supplier<Resposta> c = () -> clienteC.cobrar(pagamento);
if (bulkhead != null)       c = Bulkhead.decorateSupplier(bulkhead, c);
if (circuitBreaker != null) c = CircuitBreaker.decorateSupplier(circuitBreaker, c);
if (retry != null)          c = Retry.decorateSupplier(retry, c);
```

### 5.3 API de B (porta 18080)

`POST /pagamentos` com `{"idPagamento":"...","valorCentavos":1000}` e o cabeçalho `X-Id-Pagamento` com o mesmo valor. A admissão registra a recusa pelo cabeçalho, sem ler o corpo. B envia o mesmo `idPagamento` a C. Ele só serve para reconciliar: B não o usa para eliminar repetições.

| Situação | HTTP | Corpo | Estado gravado |
|---|---|---|---|
| C cobrou | 200 | `{"situacao":"AUTORIZADO"}` | `AUTORIZADO` |
| Admissão recusou | 429 + `Retry-After: 1` | `{"codigo":"SOBRECARGA","cobrado":false}` | nada |
| Bulkhead cheio | 503 + `Retry-After: 1` | `{"codigo":"BULKHEAD_CHEIO","cobrado":false}` | `NAO_COBRADO` |
| Circuito aberto | 503 + `Retry-After: 5` | `{"codigo":"CIRCUITO_ABERTO","cobrado":false}` | `NAO_COBRADO` |
| C falhou, sem mais tentativas | 502 | `{"codigo":"FALHA_EXTERNA","cobrado":false}` | `NAO_COBRADO` |
| Não conectou em C | 502 | `{"codigo":"C_INACESSIVEL","cobrado":false}` | `NAO_COBRADO` |
| Sem resposta de C | 202 | `{"situacao":"DESCONHECIDO"}` | `DESCONHECIDO` |

Com retry, vale o resultado da última tentativa. Se a última for barrada pelo bulkhead ou pelo circuito, `cobrado:false` continua verdadeiro, porque só se repete após falha sem cobrança.

`GET /pagamentos/{id}`: passa pela admissão, lê o banco, **não** chama C. 200 com o estado, ou 404. Serve à afirmação AF7.

### 5.4 Banco

```sql
CREATE TABLE pagamento (
  id_pagamento   varchar(80) PRIMARY KEY,
  valor_centavos bigint      NOT NULL CHECK (valor_centavos > 0),
  estado         varchar(16) NOT NULL
    CHECK (estado IN ('RECEBIDO','AUTORIZADO','NAO_COBRADO','DESCONHECIDO')),
  codigo         varchar(24),
  tentativas     smallint    NOT NULL DEFAULT 0,
  recebido_ns    bigint      NOT NULL,
  finalizado_ns  bigint
);
```
Um `INSERT` na chegada e um `UPDATE` no fim, cada um em sua transação. A linha `consulta-fixa` (estado `AUTORIZADO`) é recriada a cada zeragem; é ela que as consultas leem.

### 5.5 Admin de B (porta 18082)

| Rota | Corpo ou resposta |
|---|---|
| `GET /saude` | 200 `{"pronto":true}` |
| `GET /config` | parâmetros **efetivos** e profiles ativos, lidos dos objetos em uso |
| `POST /zerar` | 409 se houver requisição em andamento; senão faz REQ-B08 |
| `GET /estado` | `{"emAndamento":0,"threadsOcupadas":0,"filaTomcat":0,"admissaoEmUso":0,"admissaoEsperando":0,"bulkheadEmUso":0,"circuito":"FECHADO","chamadasNaJanela":0,"poolHttpEmUso":0,"poolHttpEsperando":0,"poolBancoEmUso":0,"poolBancoEsperando":0,"linhasNoBanco":1,"registros":0}` |
| `GET /exportar/requisicoes`, `/exportar/amostras`, `/exportar/banco` | CSV (7.4) |

- **REQ-B08** Zerar B: (1) **criar de novo** os objetos de admissão, bulkhead, circuit breaker e retry, em vez de chamar `reset()`; (2) `TRUNCATE pagamento` e recriar `consulta-fixa`; (3) limpar registros e amostras; (4) fechar as conexões ociosas para C; (5) `System.gc()`. Não há estado de técnica fora desses objetos.
- **REQ-B09** B amostra o próprio estado a cada 100 ms em uma thread dedicada. Threads ocupadas e fila vêm do executor do conector (`getProtocolHandler().getExecutor()`), que é um `org.apache.tomcat.util.threads.ThreadPoolExecutor`; o cast para a classe de `java.util.concurrent` falha.

---

## 6. Sistema A: k6 com lista de chegadas

Duas partes: o orquestrador (Python) gera a lista e converte a saída; o k6 só espera, envia e anota.

- **REQ-A01** **Lista.** Antes do teste, o orquestrador grava `chegadas.json`: lista ordenada de `[ms desde o instante 0, tipo]`, com 3 casas; `tipo` 0 = pagamento, 1 = consulta; o aquecimento tem ms negativo. Chegadas de Poisson, independentes das respostas (modelo aberto): intervalos de `-ln(1-U)/taxa`, com U de `random.Random(semente).random()`, cuja sequência o Python mantém entre versões. Uma só sequência de U por fluxo; em cada trecho (aquecimento e fases) o relógio do sorteio recomeça no início do trecho, e a chegada que passar do fim é descartada.
- **REQ-A02** **Envio.** Executor `shared-iterations`: cada usuário virtual pega o próximo item da lista, espera o instante e envia. O modelo continua aberto enquanto houver usuário livre; VAL02 prova isso em cada teste. Usuários virtuais = `teto(vus_por_envio_s × maior taxa total de envios/s) + vus_folga`; no aquecimento da JVM, `jvm_vus`.
- **REQ-A03** Consultas: fluxo independente, com semente própria, a 20/s constantes, do aquecimento ao fim da carga.
- **REQ-A04** A não repete. Desiste 5 s depois do instante **planejado**. HTTP/1.1; conexões reaproveitadas por usuário virtual. Não enviar cabeçalho `Idempotency-Key`: ele autoriza o cliente HTTP do k6 a repetir POST sozinho.
- **REQ-A05** `idPagamento` = `<idTeste>-t<tentativa>-<posição na lista, 6 dígitos>`, com o `idTeste` na forma de REQ-G04.
- **REQ-A06** **Saída.** Uma linha por envio: `seq,tipo,planejado_ms,enviado_ms,recebido_ms,http,error_code,codigo,cobrado`. O orquestrador a converte em `a_pagamentos` e `a_consultas` (7.4). `resultado`: `RESPOSTA` se `http` > 0; `DESISTIU` se `http` = 0 e (`error_code` = 1050 ou `recebido − planejado` ≥ 5 s); senão, `ERRO_CONEXAO`. `fase` sai do instante planejado.
- **REQ-A07** **Chamada:** `k6 run --no-usage-report --quiet --log-output=none --log-format raw --console-output <arquivo> gerador.js`. Variáveis de ambiente: `CHEGADAS`, `T0_MS`, `DESISTENCIA_MS`, `VUS`, `PREFIXO`, `URL_PAGAMENTO`, `URL_CONSULTA`. O k6 não lê o `config.yml`. Contêiner com o usuário do autor; sem isso, o arquivo não é gravado.
- **REQ-A08** **Relógio.** Todo `*_ns` é o relógio monotônico do Linux: `System.nanoTime()` em Java e `time.monotonic_ns()` em Python leem o mesmo relógio na mesma máquina (conferido entre processos; entre contêineres, a fase 1 confere). O k6 só tem relógio **de parede**, inclusive em `currentTestRunDuration` (lido no código-fonte). O alinhamento é este:
  1. deslocamento = `time.time_ns() − time.monotonic_ns()`, lido uma vez por segundo durante todo o teste e guardado em `recursos`;
  2. `T0_MS` = (`t0Ns` + deslocamento lido naquela hora) ÷ 10⁶;
  3. depois do teste, `x_ns` = `x_ms` · 10⁶ − mediana dos deslocamentos;
  4. **prova por teste (VAL11):** o deslocamento variou no máximo 50 ms; e o desalinhamento medido entre A e B é de no máximo 50 ms. No aquecimento, só com pagamentos que tiveram resposta: `desalinhamento = (min(entrada em B − enviado) − min(recebido − saída de B)) ÷ 2`.

  Medido no protótipo, contra um servidor Java: 0,5 ms. A correção lenta do relógio pelo sistema (*slew*) não o altera, porque age igual nos dois relógios; só um salto altera, e VAL11 o pega.
- **REQ-A09** **Validação do gerador, uma vez, na fase 2**, em `docs/gerador.md`: contagem por trecho a ±3 desvios de Poisson; média e coeficiente de variação dos intervalos (esperado 1) a ±5%; 566 pagamentos/s por 60 s com p99 de atraso ≤ 50 ms; latência vista pelo k6 contra `fim − chegada` em C, com diferença mediana ≤ 5 ms.

Script `gerador/gerador.js`. Este esqueleto rodou no k6 2.4.0:
```javascript
import http from 'k6/http';
import exec from 'k6/execution';
import { sleep } from 'k6';
import { SharedArray } from 'k6/data';

const LISTA = new SharedArray('chegadas', () => JSON.parse(open(__ENV.CHEGADAS))); // [ms desde o instante 0, tipo]
const T0 = Number(__ENV.T0_MS);              // instante 0, relógio de parede, em ms
const DESISTE = Number(__ENV.DESISTENCIA_MS);

export const options = {
  systemTags: [],
  scenarios: { carga: {
    executor: 'shared-iterations',
    vus: Math.min(Number(__ENV.VUS), LISTA.length),
    iterations: LISTA.length,
    maxDuration: '20m', gracefulStop: '10s',
  } },
};

export default function () {
  const seq = exec.scenario.iterationInTest;
  const [ms, tipo] = LISTA[seq];
  const planejado = T0 + ms;
  const falta = planejado - Date.now();
  if (falta > 0) sleep(falta / 1000);

  const enviado = Date.now();
  const opcoes = { timeout: Math.max(1, planejado + DESISTE - enviado) };
  let r;
  if (tipo === 0) {
    const id = `${__ENV.PREFIXO}-${String(seq).padStart(6, '0')}`;
    opcoes.headers = { 'Content-Type': 'application/json', 'X-Id-Pagamento': id };
    r = http.post(__ENV.URL_PAGAMENTO, JSON.stringify({ idPagamento: id, valorCentavos: 1000 }), opcoes);
  } else {
    r = http.get(__ENV.URL_CONSULTA, opcoes);
  }
  const recebido = Date.now();

  let codigo = '', cobrado = '';
  if (tipo === 0 && r.status !== 200 && r.body) {
    try { const c = r.json(); codigo = c.codigo || ''; if (c.cobrado === false) cobrado = 'false'; } catch (e) { codigo = 'ILEGIVEL'; }
  }
  console.log(`${seq},${tipo},${planejado.toFixed(3)},${enviado},${recebido},${r.status},${r.error_code},${codigo},${cobrado}`);
}
```

---

## 7. Cenários e dados

### 7.1 Cenários da matriz

Todos começam com 30 s de aquecimento a 0,8x, com C saudável. O instante 0 é o início da falha e da medição.

| ID | Origem | Carga | Estado de C | Coorte | Carga total após 0 |
|---|---|---|---|---|---|
| **S0** | nenhuma | 0,8x | saudável | 0-120 s | 120 s |
| **SA1** | A: excesso sustentado | 1,5x | saudável | 0-120 s | 120 s |
| **SA2** | A: pico | 1,5x por 30 s; 0,8x por 120 s | saudável | 0-150 s | 150 s |
| **SC1** | C: lento, com perda de capacidade | 0,8x | `servico`, 500 ms por 120 s; depois saudável | 0-120 s | 240 s |
| **SC2** | C: lento, sem perda de capacidade | 0,8x | `rede`, +600 ms | 0-120 s | 120 s |
| **SC3** | C: falha parcial baixa | 0,8x | 10% de erro | 0-120 s | 120 s |
| **SC4** | C: falha parcial alta | 0,8x | 40% de erro | 0-120 s | 120 s |

Em SA2, o tempo de recuperação conta a partir de 30 s; em SC1, a partir de 120 s. A volta de SC1 não entra em y nem em r.

### 7.2 Complementares

Uma vez por bateria: 4 repetições no total. Usam a mesma semente de chegadas do cenário da rodada daquela noite, para parear com ela.

| Grupo | Combinações | Cenários | Testes por bateria |
|---|---|---|---|
| Calibração da admissão | `adm@60`, `adm@60+blk`, `adm@80`, `adm@80+blk` | SC1 | 4 |
| Limiar do circuit breaker | `cb@50`, `adm+cb@50`, `blk+cb@50`, `cb@50+rt`, `adm+blk+cb@50+rt` | SC4 | 5 |
| Curva de carga | `base`, conjunto | 0,5x; 0,9x; 1,1x; 1,25x; 2,0x (IDs L050, L090, L110, L125, L200), 120 s, C saudável | 10 |

Os pontos 0,8x e 1,5x da curva vêm de S0 e SA1. O ponto 1,0x fica fora: é a fronteira da estabilidade, e o valor ali seria ruído.

### 7.3 Contas dos parâmetros (x = 283)

| Conta | Valor | Leitura |
|---|---|---|
| SA1 | 425/s contra 283/s | fila de B cresce 142/s; passa de 1 s de espera em ~2 s; atinge 8.192 conexões em ~55 s |
| Teto de y em SA1 | 1 ÷ 1,5 = 0,67 | o melhor possível |
| SC1, capacidade de C | 30 ÷ 0,5 = 60/s; teto de y = 60 ÷ 226 = 0,27 | |
| SC1, demanda por threads na `base` | 226 × 1 s (timeout) = 226 contra 200 | razão 1,13: pool cheio, sem ficar na fronteira |
| Faixa aceita para x | 1,05 ≤ 0,8x·T/k ≤ 1,16 → **262,5 ≤ x ≤ 290** | abaixo, H0 vira teste de fronteira; acima, x passa do teto físico (286) além do erro de medida, e SC2 começa a encher o pool |
| SC2, `base` | 226 × 0,71 = 161 threads das 200 | cabe, com ~3 desvios-padrão de folga |
| SC2, limite 40 | 40 ÷ 0,705 = 57/s; y ≈ 0,25 | prejuízo previsto |
| Limite N em SC1 | precisa de N < 60/s · 1 s = 60. Com 40: 40 ÷ 60 = 0,67 s | longe do ponto crítico |
| Limite N em SC2 | para servir, N ≥ 226 · 0,705 ≈ 160 | **nenhum limite fixo serve em SC1 e em SC2**. Na simulação, `blk@160` dá 0,94 em SC2 e 0,002 em SC1. A perda em SC2 não vem de termos escolhido 40. É raciocínio, não medida |
| SC3 com retry | 1,11 chamada por pagamento → 0,89x | C aguenta |
| SC4 com retry | 1,56 → 1,25x | o retry satura C |
| Circuit breaker em SC3 | 10% contra 30% | não abre |
| Circuit breaker em SC4 | 40% contra 30% (matriz) e contra 50% (sensibilidade) | 10 pontos de cada lado |

O SLO é 1 s, igual a T. Passado o SLO, a resposta não serve mais; esperar C por mais tempo que isso não rende sucesso.

A admissão usa 40, e não 60 como no protótipo antigo. Com 60, o limite cai exatamente no ponto crítico de SC1 e um desvio de 10% em C mudaria y de 0,16 a zero. Usar o mesmo número nas duas técnicas faz a diferença entre elas vir de **onde** atuam.

### 7.4 Arquivos de um teste

CSV com cabeçalho, vírgula, ponto decimal, UTF-8, compactado (`.csv.gz`).

| Arquivo | Colunas |
|---|---|
| `a_pagamentos` | `id_pagamento,fase,planejado_ns,enviado_ns,recebido_ns,http,codigo,cobrado,resultado` |
| `a_consultas` | `seq,fase,planejado_ns,enviado_ns,recebido_ns,http,resultado` |
| `b_requisicoes` | `id_pagamento,tipo,entrada_thread_ns,admitido_ns,saida_ns,http,codigo,tentativas,tempo_c_us` (`tipo`: `PAGAMENTO` ou `CONSULTA`; `tempo_c_us`: soma das chamadas a C) |
| `b_amostras` | `t_ns` e os campos de `GET /estado` de B |
| `b_banco` | colunas da tabela `pagamento` |
| `c_chamadas` | `seq,id_pagamento,chegada_ns,inicio_ns,fim_ns,falhou,cobrou,drenagem` |
| `c_amostras` | `t_ns,em_atendimento,na_fila,aguardando_rede` |
| `recursos` | `t_ns,processo,cpu_pct_da_cota,memoria_mb,deslocamento_ns` (1 amostra/s, lida dos cgroups; a última coluna é a de REQ-A08) |

`resultado` segue REQ-A06. Em `c_chamadas`, `fim_ns` é o fim do **atendimento** (vaga liberada), sem o atraso de `rede`; o tempo de VAL06 é `fim_ns − inicio_ns`. Campo ausente fica vazio. O arquivo bruto do k6 e a lista de chegadas não são guardados: a semente refaz a lista.

`manifesto.json`:
```json
{"idTeste":"r1.adm_blk.SC1","tentativa":1,"bateria":1,"rodada":1,"ordem":44,
 "combinacao":"adm+blk","cenario":"SC1","profiles":["admissao","bulkhead"],
 "xReqS":283,"sementes":{"pagamentos":0,"consultas":0,"tempoC":0,"falhaC":0},
 "configB":{},"agendaC":{},"fases":[],
 "t0Ns":0,"relogioParede":"2027-01-05T23:10:00-03:00",
 "commit":"","hashConfiguracao":"","imagens":{"gateway":"","adquirente":"","gerador":"","postgres":""},
 "reiniciouB":true,"posicaoNaCombinacao":1,"testeAnterior":"r1.base.S0",
 "relogio":{"deslocamentoNs":0,"amplitudeMs":0,"desalinhamentoMs":0},
 "duracaoS":{"zeragem":0,"reinicio":0,"carga":0,"drenagem":0,"exportacao":0},
 "validade":{"valido":true,"criterios":{"VAL01":{"ok":true,"valor":0}}}}
```

---

## 8. Execução

### 8.1 Quantidades e tempo

| Etapa de um teste | Segundos |
|---|---|
| Zerar, conferir e partir o k6 | 5 |
| Aquecimento | 30 |
| Janela (e volta, em SC1) | 120; SA2 150; SC1 240 |
| Espera até A desistir de tudo | 6 |
| Drenagem acelerada | 12 |
| Exportar, validar e gravar | 7 |
| **Total** | **180; SA2 210; SC1 300** |
| Reinício de B por combinação: subir (25) + aquecer a JVM (45) + conferir (5) | **75** |

| Por bateria | Testes | Reinícios | Horas |
|---|---|---|---|
| Conferência inicial | 2 | 2 | 0,16 |
| Rodada n completa | 112 | 16 | 6,60 |
| 1/4 da rodada 5 (4 combinações × 7 cenários) | 28 | 4 | 1,65 |
| Complementares, uma repetição | 19 | 11 | 1,31 |
| Referência final e backup | 1 | 1 | 0,12 |
| **Total planejado** | **159** + 3 | **31** + 3 | **9,85** |

Campanha: 636 testes e 39,4 h, em 4 baterias iguais. Com a preparação, ~41 h. Limite de 12 h por noite: sobram ~2,1 h, o bastante para refazer ~28 testes, ou para ~48 s a mais por teste. **Os tempos de subida, drenagem e exportação são estimativas; a preparação mede e projeta os reais.**

### 8.2 Passos de um teste

`PENDENTE → ZERANDO → AQUECENDO → MEDINDO → DRENANDO → EXPORTANDO → VALIDANDO → CONCLUIDO (válido ou inválido)`

1. Se a combinação mudou, ou se é refação: recriar o contêiner de B com os profiles e parâmetros. Aquecer a JVM: C em modo de drenagem, 800 pagamentos/s por 45 s, registros descartados. Conferir `GET /config` contra o esperado.
2. `POST /zerar` em B e C. `GET /estado` dos dois tem de mostrar tudo em zero, circuito `FECHADO` e uma linha no banco.
3. Escolher `t0Ns` = agora + 35 s. Enviar a agenda a C. Gravar a lista e iniciar o k6, que tem 5 s para subir (medido: até 1,7 s com 3.600 usuários virtuais, fora de contêiner). O k6 termina sozinho.
4. Esperar o fim da carga mais 6 s. Neste ponto A já desistiu de tudo.
5. `POST /drenar` em C. Esperar B e C zerarem, e o Linux entregar a B as conexões que ainda estiverem presas nele. Quando B chega ao teto de 8.192 conexões, o excesso espera no sistema operacional, onde `GET /estado` não o vê: são os soquetes para a porta 18080 em `SYN-SENT` ou `FIN-WAIT-1`. O limite é um só, o de VAL07.
6. Exportar, validar (8.6), gravar o manifesto, marcar como concluído (8.5).

- **REQ-E01** **Por que acelerar a drenagem não altera resultado.** Ela só começa quando todo resultado de A já está decidido. Toda chamada que chega a C é atendida até o fim, e a agenda continua valendo. Sem repetição, a contagem de cobranças é a mesma que haveria esperando minutos. Em SC4 com `rt` pode haver pequena diferença: uma falha que passaria de 1 s volta em 1 ms, e B ainda repete. Declarar no texto. As chamadas com `drenagem=1` entram em r e **não** entram em pressão, amplificação, latência nem nos critérios VAL05 e VAL06.

### 8.3 Por que não reiniciar B entre cenários

O que um teste poderia deixar para o seguinte, e como se trata:

| Resíduo | Tratamento | Verificação |
|---|---|---|
| Estado das técnicas | objetos recriados (REQ-B08) | `GET /estado` em zero (VAL04) |
| Requisições e filas | só se zera com nada em andamento | 409 em `/zerar`; VAL04 |
| Linhas no banco | `TRUNCATE` | `linhasNoBanco` = 1 |
| Conexões abertas | conexões ociosas fechadas | `poolHttpEmUso` = 0 |
| Memória | coleta de lixo na zeragem | memória registrada |
| Código já compilado pela JVM | é **desejado**: por isso há o aquecimento de 45 s antes do primeiro cenário | VAL03 |

Prova final, por teste: nos últimos 15 s do aquecimento, com C saudável e 0,8x, pelo menos 98% dos pagamentos têm de dar certo no prazo (VAL03). Um resíduo que atrapalhasse apareceria ali, **antes** da falha. A análise ainda verifica o efeito da posição e do cenário anterior (REQ-N09).

### 8.4 Planejador

- **REQ-G01** Determinístico: mesma semente, mesmo plano, em qualquer versão do Python. Não usar `random` para embaralhar. Embaralhar é ordenar pela chave `SHA-256("<semente>|<rótulo>|<item>")` em hexadecimal. Semente: `20261228`.

**Grupos.** As 16 combinações formam 4 grupos de 4. Com a, b, c, r = 1 se a técnica está ligada: `grupo = 2·(a⊕b⊕r) + (b⊕c⊕r)`. Em cada grupo, cada técnica está ligada em exatamente 2 das 4 combinações.

| Grupo | Combinações |
|---|---|
| 0 | `base`, `adm+blk+cb`, `blk+rt`, `adm+cb+rt` |
| 1 | `adm+blk`, `cb`, `adm+rt`, `blk+cb+rt` |
| 2 | `adm`, `blk+cb`, `adm+blk+rt`, `cb+rt` |
| 3 | `blk`, `adm+cb`, `rt`, `adm+blk+cb+rt` |

**Algoritmo**
```
ordena(rot, itens) = itens ordenados por sha256(f"{semente}|{rot}|{item}")
W = [[0,1,3,2],[1,2,0,3],[2,3,1,0],[3,0,2,1]]
linhas = ordena("linhas", [0,1,2,3]);  r5 = ordena("r5", [0,1,2,3])
para b em 1..4:
  para g em W[linhas[b-1]]:                      # rodada b, em quatro quartos
    para c em ordena(f"r{b}|g{g}", grupo[g]):
      para s em ordena(f"r{b}|{c}", 7 cenários): teste f"r{b}.{c}.{s}"
  para c em ordena("r5", grupo[r5[b-1]]):        # 1/4 da rodada 5
      para s em ordena(f"r5|{c}", 7 cenários):   teste f"r5.{c}.{s}"
  para c em ordena(f"k{b}", 11 combinações complementares):
      para s em ordena(f"k{b}|{c}", cenários de c): teste f"k{b}.{c}.{s}"
```
A lista de itens entra na ordem S0, SA1, SA2, SC1, SC2, SC3, SC4. As complementares chamam-se `adm@60`, `adm@60+blk`, `adm@80`, `adm@80+blk`, `cb@50`, `adm+cb@50`, `blk+cb@50`, `cb@50+rt`, `adm+blk+cb@50+rt`, `base@curva` e `adm+blk+cb+rt@curva`. O primeiro teste de cada combinação leva `reinicia=1`.

**Por que a noite e a ordem não favorecem uma técnica**
- Toda rodada de 1 a 4 cabe em uma noite. A comparação entre combinações é feita dentro dela.
- Nas rodadas 1 a 4, cada combinação ocupa **cada quarto da noite exatamente uma vez**. Cada grupo segue cada outro grupo exatamente uma vez.
- Em cada quarto, cada técnica está ligada em metade das combinações.
- Na rodada 5, cada noite recebe um grupo, também equilibrado por técnica. O único par confundido com a noite é `adm`×`cb`, e só nesta rodada. A análise repete a classificação sem ela (REQ-N05).
- Conferido: a posição média dos testes com e sem cada técnica difere em menos de 2 posições, em 636.
- As complementares ficam no fim da noite, de propósito: intercalá-las quebraria a rodada inteira por noite. O horário fica confundido com o parâmetro nesses testes. As diferenças previstas (0,2 a 0,7) são muito maiores que qualquer efeito de hora plausível, e a referência final confere a máquina.

- **REQ-G02** `plano.csv`: cabeçalho `ordem,bateria,rodada,combinacao,cenario,reinicia`. Complementares têm `rodada=0`.
- **REQ-G03** Valor de referência: o corpo do arquivo (sem cabeçalho, linhas terminadas em `\n`) tem SHA-256
  `6656447cbf7250ff8dcedcfa5ccfd1225c9d769082411406d02bb2f8b18b84a4`. As três primeiras linhas são `1,1,1,adm+cb+rt,SC3,1`, `2,1,1,adm+cb+rt,SC1,0` e `3,1,1,adm+cb+rt,S0,0`.
- **REQ-G04** Em nomes de pasta, `+` vira `_` e `@` some: `r1.adm_blk.SC1`, `k1.adm60_blk.SC1`.
- **REQ-G05** Semente de um teste = primeiros 8 bytes de `SHA-256("<semente>|<fluxo>|<n>|<cenário>")`. `fluxo` ∈ {`pagamentos`, `consultas`, `tempoC`, `falhaC`}. Em `pagamentos` e `consultas`, inteiro **sem sinal** (o `random.Random` do Python ignora o sinal); em `tempoC` e `falhaC`, **com sinal** (Java). A semente não depende da combinação nem da tentativa. Sem cenário (`prep-x1`, `jvm`, `gerador`), usar `-` no lugar dele.

| Uso | n | idTeste |
|---|---|---|
| Matriz | rodada | `r1.adm_blk.SC1` |
| Complementares | bateria | `k1.adm60_blk.SC1` |
| Referência da noite | `ref`, sempre igual | `ref-b1-ini.base.S0`, `ref-b1-ini.blk.SA1`, `ref-b1-fim.blk.SA1` |
| Preparação, ensaio dos cenários e queda | `prep1` | `prep.base.SC1`, `prep-queda.base.S0` |
| Preparação, três medidas (capacidade e variação) | `prep1` a `prep3` | `prep-x1`, `prep-v1.blk.SA1` |
| `./exp ensaio` | `ensaio` | `ensaio.base.S0` |
| Aquecimento da JVM; teste do gerador | `jvm`; `gerador` | registros descartados |

### 8.5 Gravação, pausa e retomada

```
campanha/<nome>/
  plano.csv  calibracao.json  liberacao.json  diario.jsonl
  em_andamento/<idTeste>-<tentativa>/
  testes/<idTeste>/tentativa-<k>/{*.csv.gz, manifesto.json, CONCLUIDO.json}
  interrompidos/  preparacao/  preparacao-anterior/  conferencias/  relatorios/
```

- **REQ-E02** **O estado vem do disco, nunca da memória.** Um teste só conta se existir `tentativa-k/CONCLUIDO.json` e os SHA-256 listados nele conferirem.
- **REQ-E03** Ordem de gravação: escrever em `em_andamento/`; `fsync` de cada arquivo; escrever `CONCLUIDO.json`; `fsync` dele e da pasta; `rename` para `testes/`; `fsync` da pasta de destino. Erro de escrita para a bateria com mensagem clara; o teste conta como interrompido, não como inválido.
- **REQ-E04** Ao começar, tudo que estiver em `em_andamento/` vai para `interrompidos/`. Interrupção não conta como tentativa. Contêineres antigos são removidos; B é recriado.
- **REQ-E05** `./exp bateria N` serve para começar e para continuar. Se já terminou, diz isso e não faz nada.
- **REQ-E06** Estados do teste: `PENDENTE` (sem tentativa), `VALIDO`, `REFAZER` (1 ou 2 tentativas inválidas), `FALHOU` (3 inválidas).
- **REQ-E07** **Refações** vêm depois de todos os testes planejados da bateria, na ordem do plano, com B recriado. No máximo 2 por teste. Toda tentativa fica guardada.
- **REQ-E08** **Regra do limite.** Antes de cada teste: se `decorrido + previsto(teste) + 480 s > limite`, a bateria para. `previsto` é a maior duração já observada naquele cenário na campanha, **só entre testes válidos**, ou a da preparação; soma o reinício quando houver. Os 480 s são a referência final e o backup. Não se pula para um teste mais curto: isso mudaria a ordem. Limite padrão 12 h; contado por chamada do comando.
- **REQ-E09** **Bateria extra** (`./exp bateria extra`): roda, na ordem do plano, tudo que estiver `PENDENTE` ou `REFAZER` nas quatro baterias. Só depois que as quatro tiverem sido chamadas.
- **REQ-E10** Pausar: `./exp pausar`, ou Ctrl+C uma vez, termina o teste atual e para. Ctrl+C duas vezes aborta o teste, que será refeito.
- **REQ-E11** Trava de instância única (`flock` em arquivo).
- **REQ-E12** Backup ao fim ou à parada: copia o que falta para `backup.destino` (pasta do Windows), confere os SHA-256 e registra. Falha de backup avisa em destaque e não apaga nada.
- **REQ-E13** Três testes inválidos seguidos param a bateria, com o motivo. A contagem recomeça a cada chamada.

Conferido em protótipo: 40 quedas forçadas (`kill -9`) durante uma bateria de 159 testes terminaram com 159 testes válidos, nenhum perdido e nenhum duplicado.

### 8.6 Validade de um teste

O critério **nunca** olha y nem r. Um teste não é refeito porque o resultado pareceu estranho.

| ID | Critério para ser válido |
|---|---|
| VAL01 | Todos os envios planejados foram feitos e têm registro |
| VAL02 | Atraso de envio (enviado − planejado) na coorte: p99 ≤ 50 ms e máximo ≤ 1 s |
| VAL03 | Últimos 15 s do aquecimento: ≥ 98% de sucesso no prazo |
| VAL04 | Estado inicial todo zerado, com `drenando=false`; `GET /config` igual ao esperado |
| VAL05 | Taxa de erro em C a no máximo `max(0,02; 3·√(p(1−p)/n))` da nominal, em cada trecho com ≥ 100 chamadas. Só `drenagem=0`; o trecho é o do instante em que o atendimento **começou** |
| VAL06 | Tempo médio de atendimento em C a no máximo `max(3%; 3·0,2/√n)` do nominal, com a mesma seleção de VAL05 |
| VAL07 | Drenagem ≤ 120 s |
| VAL08 | Do aquecimento ao fim da carga (sem a drenagem): ninguém esperou por conexão do pool HTTP; espera pelo pool do banco em ≤ 1% das amostras |
| VAL09 | `C_INACESSIVEL` em ≤ 0,1% das chamadas a C. O número vai ao relatório |
| VAL10 | Reconciliação fecha: categorias somam 100%; todo pagamento em C existe em B; todo em B existe em A; banco igual ao registro de B; nenhum `RECEBIDO` sobrando |
| VAL11 | Relógio: as duas provas de REQ-A08; nenhuma lacuna acima de 2 s nas amostras de recursos |
| VAL12 | Nenhum contêiner reiniciou nem estourou memória; sem lacuna acima de 600 ms nas amostras de C |
| VAL13 | CPU média na janela < 85% da cota no gerador e em C |
| VAL14 | Instrumentação (Little): L amostrado (média de `threadsOcupadas`) e L dos registros (Σ do tempo em thread dentro da janela ÷ duração) diferem em no máximo o maior entre 5% e 2 threads |

**O colapso não invalida.** SA1 e SC1 na `base`, com filas enormes no fim da carga, são testes **válidos**. VAL05, VAL06, VAL08 e VAL09 foram escritos para não reprovar só quem colapsa.

CPU de B acima de 85% não invalida; vira **alerta** no relatório, porque pode ser efeito da combinação.

- **REQ-M04** **Invariantes:** duplicidade = 0 e falso "não cobrado" = 0. Violação não é teste inválido: é **defeito de código**. A bateria para e não continua até a correção.
- **REQ-E14** O relatório mostra os inválidos por combinação **e** cenário. Dois na mesma célula geram aviso: descartar pode estar enviesando. A análise lista todos os `FALHOU`.

---

## 9. Métricas e análise

### 9.1 Categorias em A

Exclusivas; somam 100% das ofertadas. Latência = `recebido_ns − planejado_ns`.

| Categoria | Regra |
|---|---|
| `SUCESSO` | 200 em até 1 s |
| `SUCESSO_TARDIO` | 200 acima de 1 s |
| `RECUSA_ADMISSAO` | 429 |
| `RECUSA_BULKHEAD`, `RECUSA_CIRCUITO` | 503, pelo `codigo` |
| `FALHA_INFORMADA` | 502 |
| `DESCONHECIDO` | 202 |
| `SEM_RESPOSTA` | desistência em 5 s, erro de conexão, 500 ou qualquer outra |

### 9.2 Definições

| Métrica | Definição |
|---|---|
| **y** (principal) | `SUCESSO` ÷ ofertadas, na coorte |
| Vazão útil | `SUCESSO` ÷ duração da coorte (req/s) |
| **r** (secundária) | pagamentos da coorte com ao menos uma cobrança em C e sem 200 recebido por A ÷ ofertadas |
| Latência | p50, p95 e p99 dos sucessos (200), no prazo ou não |
| Pressão sobre C | chamadas que chegaram a C na janela ÷ (x · duração) |
| Amplificação | chamadas a C ÷ pagamentos distintos com ao menos uma, na janela |
| Consultas no prazo | consultas 200 em até 1 s ÷ consultas ofertadas |
| Pool cheio | fração das amostras da janela com `threadsOcupadas` ≥ 190 |
| W[c] | média de `tempo_c_us` por pagamento que chamou C |
| Tempo de recuperação | grupos de 5 s contados do fim da falha; início do primeiro de 3 grupos seguidos com ≥ 95% de sucesso no prazo. Se não ocorrer: "não voltou em 120 s" (censurado, nunca vira número) |
| Duplicidade (invariante) | pagamentos com mais de uma cobrança em C |
| Falso "não cobrado" (invariante) | A recebeu `cobrado:false`, e há cobrança em C |

- **REQ-M01** Toda métrica de pagamento usa a coorte por instante **planejado**, mesmo que o pagamento termine depois.
- **REQ-M02** Consultas no prazo é medida secundária e não entra na classificação dos pares.

### 9.3 Margem de relevância δ

- **REQ-N01** δ = maior valor entre **0,05** e a maior amplitude (máximo − mínimo) de y nos grupos repetidos da preparação, arredondada para cima em 0,01. Fica travado na liberação. δ acima de 0,08 é sinal de máquina instável e aparece em destaque no relatório.

### 9.4 Efeito individual
Δᵢ = yᵢ − y₀ (y₀ = `base`, médias das repetições). **Ajuda** se Δᵢ > δ; **prejudica** se Δᵢ < −δ; **indiferente** nos demais casos.

### 9.5 Classificação dos pares

M = maior entre yᵢ e yⱼ; m = menor. Aplicar na ordem; vale a primeira regra verdadeira.

| # | Classe | Regra | Em palavras |
|---|---|---|---|
| 1 | **Complementares** | yᵢⱼ > max(M, y₀) + δ | juntas rendem mais que qualquer uma |
| 2 | **Conflito** | (algum Δ > δ **e** yᵢⱼ < M − δ) **ou** yᵢⱼ < m − δ | perdeu-se um ganho, ou o par é pior que as duas |
| 3 | **Prejuízo** | yᵢⱼ < y₀ − δ | uma prejudica e a outra não corrige |
| 4 | **Compensação** | algum Δ < −δ | uma prejudica sozinha, e a outra corrige |
| 5 | **Redundantes** | os dois Δ > δ **e** \|yᵢ − yⱼ\| ≤ δ | qualquer uma basta |
| 6 | **Dominância** | algum Δ > δ | o par vale o que vale a melhor; a outra nada acrescenta |
| 7 | **Neutras** | demais | nenhum efeito |

**Por que a regra 5 exige |yᵢ − yⱼ| ≤ δ.** Sem isso, um par em que uma vale 0,20 e a outra 0,90 seria chamado de "qualquer uma basta". O caso é real: em SC1, o circuit breaker sozinho deve ter Δ ≈ 0,04, colado em δ, e `blk+cb` mudaria de classe por ruído.

- **REQ-N02** Diferenças arredondadas a 6 casas antes de comparar, para o ponto flutuante não decidir empates.
- **REQ-N03** Reportar também o contraste I = yᵢⱼ − yᵢ − yⱼ + y₀, calculado por rodada (média, mínimo e máximo).

**Mapa previsto [SIM]**

| | adm+blk | adm+cb | adm+rt | blk+cb | blk+rt | cb+rt |
|---|---|---|---|---|---|---|
| S0 | neutras | neutras | neutras | neutras | neutras | neutras |
| SA1, SA2, SC1 | redundantes | dominância | dominância | dominância | dominância | neutras |
| SC2 | prejuízo | prejuízo | prejuízo | prejuízo | prejuízo | neutras |
| SC3 | neutras | neutras | dominância | neutras | dominância | dominância |
| SC4, limiar 30% | neutras | prejuízo | **complementares** | prejuízo | **complementares** | prejuízo |
| SC4, limiar 50% | neutras | neutras | **complementares** | neutras | **complementares** | prejuízo, causado pelo retry |

A linha de 50% usa só as rodadas 1 a 4, com `cb@50`, `adm+cb@50`, `blk+cb@50` e `cb@50+rt` no lugar das de 30%. Previsto **[SIM]**, nessa ordem: 0,60; 0,60; 0,60; 0,03. Os ~0,05 de y com o circuit breaker em SC4 vêm do início, antes de o circuito abrir (~7 s), e das tentativas do semiaberto: y cai se a janela for mais longa.

- **REQ-N14** Nenhum texto gerado pela análise diz que "o circuit breaker atrapalha" sem dizer "com limiar abaixo da taxa de erro".

### 9.6 Repetições, blocos e incerteza

- **REQ-N04** Mostrar os 5 pontos, a média, o mínimo e o máximo. **Sem teste de significância:** com 5 pares, o menor p bilateral de um teste de sinais é 0,0625. A decisão é por relevância (δ) e estabilidade.
- **REQ-N05** **Inconclusivo:** a classe muda ao retirar qualquer uma das rodadas. Mostrar a classe obtida com todas e as alternativas. A rodada 5 é a única dividida entre noites; quando for a retirada dela que muda a classe, dizer isso.
- **REQ-N06** Comparações sempre com as mesmas rodadas nos dois lados. Se um teste for `FALHOU`, sai a rodada inteira daquela comparação, e a tabela informa n. Com menos de 3 rodadas, não classificar.
- **REQ-N07** Efeito de noite: tabela de y dos testes de referência por noite. Diferença acima de δ entre noites é relatada como ameaça à validade.
- **REQ-N08** Complementares têm 4 repetições e se comparam com as rodadas 1 a 4, noite a noite.
- **REQ-N09** Diagnóstico: resíduo de y (valor − média daquela combinação e cenário) por quarto da noite, posição na combinação e cenário anterior. Vai para o apêndice.

**Contribuição no conjunto:** Cᵢ = y(conjunto) − y(conjunto sem i). Acima de δ, **acrescenta**; abaixo de −δ, **retira**; senão, **indiferente**. É aqui que aparece interação entre três técnicas, que o mapa de pares não mostra.

### 9.7 Regras das hipóteses
Confirmada se a condição vale na média **e** ao retirar qualquer rodada. Refutada se a condição contrária vale nos mesmos termos. Senão, inconclusiva.

| Hip. | Condição |
|---|---|
| H0 | pool cheio ≥ 0,90 em SA1 e SC1 (coorte), e ≤ 0,05 em S0 e SC2 |
| H1 | y(`base`, SA1) < 1 ÷ 1,5 − δ, e y(`base`, SC1) < 60 ÷ (0,8x) − δ |
| H2 | `adm+blk` = redundantes em SA1, SA2 e SC1 |
| H3 | consultas: `blk` ≥ 0,95 e `adm` < `blk` − 0,05, em SA1 e SC1. O valor de `cb` acompanha, sem entrar na regra |
| H4 | Δ < −δ para `adm` e `blk` em SC2 |
| H5 | em SC3, Δ(`rt`) > δ e \|Δ(`cb`)\| ≤ δ |
| H6 | em SC4, Δ(`rt`) < −δ, e `adm+rt` e `blk+rt` são complementares |
| H7 | em SC4, C(`cb`) < −δ com limiar 30%, **e** \|y(`adm+blk+cb@50+rt`) − y(`adm+blk+rt`)\| ≤ δ, nas rodadas 1 a 4 |
| H8 | r(`base`) − r(`adm`) e r(`base`) − r(`blk`) > 0,05, em SA1 e SC1 |
| H9 | em SC1: `base` volta em no máximo uma das rodadas consideradas; `adm` e `blk` voltam em ≤ 5 s; `cb` volta em ≤ 15 s (mediana) |
| H10 | y(`adm`) − y(`adm@60`) > δ, o mesmo para `@80`; e \|y(`adm@N+blk`) − y(`blk`)\| ≤ δ |
| H11 | nenhuma combinação serve nos 7 cenários |
| H12 | (a) o conjunto das que servem em SA1 = o das que servem em SC1; (b) nenhuma serve em SC1 e em SC2. Confirmada: (a) e (b). Refutada: (b) falha. Só (a) falha: confirmada em parte |

### 9.8 Recomendações

**Arrependimento** de uma combinação em um cenário = maior y do cenário − y da combinação. Uma combinação **serve** em um cenário se o arrependimento for ≤ δ.

- **REQ-N13** A recomendação segue estes passos:
  1. **Por situação.** Entre as que servem, escolher a de **menos técnicas**. Empate, nesta ordem: menor r; mais consultas no prazo; menor tempo de recuperação (não voltou = o pior; só em SA2 e SC1). Diferença de até 0,05 (ou 5 s) é empate. Persistindo, listar todas.
  2. **Por origem** (entrada: SA1, SA2; saída: SC1 a SC4). Só entram combinações que servem em S0. Escolher a que serve em **mais cenários** da origem. Empate: menos técnicas; depois o desempate do passo 1, pelo pior valor nos cenários em que serve. Se as empatadas servem em cenários diferentes, listar todas.
     - Se serve em todos: "recomendada para a origem".
     - Se não: "serve em n de N; **exceto** em X, onde perde Y". A exceção vai na mesma linha, sempre. Nunca escrever só o nome da combinação.
  3. **Origem desconhecida:** o passo 2, com os 7 cenários.
  4. Mostrar ao lado o maior arrependimento e o cenário em que ocorre, para a combinação escolhida e para a `base`.
  5. **Confiança:** alta se a escolha não muda ao retirar qualquer rodada. Senão, inconclusiva, com as alternativas.

Cobertura conta situações testadas. **Não é probabilidade:** SC2 pode ser rara ou comum na prática.

**Previsão [SIM]**, igual para x = 262,5, 283 e 290:

| SA1, SA2, SC1 | SC2 e S0 | SC3 | SC4 | Entrada | Saída | Desconhecida |
|---|---|---|---|---|---|---|
| `blk` | `base` | `rt` | `blk+rt` | `blk`, 2 de 2 | `blk+rt`, 3 de 4, exceto em SC2, onde perde 0,75 | `blk+rt`, 6 de 7, exceto em SC2 |

Em x = 262,5, SA2 empata `adm` e `blk`.

**A regra mudou, e isso se declara.** Até a versão 1.0-rc1, a escolha por origem era a de menor "maior arrependimento". Foi trocada pela cobertura em 28/12/2026: **antes de qualquer dado, mas depois de ver a simulação**. Nela, a regra antiga recomendaria `base`, sem proteção nenhuma, para falhas de saída, porque o arrependimento absoluto dá pouco peso ao colapso de SC1, em que o máximo possível é 0,27. Registrar em `docs/decisoes.md` e na monografia. O passo 4 mantém à vista o número da regra antiga.

**Tab. 5, molde** (preenchida pela análise; nunca à mão). Uma linha por situação: entrada, SA1 e SA2; saída, SC1 a SC4. Mais três: **entrada**, **saída** e **origem desconhecida**. Colunas:

`Origem | Situação | Recomendada | Serve em (n de N) | Exceção e perda | y (mín.-máx.) | y da base | Maior arrependimento (também da base) | r | Consultas | Recuperação | Evitar | Por quê (classe e contribuição) | Condição de calibração | Confiança`

"Evitar" = combinações abaixo da `base` por mais de δ. Em SC1, o texto da linha mostra também `cb`: com y quase igual ao da `base`, deve baixar r de 1,00 para 0,15, preservar as consultas e voltar em ~5 s **[SIM]**.

### 9.9 Figuras e tabelas

| Saída | Conteúdo | Afirmações |
|---|---|---|
| Fig. 0 | `base` em S0, SA1, SC1, SC2: threads ocupadas e fila no tempo; W[c] ao lado | AF11, AF12 |
| Fig. 1 | y × carga ofertada (0,5x a 2,0x), `base` e conjunto, com a linha do ideal e a faixa mínimo-máximo (em 1,1x a `base` varia muito) | AF1, AF13 |
| Fig. 2 | Distribuição das respostas: barras empilhadas, 16 combinações, um painel por cenário | AF1, AF2, AF4, AF6 |
| Fig. 3 | Mapa dos pares: 6 pares × 7 cenários, com classe e I. SC4 tem duas linhas de mesmo destaque: limiar 30% e limiar 50% | AF8, AF9, AF10, AF16 |
| Fig. 4 | SA2 e SC1 no tempo: sucesso por grupo de 5 s, `base`, `adm`, `blk`, `cb`, conjunto | AF14 |
| Fig. 5 | Contribuição de cada técnica no conjunto, por cenário | AF9 |
| Fig. 6 | r por combinação em SA1, SA2 e SC1 | AF5 |
| Tab. 1 | y: 16 × 7, média e amplitude | AF2, AF3, AF6, AF15 |
| Tab. 2 | Pressão sobre C e amplificação em SC3 e SC4 | AF10 |
| Tab. 3 | Sensibilidade: admissão 40/60/80, com e sem bulkhead; limiar 30/50 nas cinco combinações de 7.2 | AF13, AF15, AF16 |
| Tab. 4 | Consultas no prazo em SA1, SC1, SC2 | AF7 |
| Tab. 5 | Recomendações por origem | AF17, AF18 |
| Tab. 6 | Hipóteses: previsão, medido, veredito | todas; H11 e H12: AF17 |
| Apêndice | Validade, `FALHOU` por combinação e cenário, refações, efeito de noite e de ordem | — |

- **REQ-N10** Figuras em português, legíveis em preto e branco (hachuras e marcadores, não só cor), em PDF e PNG de 300 dpi. Cada uma acompanha o CSV dos números que mostra.
- **REQ-N11** `./exp analisar` refaz tudo a partir de `campanha/`. Rodar duas vezes gera CSVs idênticos.
- **REQ-N12** Antes de a campanha terminar, `analisar` se recusa a rodar. `--parcial` permite, marca toda saída como "PARCIAL" e registra o uso no diário. *Motivo:* não decidir nada olhando resultado pela metade. Depois da bateria 3 já há 3 rodadas completas, se o tempo acabar. Terminada = nenhum teste `PENDENTE` nem `REFAZER`. `FALHOU` não impede.

---

## 10. Configuração

`config.yml` completo. Só este arquivo guarda parâmetros do experimento; o código não os repete.

Exceção: critérios fixos das seções 8.6, 9 e 11 que não têm chave no `config.yml` (limites VAL, regras de métrica, tempos do `ensaio` e da preparação) ficam como constantes nomeadas em um só arquivo, `experimento/criterios.py`, cada uma com o número da seção. Também entram no hash, pelo commit.

```yaml
versao_spec: "1.0"
campanha: final
semente: 20261228
limites:
  bateria_horas: 12
  reserva_final_s: 480
  max_refacoes: 2
  invalidos_seguidos_para: 3
metrica:
  slo_ms: 1000
  delta_minimo: 0.05
  delta_alerta: 0.08
capacidade:
  x_nominal: 283
  x_min: 262.5
  x_max: 290
  arredondar: baixo
gerador:
  desistencia_ms: 5000
  consultas_por_s: 20
  vus_por_envio_s: 5.5
  vus_folga: 400
  jvm_vus: 1000
gateway:
  threads_max: 200
  max_connections: 8192
  accept_count: 100
  pool_http: 400
  pool_banco: 30
  timeout_conexao_ms: 250
  timeout_resposta_ms: 1000
  timeout_obter_conexao_ms: 250
  admissao: {limite: 40, fila: 20, espera_ms: 100}
  bulkhead: {limite: 40, espera_ms: 0}
  circuit_breaker: {janela_s: 10, minimo_chamadas: 20, limiar_pct: 30, aberto_s: 5, semiaberto_chamadas: 10}
  retry: {tentativas: 3, espera_ms: 100, multiplicador: 2.0, variacao: 0.5}
adquirente:
  vagas: 30
  media_ms: 105
  cv: 0.2
tempos_s:
  aquecimento: 30
  preparo_partida: 35
  espera_desistencia: 6
  drenagem_max: 120
  jvm_aquecimento: 45
  jvm_taxa: 800
previsao_s: {zeragem: 5, drenagem: 12, exportacao: 7, reinicio: 75}
cenarios:
  S0:  {fases: [[0, 120, 0.8]], coorte: [0, 120]}
  SA1: {fases: [[0, 120, 1.5]], coorte: [0, 120]}
  SA2: {fases: [[0, 30, 1.5], [30, 150, 0.8]], coorte: [0, 150], recuperacao_de: 30}
  SC1: {fases: [[0, 240, 0.8]], coorte: [0, 120], recuperacao_de: 120, c: {de: 0, ate: 120, media_ms: 500, rede_ms: 0, erro: 0.0}}
  SC2: {fases: [[0, 120, 0.8]], coorte: [0, 120], c: {de: 0, ate: 120, media_ms: 105, rede_ms: 600, erro: 0.0}}
  SC3: {fases: [[0, 120, 0.8]], coorte: [0, 120], c: {de: 0, ate: 120, media_ms: 105, rede_ms: 0, erro: 0.1}}
  SC4: {fases: [[0, 120, 0.8]], coorte: [0, 120], c: {de: 0, ate: 120, media_ms: 105, rede_ms: 0, erro: 0.4}}
  L050: {fases: [[0, 120, 0.5]], coorte: [0, 120]}
  L090: {fases: [[0, 120, 0.9]], coorte: [0, 120]}
  L110: {fases: [[0, 120, 1.1]], coorte: [0, 120]}
  L125: {fases: [[0, 120, 1.25]], coorte: [0, 120]}
  L200: {fases: [[0, 120, 2.0]], coorte: [0, 120]}
complementares:
  "adm@60": {base: "adm", troca: {admissao.limite: 60}, cenarios: [SC1]}
  "adm@60+blk": {base: "adm+blk", troca: {admissao.limite: 60}, cenarios: [SC1]}
  "adm@80": {base: "adm", troca: {admissao.limite: 80}, cenarios: [SC1]}
  "adm@80+blk": {base: "adm+blk", troca: {admissao.limite: 80}, cenarios: [SC1]}
  "cb@50": {base: "cb", troca: {circuit_breaker.limiar_pct: 50}, cenarios: [SC4]}
  "adm+cb@50": {base: "adm+cb", troca: {circuit_breaker.limiar_pct: 50}, cenarios: [SC4]}
  "blk+cb@50": {base: "blk+cb", troca: {circuit_breaker.limiar_pct: 50}, cenarios: [SC4]}
  "cb@50+rt": {base: "cb+rt", troca: {circuit_breaker.limiar_pct: 50}, cenarios: [SC4]}
  "adm+blk+cb@50+rt": {base: "adm+blk+cb+rt", troca: {circuit_breaker.limiar_pct: 50}, cenarios: [SC4]}
  "base@curva": {base: "base", troca: {}, cenarios: [L050, L090, L110, L125, L200]}
  "adm+blk+cb+rt@curva": {base: "adm+blk+cb+rt", troca: {}, cenarios: [L050, L090, L110, L125, L200]}
conferencia:
  s0_base_y_min: 0.99
  s0_base_p50_tolerancia: 0.15
  sa1_blk_vazao_tolerancia: 0.05
  disco_livre_gb: 20
  windows_memoria_livre_gb: 2
  cpu_ocioso_min_pct: 85
recursos:
  gateway: {cpus: "0-3", memoria: 2g, heap: 1g}
  adquirente: {cpus: "4-5", memoria: 3g, heap: 2g}
  gerador: {cpus: "6-7", memoria: 2g}
  postgres: {cpus: "8", memoria: 1536m, tmpfs: 768m}
  orquestrador: {cpus: "9"}
backup:
  destino: /mnt/c/experimento-backup
```

Fases são `[início_s, fim_s, múltiplo de x]`, contadas do instante 0. O aquecimento (−30 a 0, 0,8x) é implícito.

- **REQ-F01** O orquestrador passa os parâmetros a B, C e k6 por variáveis de ambiente, e confere os de B em `GET /config`. Chave desconhecida ou ausente no `config.yml` é erro, com mensagem clara.
- **REQ-F02** x usado nos testes = o de `calibracao.json`. O `x_nominal` só serve antes da calibração e no `ensaio`.
- **REQ-F03** `hash da configuração` = SHA-256 de: `config.yml` (JSON canônico, chaves ordenadas), `calibracao.json`, `plano.csv`, commit do git e IDs das quatro imagens. `plano.csv` é criado no início de `preparar`.

---

## 11. Comandos

`./exp` é um script que chama `python -m experimento`. Toda mensagem em português, dizendo o próximo passo.

| Comando | O que faz | Quem usa |
|---|---|---|
| `./exp verificar` | confere a máquina; não mede nada | autor |
| `./exp construir` | compila e gera as imagens | os dois |
| `./exp ensaio` | teste rápido (~8 min): `base` e conjunto em S0, SA1 e SC1, com aquecimento, janela e volta de 10 s (VAL03 usa os últimos 5 s do aquecimento). Grava fora de `campanha/`. Não vale como dado | os dois |
| `./exp preparar` | preparação completa (~1,5 h). Repetir continua de onde parou; `--do-zero` recomeça | **só o autor** |
| `./exp relatorio preparacao` (ou `bateria N`) | gera de novo o relatório | os dois |
| `./exp liberar --hash H` | trava a configuração e libera as baterias | **só o autor** |
| `./exp bateria N` / `extra` | começa ou continua. Opção `--limite-horas` | **só o autor** |
| `./exp pausar` | para ao fim do teste atual | autor |
| `./exp status` | onde está, o que falta, próxima ação | os dois |
| `./exp backup` | copia e confere | autor |
| `./exp analisar` | figuras e tabelas (REQ-N12) | os dois |

- **REQ-X01** **As baterias ficam bloqueadas** até existir `liberacao.json` com hash igual ao atual. `liberar` recusa hash diferente do calculado na hora, git com mudança não registrada, ou preparação incompleta. A confirmação é digitar `revisado`.
- **REQ-X02** O programa **não** escreve "aprovado", "OK para rodar" nem equivalente no relatório da preparação. Ele mostra números, faixas esperadas e o marcador "fora da faixa".
- **REQ-X03** Mudança depois da liberação bloqueia tudo de novo. Se for correção que não toca a medição (por exemplo, texto de relatório), `liberar --hash H --motivo "..."` registra no diário. Se tocar em parâmetro, métrica, cenário, B, C ou gerador: nova versão da spec, nova campanha, nova preparação.
- **REQ-X04** `preparar`, `liberar` e `bateria` pedem confirmação digitada e se recusam a rodar sem terminal interativo. Isso impede que o agente os dispare.
- **REQ-X05** `construir` recusa rodar se a campanha atual já tem `liberacao.json`, e explica: imagem nova tem outro ID, e a liberação deixa de valer. Se há preparação concluída e ainda não liberada, avisa que ela terá de ser refeita. Nenhum outro comando gera as imagens do experimento; teste que precise gerar imagem usa outra etiqueta (`-teste`).
- **REQ-X06** Em terminal, os comandos demorados mostram um painel no rodapé: teste atual, fase, quantos faltam, fim previsto e uso de CPU, memória e disco, com o que sobra. O painel só informa. Não mostra resultado, não altera o teste, e a falha dele não para nada. Os contêineres são lidos só pelo coletor (7.4). A thread do painel fica na CPU do orquestrador (3.4). Sem terminal, a saída é só texto.

### 11.1 Preparação

| Passo | O que faz | Min |
|---|---|---|
| 1 | `verificar`; subir contêineres | 4 |
| 2 | Gerador: 2,0x direto em C, em modo de drenagem, por 60 s | 2 |
| 3 | Capacidade x: k6 direto em C a 1,4x nominal, 15 s de aquecimento + 60 s; 3 vezes. x = mediana de (conclusões em C ÷ s), arredondada para baixo | 5 |
| 4 | Ensaio completo: `base` e conjunto nos 7 cenários, com tempos reais | 50 |
| 5 | Variação: `blk` em SA1 e `blk+rt` em SC4, 3 vezes cada, sementes diferentes | 21 |
| 6 | Queda: o programa se mata (`SIGKILL`) e derruba os contêineres no meio de um teste; depois retoma | 7 |
| 7 | Projeção das baterias e relatório | 1 |
| | **Total** | **~90** |

- **REQ-P01** `calibracao.json` guarda x, as três medidas, δ calculado, valores de referência da conferência (p50 de `base` em S0, do passo 4; vazão útil de `blk` em SA1, mediana do passo 5), durações por etapa e cenário, e o SHA-256 de `config.yml`, `compose.yml`, `gerador/gerador.js` e `experimento/criterios.py`, e os IDs das imagens usados. `liberar` recusa se algum destes mudou depois. Se só o commit mudou, exige `--motivo`. O hash muda junto com o commit; `status` e `relatorio preparacao` mostram o atual.
- **REQ-P02** Testes da preparação nunca entram na análise.
- **REQ-P03** Se x sair de [262,5; 290], o programa segue até o relatório, com "fora da faixa" em destaque. Não ajusta nada sozinho.
- **REQ-P04** No passo 6, um processo vigia externo refaz a chamada. O vigia é aberto por `preparar` no mesmo terminal e só serve a este passo; a confirmação de REQ-X04 já foi dada. O relatório mostra: teste interrompido, refeito, nenhum outro afetado.
- **REQ-P05** Na preparação, teste inválido é refeito uma vez, ao fim do passo. Se repetir, o programa segue e o relatório o põe em "fora da faixa". Sem as três medidas de x ou os três valores válidos de cada grupo do passo 5, a preparação fica **incompleta** e `liberar` recusa. Violação de invariante para a preparação. Nos passos 2 e 3, sem B, valem só VAL01, VAL02, VAL12 e VAL13, e a variação do deslocamento (VAL11).
- **REQ-P06** `--do-zero` **não apaga nada**: move `preparacao/`, `calibracao.json`, `plano.csv` e o relatório para `preparacao-anterior/<data-hora>/` e recomeça. Recusa se existir `liberacao.json`. Sem `--do-zero`: se a preparação está incompleta, refaz só o que falta, com mais uma tentativa por teste; se está completa, diz isso e não faz nada. Se `config.yml`, commit ou imagens mudaram desde o início da preparação, só aceita `--do-zero`. Toda parada, inclusive por violação de invariante, gera o relatório com o que houver, marcado "INCOMPLETA" no topo.

### 11.2 Relatório da preparação

Arquivo único, `campanha/<nome>/relatorios/preparacao.md`, até ~150 linhas, sem dado pessoal. Molde:

```markdown
# Relatório da preparação
Gerado em: ... | Spec: 1.0 | Commit: ... | Hash da configuração: ...
Este relatório NÃO aprova nada. Mande-o para revisão antes de liberar.

## Como ler
Fora da faixa: gerador p99 > 50 ms ou CPU ≥ 85%; x fora de 262,5-290; δ > 0,08; teste inválido;
Little acima de 5% e de 2 threads; relógio ou desalinhamento > 50 ms; `C_INACESSIVEL` > 0,1%;
memória de C ou do k6 > 85% do limite; CPU de B em SA1 > 70%; perdido, duplicado ou falso
"não cobrado" > 0; projeção > 12 h.
"Diferente do previsto": |y − y previsto| > 0,10. Aparece na seção 0, em lista separada. Pede
investigação de defeito; não reprova e não autoriza mudar parâmetro.
Perguntas ao revisor: algum item fora da faixa? alguma diferença do previsto tem causa de código
ou de máquina? a bateria cabe em 12 h? liberar, corrigir ou refazer?

## 0. Fora da faixa
(lista de todos os itens fora da faixa, ou "nenhum"; à parte, os diferentes do previsto)

## 1. Máquina
| Item | Valor | Esperado |
CPU e núcleos no WSL; memória do WSL; swap; disco livre; Windows: memória livre,
suspensão na tomada, reinício pendente; atualização automática do Ubuntu; sysctl; versões; IDs das imagens

## 2. Gerador (2,0x)
| Envios | Atraso p50 | p99 | máx | CPU | Memória máx | Esperado: p99 ≤ 50 ms; CPU < 85% |

## 3. Capacidade
| x (3 medidas) | x adotado | Faixa 262,5-290 | 0,8x·T/k | Faixa 1,05-1,16 |

## 4. Ensaio dos cenários (1 repetição; não vale como resultado)
| Combinação | Cenário | Válido | Critério que falhou | y | y previsto | r | Pool cheio |
| Fila B máx | Fila C máx | CPU B | CPU C | Memória C máx |
CPU de B em SA1: faixa esperada, até 70%.

## 5. Variação normal
| Grupo | y (3 valores) | Amplitude | δ calculado | Alerta se δ > 0,08 |

## 6. Queda e retomada
| Teste interrompido | Refeito | Perdidos | Duplicados | Tempo até retomar |

## 7. Conferências internas
| Little: maior diferença | Duplicidade | Falso "não cobrado" | Erro efetivo em SC4 | Tempo médio de C |
| Relógio: maior variação do deslocamento | Maior desalinhamento A-B | `C_INACESSIVEL`: maior fração |

## 8. Duração real e projeção
| Etapa | Previsto | Medido |
| Bateria | Testes | Horas projetadas | Folga até 12 h |

## 9. Para liberar, depois da revisão
./exp liberar --hash <hash>
```

Valores de y previstos **[SIM]**, com x = 283. A seção 4 do relatório usa a primeira e a última linha:

| Combinações | S0 | SA1 | SA2 | SC1 | SC2 | SC3 | SC4 |
|---|---|---|---|---|---|---|---|
| `base` | 1,00 | 0,02 | 0,33 | 0,00 | 1,00 | 0,90 | 0,60 |
| `cb` | 1,00 | 0,02 | 0,33 | 0,04 | 1,00 | 0,90 | 0,05 |
| `rt` | 1,00 | 0,02 | 0,33 | 0,00 | 1,00 | 1,00 | 0,03 |
| `cb+rt` | 1,00 | 0,02 | 0,33 | 0,04 | 1,00 | 1,00 | 0,04 |
| `adm`; `blk`; `adm+blk` | 1,00 | 0,67 | 0,90 | 0,26 | 0,25 | 0,90 | 0,60 |
| `adm+cb`; `blk+cb`; `adm+blk+cb` | 1,00 | 0,67 | 0,90 | 0,26 | 0,25 | 0,90 | 0,05 |
| `adm+rt`; `adm+blk+rt` | 1,00 | 0,67 | 0,90 | 0,26 | 0,25 | 1,00 | 0,69 |
| `blk+rt` | 1,00 | 0,67 | 0,90 | 0,26 | 0,25 | 0,99 | 0,76 |
| `adm+cb+rt`; `blk+cb+rt`; conjunto | 1,00 | 0,67 | 0,90 | 0,26 | 0,25 | 1,00 | 0,05 |

Consultas no prazo, nas combinações com `adm`: 0,67 em SA1; 0,93 em SA2; 0,27 em SC1. Com `blk` e sem `adm`: 1,00.

### 11.3 Conferência do início de cada noite (~10 min)

1. Conferir: hash igual ao liberado; tomada e suspensão; reinício pendente do Windows; temporizadores `apt-daily` desligados; disco; memória; CPU ociosa; sysctl; contêineres; relógio.
2. `base` em S0: válido, y ≥ 0,99, p50 a ±15% da referência.
3. `blk` em SA1: válido, vazão útil a ±5% da referência.

Resultado em letras grandes: **PODE RODAR** ou **NÃO RODE: motivo e o que fazer**. Se algo não puder ser lido, é NÃO RODE. Não há opção para ignorar. Ao retomar no meio da noite, só o passo 1 roda, se a última conferência completa tiver menos de 3 h. O passo 3 se repete no fim da bateria; se falhar, o relatório avisa que a máquina mudou durante a noite.

Os testes da conferência e a referência final ficam em `conferencias/`, com data e hora. Não seguem REQ-E05 a REQ-E07: não têm limite de tentativas nem entram na contagem da bateria. A tabela de REQ-N07 usa todos os válidos.

### 11.4 Relatório da bateria

`relatorios/bateria-N.md`. **Não mostra y nem r por combinação**, para ninguém decidir olhando resultado.

```markdown
# Bateria N
Início, fim, horas | Hash | Interrupções
## Como ler
Só funcionamento. Esperado: referências dentro da faixa; atraso p99 ≤ 50 ms; CPU do gerador e de
C < 85%; memória < 85% do limite; Little ≤ 5% ou 2 threads; relógio ≤ 50 ms; `C_INACESSIVEL`
≤ 0,1%; invariantes 0; `Falharam` 0; no máximo 1 inválido por combinação e cenário; backup conferido.
Perguntas ao revisor: pode seguir para a próxima bateria? os inválidos se concentram em alguma célula?
## Resumo
| Planejados | Válidos | Refeitos | Falharam | Pendentes para a bateria extra |
## Referências
| Teste | Início da noite | Fim | Valor da preparação | Faixa |
## Inválidos
| Teste | Tentativa | Critério | Valor |   + contagem por combinação e cenário
## Saúde
| Atraso de envio p99 máx | CPU máx por parte | Memória máx de C e do k6 | Little: maior diferença | Relógio: maior variação | `C_INACESSIVEL`: maior fração | Alertas |
## Invariantes
| Duplicidade | Falso "não cobrado" |
## Tempo
| Previsto | Medido | Projeção das próximas |
## Backup
| Destino | Arquivos | Conferidos |
## Próximo passo
```

---

## 12. Testes de aceite

Escritos **antes** do código. Os de B e C usam o serviço de verdade; nos testes, C pode ter vagas e tempos próprios.

```gherkin
Cenário: recusa na admissão não tem efeito (REQ-T03, REQ-B07)
  Dado o profile admissao com 40 em andamento e 20 na espera
  Quando chega mais um pagamento
  Então A recebe 429 com cobrado=false
  E não há linha no banco nem chamada em C

Cenário: a cobrança acontece mesmo que B desista (REQ-C03)
  Dado C com atendimento de 1,5 s
  Quando B desiste após 1 s
  Então A recebe 202, B grava DESCONHECIDO e C registra exatamente uma cobrança

Cenário: não há repetição escondida (REQ-B05)
  Dado a combinação base e C com 100% de erro
  Quando chegam 50 pagamentos
  Então C recebe exatamente 50 chamadas e A recebe 502 em todas

Cenário: sem resposta não se repete (5.1)
  Dado o profile retry e C com atendimento de 1,5 s
  Quando chega um pagamento
  Então C recebe exatamente uma chamada

Cenário: falha ao conectar é "não cobrado", e não "desconhecido" (5.1)
  Dado C desligado
  Quando chega um pagamento na combinação base
  Então A recebe 502 C_INACESSIVEL com cobrado=false

Cenário: ordem das camadas (REQ-T02)
  Dado os profiles circuit-breaker e retry
  Quando C falha duas vezes e responde na terceira
  Então o circuit breaker registra 2 falhas e 1 sucesso, e A recebe 200

Cenário: bulkhead cheio não repete nem conta no circuito (5.1)
  Dado bulkhead, circuit-breaker e retry, com as 40 vagas do bulkhead ocupadas
  Quando chegam 100 pagamentos
  Então C não recebe nenhum deles
  E o circuit breaker não registra sucesso nem falha por eles

Cenário: bulkhead cheio no semiaberto devolve a permissão (5.1)
  Dado o circuito semiaberto e o bulkhead cheio
  Quando 10 pagamentos são recusados pelo bulkhead
  Então o circuito ainda aceita 10 chamadas de teste

Cenário: não há limite escondido na base (REQ-B04)
  Dado a base e C com 300 vagas e atendimento de 900 ms
  Quando há 200 pagamentos simultâneos
  Então C observa 200 em atendimento ao mesmo tempo

Cenário: C não limita antes das vagas (REQ-C01)
  Dado C no contêiner de produção, com 30 vagas e atendimento de 5 s
  Quando recebe 17.000 chamadas simultâneas
  Então 30 estão em atendimento e as demais na fila
  E as amostras de C não têm lacuna acima de 600 ms

Cenário: C não atrasa a resposta (REQ-C01)
  Dado C com atendimento fixo de 105 ms
  Quando recebe 25 chamadas simultâneas, repetidas em conexões reaproveitadas
  Então a mediana vista por quem chama é de no máximo 112 ms

Cenário: lentidão de rede preserva a capacidade (REQ-C05)
  Dado C em modo rede com +600 ms
  Quando recebe 0,8x durante 30 s
  Então conclui 0,8x sem crescimento da fila

Cenário: administração responde com B saturado (REQ-B06)
  Dado as 200 threads de B ocupadas e 1.000 requisições na fila
  Quando se chama GET /estado na porta 18082
  Então a resposta chega em menos de 500 ms

Cenário: zerar não deixa resíduo (REQ-B08)
  Dado o circuito aberto e 500 linhas no banco, sem nada em andamento
  Quando se chama POST /zerar
  Então o circuito está FECHADO, o banco tem 1 linha e tudo está em zero
  E, com uma requisição em andamento, a chamada devolve 409

Cenário: mesmas chegadas para todas as combinações (REQ-G05)
  Quando a lista de chegadas de SA1 é gerada na rodada 2 para "base" e para "adm+blk"
  Então as duas listas são idênticas, byte a byte

Cenário: modelo aberto (REQ-A01)
  Dado um destino que nunca responde
  Quando o k6 envia 200/s por 10 s
  Então todos os envios saem no instante planejado, com p99 de atraso ≤ 50 ms

Cenário: relógios alinhados (REQ-A08, VAL11)
  Dado um teste curto com A, B e C em contêineres
  Então o desalinhamento medido entre A e B é de no máximo 50 ms
  E um registro sintético com salto de 120 ms no deslocamento é reprovado por VAL11

Cenário: o colapso é válido (8.6)
  Dado SA1 e SC1 na base, com filas remanescentes no fim da carga
  Então os dois testes são válidos

Cenário: drenagem acelerada não muda a contagem (REQ-E01)
  Dado a mesma execução curta de SC1 na base, com e sem aceleração
  Então o número de pagamentos cobrados é igual

Cenário: a reconciliação encontra violações (REQ-M04, VAL10)
  Dado dados sintéticos com uma duplicidade, um falso "não cobrado" e uma cobrança sem confirmação
  Então a duplicidade é 1 e o falso "não cobrado" é 1
  E as cobranças sem confirmação são 2, porque o falso "não cobrado" também é uma

Cenário: plano de referência (REQ-G01, REQ-G03)
  Quando o plano é gerado com a semente 20261228
  Então há 636 testes, 159 por bateria, e o SHA-256 confere
  E cada combinação aparece uma vez em cada quarto nas rodadas 1 a 4

Cenário: queda sem perda nem duplicação (REQ-E02 a REQ-E05)
  Dado uma bateria com execução simulada de testes
  Quando o processo recebe SIGKILL em 40 instantes sorteados e é chamado de novo a cada vez
  Então cada teste tem exatamente uma tentativa válida e nenhum falta

Cenário: limite da bateria (REQ-E08)
  Dado um limite que só comporta 32 testes
  Então o 33º não começa e aparece como PENDENTE

Cenário: baterias bloqueadas (REQ-X01)
  Dado que não há liberacao.json, ou que um byte do config.yml mudou
  Quando se chama ./exp bateria 1
  Então nada roda e a mensagem explica o que fazer

Cenário: recomendação por cobertura (REQ-N13)
  Dado a matriz prevista da 11.2, com r = 0 em todas
  Então a saída recebe `blk+rt`, "3 de 4", com SC2 e a perda na mesma linha
  E a `base` não é recomendada para a saída

Cenário: validade não depende do resultado (8.6)
  Dado dois testes iguais em tudo, exceto y e r
  Então os dois têm a mesma validade
```

**Casos obrigatórios da classificação** (δ = 0,05; ordem y₀, yᵢ, yⱼ, yᵢⱼ)

| Valores | Classe |
|---|---|
| 0,60; 0,60; 0,03; 0,76 | complementares |
| 0,10; 0,90; 0,50; 0,70 | conflito (perdeu ganho) |
| 0,60; 0,60; 0,60; 0,50 | conflito (pior que as duas) |
| 0,60; 0,03; 0,05; 0,04 | prejuízo (`cb+rt` em SC4) |
| 1,00; 0,25; 0,25; 0,25 | prejuízo (`adm+blk` em SC2) |
| 0,60; 0,20; 0,90; 0,88 | compensação |
| 0,02; 0,67; 0,67; 0,67 | redundantes |
| 0,10; 0,20; 0,90; 0,90 | dominância (não redundantes) |
| 0,00; 0,01; 0,27; 0,27 | dominância (`adm@60+blk` em SC1) |
| 1,00; 1,00; 1,00; 1,00 | neutras |
| 0,60; 0,65; 0,60; 0,65 | neutras (diferença igual a δ não passa) |

Trocar i por j nunca muda a classe (testar com 10.000 valores sorteados).

---

## 13. Repositório

```
experimento-monografia/
  CLAUDE.md  SPEC.md  TAREFAS.md  COMECE_AQUI.md
  config.yml  compose.yml  exp  requirements.lock  .gitignore
  pom.xml                  agrega os dois módulos Java
  gateway/                 B
  adquirente/              C, HttpServer do JDK
  gerador/                 A: gerador.js (k6)
  experimento/             Python: cli, criterios, plano, chegadas, execucao, validade, preparacao, conferencia, relatorio, progresso
  analise/                 Python: metricas, reconciliacao, classificacao, figuras, tabelas
  testes/                  pytest
  scripts/                 sysctl, verificação do Windows
  docs/                    hipoteses.md, ambiente.md, decisoes.md, gerador.md, cobertura.md
  campanha/                dados (fora do git)
  saida/                   figuras e tabelas (fora do git)
```

---

## 14. Limitações a declarar no texto
1. B e C na mesma máquina, com C simulado e banco em memória.
2. Uma só dependência externa: o bulkhead é avaliado sobretudo como limite de concorrência. A consulta mostra só parte do isolamento.
3. Com limites iguais, a redundância entre admissão e bulkhead é quase consequência de Little. O experimento a mede; não é descoberta. Do mesmo modo, nenhum limite fixo serviria em SC1 e em SC2 (7.3).
4. Fila do Tomcat no valor padrão: o tamanho do colapso depende dela.
5. Parâmetros fixos. Sensibilidade só para o limite da admissão (SC1) e o limiar do circuit breaker (SC4). O limiar de 30% foi escolhido para expor a interação; não é recomendação. O prazo de A para sucesso e o timeout de B são iguais (1 s); outros valores mudariam o tamanho do efeito em SC1.
6. Em sobrecarga sustentada, y depende da duração da janela.
7. Falhas independentes entre chamadas; na prática vêm em rajadas.
8. Falha total de C e falhas simultâneas fora do estudo. O circuit breaker não é testado no caso que mais o favorece.
9. Cinco repetições, em uma máquina, com quatro noites; a quinta é dividida entre elas.
10. A não repete chamadas, e reaproveita conexões.
11. `cpuset` fixa CPUs virtuais do WSL, não núcleos físicos.
12. As complementares rodam sempre no fim da noite (8.4).
13. A regra de recomendação foi trocada antes dos dados, mas depois da simulação (9.8). As recomendações contam situações testadas, não a frequência delas na prática.

**Capítulo 3 e 4 da monografia:** ambiente e arquitetura = seções 3 a 6; cenários e parâmetros = 7; procedimento = 8; métricas e análise = 9; validade = 8.6 e 14.
