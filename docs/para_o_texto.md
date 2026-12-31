# Para incluir no texto da monografia

Lista de pendências para a fase de escrita. Só entra aqui o que o **texto** precisa dizer. O motivo completo fica na origem citada.
Marque `[x]` quando o ponto estiver escrito. Nada aqui é resultado do experimento.

## Capítulos 3 e 4: ambiente, arquitetura e procedimento

- [ ] **Banco em memória.** PostgreSQL em `tmpfs`, com `synchronous_commit=off`, porque o disco não é objeto de estudo. (SPEC 3.4, REQ-I04)
- [ ] **Prazo de B menor que o de A.** Os 4,3 s não incluem a espera na fila do Tomcat nem a espera de até 250 ms por conexão do *pool* HTTP em cada tentativa. Com a do *pool*, o pior caso teórico seria 5,05 s, acima dos 5 s de A. Não deve ocorrer, porque são 400 conexões para 200 threads, e VAL08 reprova o teste se ocorrer. (REQ-T05; `decisoes.md`, fase 3)
- [ ] **Quando B afirma "não cobrado".** Só se recusou localmente, se a falha veio antes do envio ou se C respondeu 5xx. Na dúvida, responde `DESCONHECIDO`. (REQ-B07; `decisoes.md`, fase 3)
- [ ] **Admissão e bulkhead diferem durante a espera do retry.** Enquanto B espera para repetir (100 a 200 ms, ±50%), o pagamento mantém a vaga da admissão, mas devolve a do bulkhead. O mesmo limite de 40 não age igual quando há retry. (REQ-T02 e REQ-T03; `CadeiaDeProtecaoTest`)
- [ ] **A admissão reparte as 40 vagas entre pagamentos e consultas.** O bulkhead só conta chamadas a C. (REQ-T03; SPEC 5.2)
- [ ] **O que a consulta mede.** É uma leitura leve: sempre a mesma linha do banco, sem chamar C. Ela divide com os pagamentos as 200 threads e o *pool* do banco. Por isso, só mostra se sobram threads em B, e não o isolamento entre várias dependências. (REQ-M02; SPEC 5.3 e 14, item 2; `decisoes.md`, fase 5)
- [ ] **Consulta recusada conta como fora do prazo.** Com `adm`, a perda de consultas inclui as recusas 429, que são rápidas. (REQ-T03, REQ-M02; SPEC 9.2)
- [ ] **Drenagem acelerada no fim de cada teste.** Não altera o que A viu. Em SC4 com `rt`, pode haver pequena diferença na contagem de cobranças. (SPEC 8.2, REQ-E01)
- [ ] **Parte do colapso em SA1 fica no Linux.** B aceita até 8.192 conexões. Sem `adm` nem `blk`, SA1 passa desse teto, e o excesso espera no sistema operacional. Nas medidas da revisão, 5 a 6 mil pagamentos por teste nunca chegaram a B, e outros entraram depois de A desistir. O colapso mistura a fila do Tomcat com a do Linux, e r inclui os atrasados. (SPEC 8.2; `decisoes.md`, 30/12/2026)
- [ ] **Com os dois limites em 40, o bulkhead nunca age sob a admissão.** A admissão está por fora e já limita a 40. As combinações com `adm` e `blk` se comportam como as só com `adm`: são 12 comportamentos distintos, e não 16. Em H2, o valor do par é assim por construção; o que se mede é se `adm` e `blk`, sozinhos, empatam. A contribuição de `blk` no conjunto é nula pelo mesmo motivo. (SPEC 5.2 e 14, item 3; `decisoes.md`, 30/12/2026)
- [ ] **Aquecimento da JVM.** A cada troca de combinação, B é recriado e recebe 800 pagamentos/s por 45 s, com C respondendo em 1 ms. Os registros são descartados. As consultas só aquecem nos 30 s do próprio teste. (SPEC 8.2 e 8.3; `decisoes.md`, fase 6)
- [ ] **O orquestrador e o coletor rodam em uma CPU separada** das de A, B, C e banco. O serviço do Docker e o resto do sistema não estão presos a ela. (SPEC 3.4; `decisoes.md`, fase 6)
- [ ] **Chegadas de Poisson: vale para os instantes planejados.** O coeficiente de variação deles foi 0,998. O dos enviados ficou entre 1,11 e 1,16, fora de 1 ± 5%. O critério foi fixado depois de ver o primeiro valor. A latência conta do instante planejado, então o atraso do gerador aparece na medida. (`gerador.md`; `decisoes.md`, fase 2)
- [ ] **Relógio do WSL.** Com o acerto de hora do Ubuntu ligado, o relógio monotônico andava 8,3% devagar. Foi corrigido antes de qualquer dado, e as medidas de tempo de C foram repetidas, exceto a maior pausa de coleta de lixo. (`ambiente.md`)
- [ ] **Ordem dos testes.** É sorteada por semente fixa, mas equilibrada: nas rodadas 1 a 4, cada combinação passa uma vez por cada quarto da noite, e cada quarto tem cada técnica ligada em metade das combinações. Dentro da combinação, a ordem dos cenários é sorteada. (SPEC 8.4, REQ-G01)
- [ ] **Configuração travada antes da coleta.** Um hash cobre parâmetros, calibração, plano, código e imagens. As baterias só rodam se ele for igual ao liberado depois da revisão. Se houve nova liberação durante a campanha, informar quantas e o motivo de cada uma (estão no `diario.jsonl`). (REQ-F03, REQ-X01, REQ-X03; `decisoes.md`, fase 10)
- [ ] **Pausas e abortos pelo autor.** O autor pode parar a bateria entre dois testes, ou abortar um teste, que é refeito do zero sem gastar tentativa. Informar quantas vezes houve. O programa não mostra resultado durante a noite, então a decisão não se apoia nele. (REQ-E10; SPEC 11.4; `decisoes.md`, fase 10)
- [ ] **Como x foi medido.** O k6 chama C direto, sem B, a 1,4x da capacidade nominal, por 60 s depois de 15 s de aquecimento, três vezes. x é a mediana das conclusões por segundo, arredondada para baixo. Todas as cargas da campanha são múltiplos desse x. (SPEC 11.1; `decisoes.md`, fase 12)
- [ ] **Preparação separada da coleta.** Um ensaio completo mediu x, δ, as referências e a duração, e foi revisado antes de liberar. Os testes dele não entram na análise. Se houve recomeço (`--do-zero`), informar quantos e por quê: as preparações anteriores ficam guardadas. (REQ-P02, REQ-P06; SPEC 11.1)
- [ ] **Conferência da máquina no início de cada noite.** A bateria só começa se energia, disco, memória, CPU ociosa, rede, relógio e hash estiverem certos, e se dois testes de referência ficarem perto dos valores da preparação (p50 a ±15%, vazão útil a ±5%). Ao retomar a mesma bateria em menos de 3 h, só a máquina é conferida. Informar quantas vezes o resultado foi NÃO RODE. (SPEC 11.3; `decisoes.md`, fase 11)
- [ ] **A conferência olha o y de um teste de referência.** `base` em S0 tem de dar y ≥ 0,99 antes da bateria. Isso confere a máquina saudável. Não escolhe nem descarta teste da campanha. (SPEC 11.3)
- [ ] **O autor não viu resultado durante a coleta.** O relatório de cada noite só mostra funcionamento: não traz y nem r por combinação. (SPEC 11.4)

