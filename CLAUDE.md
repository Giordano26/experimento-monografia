# Experimento da monografia: regras para o agente

Experimento controlado A (k6) → B (gateway) → C (adquirente simulado). Mede como admissão, bulkhead, circuit breaker e retry se comportam juntos. O dono do projeto é Stéfano. Responder em português do Brasil, em frases curtas.

## Onde está cada coisa
- `SPEC.md`: fonte única de verdade. **Leia inteira antes da primeira fase** e releia as seções citadas em cada tarefa.
- `TAREFAS.md`: fases, em ordem. Trabalhe **uma por vez**.
- `COMECE_AQUI.md`: guia do autor. Não é instrução para você. Se mudar um comando, avise que ele precisa ser atualizado.
- `config.yml`: parâmetros do experimento. Critérios fixos ficam só em `experimento/criterios.py` (SPEC 10). O resto do código não repete valores.
- `docs/decisoes.md`: registre aqui toda decisão que a spec não fixou, com o motivo.
- `docs/para_o_texto.md`: o que a monografia precisa declarar. Será revisto na fase de escrita.

## Como trabalhar
1. Só faça a fase que o autor pediu. Ao terminar, pare e resuma.
2. Escreva o teste antes do código. Cite o `REQ-xxx` no nome do teste e no commit.
3. A fase acaba quando todo item de "Pronto quando" foi **executado e visto passar**. Mostre a saída. Se algo não rodou, diga.
4. Diante de ambiguidade ou contradição na spec, **pergunte**. Não invente parâmetro.
5. Não altere `SPEC.md` nem `docs/hipoteses.md` sem o autor pedir.
6. Um commit pequeno por requisito ou grupo de requisitos. Rode todos os testes antes.
7. Código simples. O autor precisa explicá-lo à banca. Sem camada, biblioteca ou opção que a spec não peça.
8. Surgiu algo que o texto da monografia precisa dizer (limitação, ressalva, ameaça à validade, escolha de método)? Registre em `docs/para_o_texto.md` na mesma hora, com a origem, e cite no resumo da fase. Não apague item; só o autor marca como escrito.

## Proibido
- **Rodar `./exp preparar`, `./exp liberar` ou `./exp bateria`.** Só o autor roda. Você pode rodar `verificar`, `construir`, `ensaio`, `status`, `relatorio`, `analisar` e os testes.
- Rodar `./exp construir` depois que o autor fez a preparação, salvo se ele pedir. Imagem nova invalida a preparação.
- Contornar a confirmação ou a exigência de terminal desses comandos, inclusive em teste. Teste a lógica com execução simulada.
- Mudar parâmetro, limiar, métrica ou critério de validade para um resultado "dar certo". Resultado contrário à hipótese é resultado.
- Criar regra especial para uma combinação ou um cenário no código de B, de C ou no script do k6.
- Editar, apagar ou "limpar" qualquer coisa em `campanha/`.
- Relaxar, pular ou desativar teste para a fase passar.
- Usar nome, código ou dado de empresa. Só dados sintéticos.
- Usar código de protótipos antigos.
- Mexer no Windows, no `.wslconfig` ou em `sudo` por conta própria. Peça ao autor e dê o comando exato.

## Comandos
```
./exp construir                      compila e gera as imagens
./exp verificar                      confere a máquina; não mede nada
./exp ensaio                         ~8 min; confere tudo de ponta a ponta; não gera dado válido
./exp status                         situação da campanha
mvn -q verify                        testes Java
.venv/bin/pytest -q                  testes Python
```

## Armadilhas que estragam o experimento em silêncio
| Armadilha | Regra |
|---|---|
| HttpClient 5 repete 503 sozinho | `disableAutomaticRetries()` (REQ-B05) |
| Pool HTTP pequeno age como bulkhead | 400 conexões por rota (REQ-B04) |
| `ConnectTimeoutException` é subclasse de `SocketTimeoutException` | tratar a de conexão primeiro (5.1) |
| Exceção não registrada nem ignorada conta como **sucesso** no circuit breaker | `BulkheadFullException` em `ignoreExceptions` (5.1) |
| Rota de controle presa atrás da fila do Tomcat | admin em porta e servidor próprios (REQ-B06) |
| `HttpServer` do JDK sem `nodelay` atrasa cada resposta ~44 ms | `-Dsun.net.httpserver.nodelay=true` em C e em B (REQ-C01, REQ-I01) |
| `HttpServer` do JDK fecha conexão ociosa acima de 200 | `maxIdleConnections` e `idleInterval` em C (REQ-C01) |
| Drenagem ligada de um teste para o outro | `/zerar` desliga; VAL04 confere (REQ-C09) |
| Todo relógio do k6 é o de parede, inclusive `currentTestRunDuration` | converter com o deslocamento e provar com VAL11 (REQ-A08) |
| `constant-arrival-rate` não é Poisson | `shared-iterations` com a nossa lista (REQ-A02) |
| k6 grava o arquivo como outro usuário e falha | contêiner com o usuário do autor (REQ-A07) |
| Cast do executor do Tomcat para `java.util.concurrent` | `org.apache.tomcat.util.threads.ThreadPoolExecutor` (REQ-B09) |
| Threads virtuais em B acabam com o pool que se quer estudar | desligadas em B (REQ-B01) |
| Conexão do banco presa durante a chamada a C | transações curtas (REQ-B03) |
| Latência contada do envio, e não do planejado | esconde atraso do gerador (9.1) |
| `random` do Python para embaralhar o plano | ordenar por SHA-256 (REQ-G01). Para sortear chegadas, `random.random()` pode (REQ-A01) |
| Estado da campanha em memória | sempre lido do disco (REQ-E02) |
| Spring Boot 4 mudou nomes | `spring-boot-starter-webmvc`; pacote `org.springframework.boot.tomcat` (REQ-V02) |

## Convenções
- Java 21. B: Spring Boot 4.1.4 e Resilience4j 2.4.0, sem starter e sem anotações. C: só o JDK. A: k6 2.4.0.
- Python 3.12, com tipos nas funções públicas. Nada de framework de linha de comando além de `argparse`.
- Nomes em português sem acento. Tempo em `_ns` (monotônico), `_ms` ou `_s` no nome.
- Mensagens ao autor: o que houve, o que fazer agora.