## Métricas e análise

- [ ] **A regra de recomendação mudou** de "menor maior arrependimento" para cobertura, antes dos dados, mas depois da simulação. (SPEC 9.8 e 14, item 13; `decisoes.md`)
- [ ] **AF13: o que se mostra é o limite de concorrência cheio sem perda, e não o *pool* de threads.** A Tab. 3 traz o caso da admissão. Para as 200 threads, só há medida do caso com perda. Escrever "limite de concorrência cheio" e citar a Tab. 3. (SPEC 2.1; `decisoes.md`, 30/12/2026)
- [ ] **O limiar de 30% do circuit breaker não é recomendação.** Foi escolhido para expor a interação com o retry. Mostrar 30% e 50% com o mesmo destaque. (SPEC 5.1; REQ-N14)
- [ ] **As hipóteses foram registradas antes da execução, mas depois da simulação.** Os números **[SIM]** nunca são dados. (SPEC 1.1)
- [ ] **L = X·W não é resultado.** Serve só para conferir a instrumentação. (SPEC 1.2)
- [ ] **De onde sai δ.** É o maior valor entre 0,05 e a amplitude de y em dois grupos de três repetições (`blk` em SA1 e `blk+rt` em SC4). Foi fixado antes da coleta. São só dois dos 112 pares de combinação e cenário, medidos em seguida: a variação entre noites não entra nele. (REQ-N01; SPEC 11.1)
- [ ] **O autor viu y na preparação.** O relatório dela mostra y, com uma repetição por cenário, ao lado do previsto pela simulação. Uma diferença só podia levar a procurar defeito, e não a mudar parâmetro. Informar se algo foi corrigido por causa dela. (SPEC 11.2)
- [ ] **y depende do prazo de 1 s.** O sucesso que chega depois conta como perda. Mostrar o "sucesso tardio" ao lado. (SPEC 9.1 e 9.2; Fig. 2)
- [ ] **"Sem resposta" na Fig. 2 junta desistência e erro de conexão.** Contar os dois pela coluna `resultado` e dizer na nota da figura. (SPEC 9.1)
- [ ] **Estável ao retirar uma rodada não é igual em todas.** Dizer em quantas rodadas o sinal se repete, ao menos nos resultados principais. (REQ-N05)
- [ ] **Sem teste de significância,** e por quê. (REQ-N04)
- [ ] **Cobertura não é probabilidade.** Conta situações testadas, não a frequência delas na prática. (SPEC 9.8)
- [ ] **Como um teste é aceito ou refeito.** São 14 critérios fixados antes dos dados. Nenhum olha y nem r, e um teste em colapso é válido. (SPEC 8.6; `decisoes.md`, fase 7)
- [ ] **Interrupção não é teste inválido.** Se o programa, B, C ou o k6 cair, o teste é refeito do zero (até 3 quedas seguidas antes de parar a bateria), e a interrupção não gasta uma das 3 tentativas. Os arquivos parciais ficam guardados. Informar quantas houve e em quais combinações. (SPEC 8.5, REQ-E04; `decisoes.md`, fase 9)
- [ ] **Refações rodam no fim da noite,** com B recriado, e não no lugar original da ordem. Isso quebra um pouco o equilíbrio por quarto da noite. Informar quantas houve. (REQ-E07; `decisoes.md`, fase 9)
- [ ] **O que W[c] mede.** É a média por pagamento da soma das chamadas a C. Ficam fora os pagamentos que só saíram de B durante a drenagem, porque C responde em 1 ms nesse período. (SPEC 9.2; `decisoes.md`, fase 7)
- [ ] **O que é "inconclusivo".** A conclusão muda ao retirar uma das rodadas. É um teste de estabilidade, e não de significância. Com 3 rodadas, cada retirada deixa só 2. (REQ-N05, REQ-N06; `decisoes.md`, fase 13)
- [ ] **O que é "refutada".** Ao menos uma das condições da hipótese falha, com todas as rodadas e ao retirar qualquer uma. Dizer qual condição falhou, porque as outras podem ter valido. (SPEC 9.7; `decisoes.md`, fase 13)
- [ ] **Confiança alta fala só da escolha.** O número de cenários em que a combinação serve ainda pode mudar ao retirar uma rodada. (REQ-N13; `decisoes.md`, fase 13)
- [ ] **Empates na recomendação.** Combinações que servem em cenários diferentes, com a mesma cobertura e o mesmo número de técnicas, saem todas. A regra foi fixada antes dos dados. (SPEC 9.8; `decisoes.md`, fase 13)
- [ ] **O que é a vazão de C.** Atendimentos que C terminou por segundo. Conta também o pagamento que A ou B já tinha abandonado. Por isso, no colapso, C pode trabalhar no máximo enquanto a vazão útil é quase zero. (AF2; `decisoes.md`, fase 15)
- [ ] **A vazão de C em S0 é demanda, e não capacidade.** Em S0, C não está saturado: atende o que chega, 0,8x. A capacidade é x. (AF2; Tab. 1)
- [ ] **"Não voltou em 120 s" não é número.** Não entra em média nem vira 120. (SPEC 9.2)
- [ ] **Um teste perdido tira a rodada de todas as combinações naquele cenário,** também nas tabelas e figuras que só descrevem. Informar o n de cada cenário. (REQ-N06; `decisoes.md`, fase 14)
- [ ] **O que mostram as linhas das figuras no tempo.** Média das rodadas em grupos de 5 s, com faixa do mínimo ao máximo. Uma oscilação mais curta que 5 s não aparece. (SPEC 9.9; `decisoes.md`, fase 14)
- [ ] **30% e 50% são comparados só nas rodadas 1 a 4.** Por isso o valor de 30% pode diferir um pouco do da tabela principal, que usa as 5. (REQ-N08; `decisoes.md`, fase 14)
- [ ] **O teto N < X·T da Tab. 5 é conta, não medida.** Medidos foram só os limites 40, 60 e 80 da admissão, em SC1. (SPEC 7.3; `decisoes.md`, fase 14)

## Limitações e ameaças à validade

- [ ] **As 13 limitações da SPEC 14.** Conferir uma a uma na escrita; a lista fica só lá.
- [ ] **Fila do Tomcat no valor padrão.** É condição para o colapso de H1. (REQ-B02; SPEC 14, item 4)
- [ ] **Falha total de C e falhas simultâneas em A e C não foram medidas.** (SPEC 2.3)
- [ ] **Por que a falha total de C ficou fora.** O autor pediu a justificativa em 30/12/2026. A SPEC só registra que y = 0 em todas as combinações. Dizer também o que se deixa de ver: o ganho do circuit breaker em consultas, espera do cliente e pressão sobre C. O texto está no README, seção 9. (SPEC 2.3; 9.8; 14, item 8; `decisoes.md`, 30/12/2026)
- [ ] **Por que as falhas simultâneas ficaram fora.** O estudo pergunta pelo efeito de cada origem; com as duas juntas, não se saberia a qual atribuir a perda. (SPEC 2.3; 14, item 8; `decisoes.md`, 30/12/2026)
- [ ] **Afirmações do texto que o experimento não testa.** Conferir a tabela da SPEC 2.3.
- [ ] **Na rodada 5, a interação `adm`×`cb` se confunde com a noite.** Ela é dividida em quatro noites, um grupo de combinações em cada. A classificação é repetida sem essa rodada. (SPEC 8.4, REQ-N05)
- [ ] **O efeito de ordem é diagnóstico, e não teste.** Os resíduos por quarto da noite, posição e cenário anterior só mostram se há tendência visível. Teste adiado para a bateria extra conta no quarto do plano. (REQ-N09; `decisoes.md`, fase 14)
- [ ] **O autor vê o uso de CPU e memória durante a coleta.** O painel não mostra y nem r, mas uso alto pode sugerir colapso. As regras de parada, validade e refação são automáticas e não usam o que o autor vê. (REQ-X06; `decisoes.md`, painel de progresso)
- [ ] **O painel roda durante a coleta, na CPU do orquestrador.** Seis ensaios alternados, com e sem ele, não mostraram efeito no atraso do gerador. O p99 desse atraso varia entre ~1,7 e ~5 ms em SA1, com ou sem painel, longe do limite de 50 ms. (REQ-X06, VAL02; `decisoes.md`, painel de progresso)

## Depende dos dados

- [ ] **Se H12 se confirmar:** a frase da seção 1.3 da monografia, "depende de onde ela está", fica incompleta. O autor decide. (SPEC 1.1)
- [ ] **Se a referência do fim da noite sair da faixa:** dizer em quais noites a máquina mudou. Os testes daquela noite continuam válidos. A referência só roda se a bateria terminar ou parar no limite. (SPEC 11.3; `decisoes.md`, fase 11)
- [ ] **Se algum teste ficar `FALHOU`:** a rodada sai da comparação inteira. Nas recomendações, sai para as 16 combinações naquele cenário. Informar n e, se houver, os cenários sem recomendação. (REQ-N06; `decisoes.md`, fase 13)
- [ ] **Se houver dois ou mais inválidos na mesma combinação e cenário:** listar. Descartar pode ter enviesado. (REQ-E14)
- [ ] **Se o y das referências diferir mais que δ entre noites:** relatar como ameaça à validade. (REQ-N07)
- [ ] **Se `./exp analisar --parcial` foi usado:** dizer quantas vezes e quando. Está no `diario.jsonl` como `analise_parcial`. Ver resultado antes do fim é ameaça à validade. (REQ-N12)
