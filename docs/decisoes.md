# Decisões

Toda decisão que a SPEC não fixou, ou que muda algo já decidido, com o motivo.

## 28/12/2026: troca da regra de recomendação por origem (SPEC 9.8)

- **Regra antiga** (até a versão 1.0-rc1): por origem, escolher a combinação de menor "maior arrependimento".
- **Regra nova:** escolher a que serve em mais cenários da origem (cobertura).
- **Quando:** antes de qualquer dado, mas **depois** de ver a simulação.
- **Motivo:** na simulação, a regra antiga recomendaria `base`, sem proteção nenhuma, para falhas de saída. O arrependimento absoluto dá pouco peso ao colapso de SC1, em que o máximo possível é 0,27.
- **O que se faz com isso:** declarar na monografia (SPEC 14, item 13). O passo 4 de REQ-N13 mantém à vista o número da regra antiga.

## 28/12/2026: fase 0

- **`./exp` cria o `.venv`** quando ele falta ou quando o `requirements.lock` muda. Motivo: `./exp construir` tem de funcionar em pasta limpa.
- **`./exp construir` não roda os testes.** Só compila e gera as imagens. Os testes têm comandos próprios (`mvn -q verify` e `.venv/bin/pytest -q`).
- **`requirements.lock` é a saída de `pip freeze`:** versões exatas, inclusive das dependências indiretas.
- **`compose.yml` não repete valores do `config.yml`.** O orquestrador os passa por variáveis de ambiente. Rodar `docker compose` à mão, sem elas, dá erro de propósito.
- **Etiqueta das imagens de B e C = `versao_spec`** (`1.0`). Motivo: REQ-V03 proíbe `latest`.
- **`pom.xml` da raiz só agrega.** O pai do Spring Boot fica apenas em `gateway/`, para C não herdar nada dele (REQ-C01).
- **Circuit breaker sem `recordExceptions`.** Só `BulkheadFullException` está em `ignoreExceptions`. Assim, toda outra exceção conta como falha, inclusive uma inesperada. Com uma lista em `recordExceptions`, a que faltasse contaria como sucesso (SPEC 5.1).
- **`experimento/configuracao.py`** não está na lista de módulos da SPEC 13. Motivo: um só lugar lê o `config.yml`.
- **C já responde `GET /saude`** na fase 0. Motivo: o contêiner precisa de um programa em pé para se conferirem os limites.

## 28/12/2026: fase 1

- **Quem é a "n-ésima chamada" (REQ-C07):** a n-ésima a chegar. O número (`seq`, a partir de 0) e os dois sorteios saem juntos, na chegada. O efeito do sorteio (tempo e falha) usa o trecho da agenda em que o atendimento começa.
- **Drenagem:** só o atendimento vira 1 ms. O erro e o atraso de rede do trecho continuam valendo. A chamada que já estava em atendimento quando veio o comando termina no tempo normal, com `drenagem=0`.
- **Sem agenda, C usa sementes fixas** (0 para tempo, 1 para falha). Motivo: a SPEC só dá sementes junto com a agenda, e C responde antes de receber uma.
- **`agendaAtiva`** significa "há agenda carregada desde o último `/zerar`", e não "estamos dentro de um trecho".
- **`falhou`, `cobrou` e `drenagem` são 0 ou 1** no CSV, como a SPEC 8.2 já escreve `drenagem=1`.
- **Pedido inválido recebe 400 e método errado, 405.** Não contam como chamada. O `idPagamento` só aceita letras, números, `_`, `.` e `-`, que é o que REQ-A05 e REQ-G04 geram. Assim, o CSV não precisa de aspas.
- **JSON lido com expressões regulares.** O JDK não tem leitor de JSON, e C não pode ter biblioteca (REQ-C01).
- **Vagas, média e coeficiente de variação chegam a C por variáveis de ambiente,** do `config.yml` (REQ-F01). Falta de uma delas impede C de subir.
- **Testes Java de C rodam com `nodelay=true`,** como no contêiner. Sem isso, cada resposta atrasa ~44 ms.
- **Testes no contêiner usam a imagem `-teste`** (REQ-X05) e o projeto `experimento-teste` do Docker. Precisam das portas de C livres e não devem rodar junto com outra carga: medem tempo.

## 28/12/2026: fase 2

- **Semente (REQ-G05):** os 8 primeiros bytes são lidos do mais para o menos significativo (*big-endian*), a ordem em que o SHA-256 é escrito.
- **Consultas seguem a mesma regra dos pagamentos:** uma só sequência de sorteios, e o relógio do sorteio recomeça em cada trecho. A SPEC diz isso "por fluxo", e a consulta é um fluxo.
- **Arredondar antes de comparar com o fim do trecho.** Uma chegada a 119.999,9996 ms viraria 120.000,000 no arquivo e cairia fora do trecho.
- **Nomes em `fase`:** `aquecimento`, `fase1`, `fase2`, na ordem do `config.yml`. A SPEC não os fixa.
- **`fase` sai do ms da lista, e não de `planejado_ns`.** É o mesmo instante, mas sem a pequena correção do relógio, que poderia trocar a fase de quem chega junto da fronteira.
- **O aquecimento a 0,8x fica em `criterios.py`** (`AQUECIMENTO_MULTIPLO`), porque não tem chave no `config.yml`.
- **Envio sem resposta guarda `http` = 0,** como o k6 anota.
- **Lista, sementes e conversão ficam em `experimento/chegadas.py`; a partida do k6, em `experimento/execucao.py`.** São módulos da SPEC 13. A fase 6 completa o segundo.
- **Validação do gerador (REQ-A09):** as consultas vão para `GET /saude` de C, porque C não tem rota de consulta. Antes dos 60 s a 2,0x há 30 s a 0,8x, para haver dois trechos a contar.
- **Testes do gerador medem tempo.** Não devem rodar junto com outra carga.
- **O ±5% do coeficiente de variação (REQ-A09) vale para os intervalos planejados.** Decisão do autor, em 28/12/2026, depois de ver os enviados darem 1,111. A SPEC não dizia quais. Motivo: esse critério confere o sorteio; o envio já é julgado pelo atraso, com p99 de até 50 ms. O valor dos enviados fica em `docs/gerador.md`.
- **Acerto de hora do Ubuntu desligado.** Motivo: com ele ligado, o relógio monotônico andou 8,3% devagar e o de parede saltava (`docs/ambiente.md`).

## 28/12/2026: fase 3

- **`cobrado:false` só para falha comprovadamente anterior ao envio.** São cinco: conexão recusada, conexão que não abriu em 250 ms, *pool* HTTP esgotado, falta de porta local e destino sem rota. As duas últimas não estão na tabela 5.1, mas também são falha ao conectar. Qualquer outro erro vira `DESCONHECIDO`.
- **Resposta de C que não seja 200 nem 5xx vira `DESCONHECIDO`.** C nunca faz isso com os dados do k6. Na dúvida, B não afirma "não cobrado" (REQ-B07).
- **Pedido inválido recebe 400** e não grava nada: valor ausente ou não positivo, `idPagamento` com caractere fora de `[A-Za-z0-9_.-]` ou diferente do cabeçalho `X-Id-Pagamento`.
- **`idPagamento` repetido recebe 500,** pela chave primária, e não chega a C. A nunca repete (REQ-A04).
- **O admin conta e exporta as linhas do banco por conexão própria, fora do *pool* de 30.** Motivo: não esperar atrás dos pagamentos e não aparecer em `poolBancoEmUso`.
- **`linhasNoBanco` fica vazio em `b_amostras`.** Contar as linhas a cada 100 ms pesaria no banco durante a medição. O valor real está em `GET /estado`.
- **`emAndamento` conta só o que está dentro de B, em uma thread.** Quem espera na fila aparece em `filaTomcat`.
- **Sem a técnica, `GET /estado` mostra o valor de repouso:** 0 e `FECHADO`. Assim, VAL04 vale para todas as combinações.
- **`GET /config` usa os nomes do `config.yml`** e mais `profiles`. `pool_http` é o menor entre o limite total e o limite por rota.
- **`admitido_ns` fica vazio quando não há admissão.**
- **Parâmetros de B chegam por variáveis `GATEWAY_...`.** Se faltar uma, B não sobe.
- **Espera pelo *pool* do banco:** fica no padrão do HikariCP (30 s). Não há chave para isso no `config.yml`. VAL08 acusa se a espera aparecer.
- **A tabela é criada por `schema.sql` quando B sobe.** A linha `consulta-fixa` entra com a zeragem (REQ-B08, fase 4).
- **Os testes de B chamam o C de verdade,** na mesma JVM, com 300 vagas e tempo fixo.
- **REQ-T05 fica com a conta da SPEC (4,3 s).** Ela não inclui a espera de até 250 ms por conexão do *pool* HTTP em cada tentativa. Com essa espera, o pior caso teórico seria 5,05 s, acima dos 5 s de A. Os parâmetros não mudam. Motivo: são 400 conexões para 200 threads, então ninguém deve esperar, e VAL08 reprova o teste em que isso ocorrer. Declarar no texto.

## 28/12/2026: fase 4

- **As técnicas vivem em `TecnicasEmUso`.** Técnica desligada é nula, e a camada não é montada. O filtro da admissão nem é criado sem o profile. A zeragem troca todos os objetos de uma vez.
- **Os parâmetros das quatro técnicas chegam a B em todas as combinações.** Só os profiles mudam (REQ-T01). `GET /config` mostra apenas as técnicas ligadas.
- **Os profiles vão por `GATEWAY_PROFILES`,** que o `compose.yml` entrega a B como `SPRING_PROFILES_ACTIVE`. Vazio é a `base`.
- **Em `GET /config`, `espera_ms`, `multiplicador` e `variacao` do retry são os valores usados para criar o objeto.** O Resilience4j não os devolve. A prova de que valem é o teste que mede as esperas em C. Os outros valores são lidos dos objetos em uso.
- **A consulta recusada recebe o mesmo 429 e o mesmo corpo do pagamento.** A SPEC só descreve o do pagamento.
- **Quem espera na admissão entra por ordem de chegada,** e quem acabou de chegar não passa na frente.
- **`POST /zerar` devolve 409 também se houver requisição na fila do Tomcat ou thread ocupada,** e não só dentro de B.
- **`consulta-fixa` tem valor de 1.000 centavos e 0 tentativas.** A SPEC não os fixa. A linha só existe depois da primeira zeragem.
- **Estados do circuito em `GET /estado`:** `FECHADO`, `ABERTO` e `SEMIABERTO`. A SPEC só dá o primeiro.
- **`tentativas` conta só o que chegou ao cliente HTTP.** Recusa do bulkhead ou do circuito não soma.
- **Alguns testes trocam um tempo** (espera da admissão, *timeout* de resposta ou mínimo de chamadas do circuito), para dar tempo de montar a situação. O `config.yml` não muda.

## 28/12/2026: fase 5

- **Corpo da consulta:** `{"situacao":"<estado>"}`, no formato que o pagamento já usa. O 404 vai sem corpo. A SPEC só diz "200 com o estado, ou 404".
- **A consulta usa o mesmo *pool* de 30 conexões do banco e as mesmas 200 threads dos pagamentos.** Nada foi separado para ela. Motivo: um recurso só dela seria outra forma de isolamento, misturada com a do bulkhead.
- **Em `b_requisicoes`, a consulta fica com `id_pagamento` vazio.** Todas leem a mesma linha, e A não envia o cabeçalho. Por isso, A e B só se comparam pela contagem de consultas.
- **A janela da métrica entra em ns, pelo instante planejado,** e não por `fase`. Motivo: em SC1, a coorte (0-120 s) é só metade da fase (0-240 s).
- **`analise/metricas.py` nasce aqui,** só com as consultas no prazo. A fase 7 traz as outras.

## 28/12/2026: fase 6

- **`executar` não julga nada.** No manifesto, `validade` fica nulo até a fase 7, e `hashConfiguracao` fica vazio até a fase 10 (REQ-F03).
- **`estadoInicial` foi acrescentado ao manifesto.** Guarda o `GET /estado` de B e de C logo depois da zeragem. Motivo: VAL04 precisa dele, e a SPEC 7.4 não lhe dá lugar.
- **Estado inicial diferente de zero não interrompe o teste.** Quem julga é VAL04, na fase 7. Já `GET /config` diferente do pedido interrompe, como manda o `TAREFAS.md`. A conferência é feita ao recriar B e de novo em todo teste.
- **Interrupção (`TesteInterrompido`):** B, C ou k6 não respondeu, recusou ou caiu. Não é teste inválido.
- **Aquecimento da JVM só com pagamentos.** A SPEC dá só "800 pagamentos/s". As consultas aquecem nos 30 s do próprio teste. B é zerado antes, porque o banco guarda os `idPagamento` do aquecimento anterior, que são os mesmos.
- **"Parado" exige duas leituras seguidas de B e C sem nada em andamento.** Motivo: B pode chamar C de novo entre uma leitura e outra. Passados os 120 s de `drenagem_max`, o teste segue e exporta; VAL07 julga.
- **Etapas em `duracaoS`,** pela tabela 8.1: `zeragem` vai até o começo do aquecimento e inclui os 5 s de partida do k6; `carga` vai do aquecimento até os 6 s de desistência.
- **`cpu_pct_da_cota`:** uso desde a amostra anterior, dividido pelo número de CPUs do contêiner. A primeira amostra de cada contêiner fica vazia. `memoria_mb` é a do cgroup, que inclui o heap reservado e, no banco, o `tmpfs`.
- **O coletor começa depois da zeragem e para no fim da drenagem.** O k6 só tem linhas enquanto existe.
- **Durante o teste, o orquestrador e o que ele abre ficam na CPU 9,** a de `recursos.orquestrador` (SPEC 3.4).
- **`experimento/coletor.py`** não está na lista de módulos da SPEC 13. Motivo: separa a leitura dos cgroups dos passos do teste.
- **As chaves do `config.yml`, sem os valores, ficam em `configuracao.py`.** É com essa lista que se acha chave a mais ou a menos (REQ-F01). Os nomes dos cenários e das complementares também são conferidos.
- **Sem `calibracao.json`, pedir o x medido é erro.** O x nominal só sai quando é pedido de propósito (REQ-F02).
- **Os testes de ponta a ponta usam SC1 curto:** aquecimento de 10 s, 10 s de C lento e 10 s de volta. No teste da drenagem, C fica lento os 20 s da carga, para sobrar fila.

## 28/12/2026: fase 7

- **Julgar faz parte de `executar`** (SPEC 8.2, passo 6). O programa lê de volta os arquivos gravados e julga o que está no disco. O julgamento só vê os arquivos, o manifesto e o `config.yml`.
- **Dois campos novos no manifesto:** `invariantes` (duplicidade e falso "não cobrado") e `conteineres` (quem reiniciou e quem estourou a memória, para VAL12). `validade` ganhou `alertas`, onde entra a CPU de B acima de 85%.
- **`valor` de um critério pode ter vários números.** VAL02, por exemplo, guarda p99 e máximo. O que não pôde ser medido fica nulo e reprova.
- **VAL01 refaz a lista de chegadas pelas sementes do manifesto** e confere cada envio, e não só a contagem.
- **VAL02 olha os pagamentos da coorte.** As consultas saem do mesmo gerador e não entram na conta.
- **VAL05 e VAL06: um trecho é um período em que o estado de C não muda** (antes, durante e depois da agenda). Sem agenda, o teste inteiro é um trecho. VAL06 usa o mesmo mínimo de 100 chamadas de VAL05.
- **VAL09 conta as chamadas de B que não chegaram a C:** soma de `tentativas` em B menos as linhas de `c_chamadas`. Motivo: o código `C_INACESSIVEL` só mostra a última tentativa, e o retry esconderia as outras. O critério ficaria mais brando nas combinações com `rt`.
- **VAL10 compara estado, código e tentativas,** pagamento por pagamento. Recusa da admissão não tem linha no banco. Resposta 400 ou 500 de B nunca bate, e reprova.
- **VAL13 e VAL14 usam a coorte como janela.** Em VAL14, os 5% são sobre o L dos registros. As consultas entram, porque também ocupam threads.
- **W[c] só usa pagamentos que saíram de B antes da drenagem.** Depois dela, C responde em 1 ms, e a média cairia sem motivo real.
- **Percentis com interpolação linear,** o padrão do pandas.
- **Tempo de recuperação:** "não voltou" é nulo. Cenário sem fim de falha não tem o campo. Grupo de 5 s sem nenhum pagamento conta como ruim.
- **As invariantes olham o teste inteiro,** e não só a coorte: são defeito de código em qualquer instante.
- **O ensaio grava em `saida/ensaio/<data-hora>/`,** fora de `campanha/` e do git. No fim, remove os contêineres e libera as portas. Se for interrompido, deixa os contêineres, para se lerem os logs.
- **No ensaio, teste inválido não para a sequência, mas o comando termina com erro.** Violação de invariante para na hora.
- **O aquecimento da JVM no ensaio dura os 45 s normais.** A SPEC só encurta aquecimento do teste, janela e volta.
- **`experimento/ensaio.py`** não está na lista de módulos da SPEC 13. Motivo: `cli.py` só lê os comandos.
- **O resumo que o k6 imprime no fim não aparece na tela.** Ele mostra falhas e latência de cada combinação, e a SPEC 11.4 quer evitar que se decida olhando resultado.
- **Se o k6 falhar, ele não diz o motivo,** porque REQ-A07 manda `--log-output=none`. O programa mostra o código de saída e como ver o erro à mão.

## 28/12/2026: fase 8

- **O planejador só calcula.** `plano.para_csv` devolve o conteúdo de `plano.csv`. Quem grava o arquivo é `preparar` (REQ-F03).
- **A tabela dos 4 grupos não está no código.** Ele aplica a fórmula da SPEC 8.4, e um teste compara o resultado com a tabela.
- **O valor de referência (REQ-G03) fica só no teste.** Motivo: ele prova que o algoritmo está certo. Durante a campanha, quem protege o plano é o hash da configuração (REQ-F03).
- **B é recriado no primeiro teste de cada bloco, mesmo que a combinação se repita** na passagem da rodada da noite para a rodada 5 ou para as complementares. É o que diz o algoritmo ("o primeiro teste de cada combinação").

## 28/12/2026: fase 9

- **`experimento/campanha.py` e `experimento/bateria.py`** não estão na lista de módulos da SPEC 13. O primeiro cuida do disco; o segundo decide o que rodar e quando parar. Motivo: a fase pede para separar isso de "executar um teste".
- **Quando o disco é lido:** tudo, com os hashes, a cada chamada do comando; depois, só o teste que acabou de rodar. Motivo: conferir a campanha inteira antes de cada teste gastaria tempo da noite.
- **Tentativa corrompida não conta,** nem como válida nem como inválida (REQ-E02). O programa avisa, deixa a pasta onde está e refaz o teste com o número seguinte. Arquivo a mais na pasta também é corrupção.
- **Violação de invariante bloqueia todas as baterias da campanha,** a cada chamada, porque fica no manifesto. Não há comando para desbloquear. Motivo: corrigir B, C ou o gerador já exige nova campanha (REQ-X03). A tentativa não conta como válida nem como inválida.
- **Se B, C ou k6 cair, o programa refaz o teste sozinho,** no mesmo lugar da ordem, com todos os contêineres recriados. Na terceira queda seguida do mesmo teste, a bateria para (`QUEDAS_SEGUIDAS_PARA`). Decisão do autor, em 28/12/2026. Motivo: uma falha passageira não deve encerrar a noite. Queda não olha resultado nem gasta tentativa. O limite de tempo vale também para a repetição. Cada queda fica no diário com o erro; os logs dos contêineres só sobram na terceira. O relatório da bateria (fase 11) deve mostrar as quedas por combinação.
- **Erro de disco para na hora.** Repetir não resolve.
- **`derrubar` remove também o k6.** O contêiner dele sobrevive ao `SIGKILL` do programa, e `docker compose down` não remove contêiner criado por `run`. Sem isso, ele mandaria carga durante o teste refeito.
- **Além do que o plano marca, B é recriado** na refação, no primeiro teste de cada chamada e quando o teste anterior não é da mesma combinação e rodada.
- **`posicaoNaCombinacao` conta os testes desde que B foi recriado,** e não a posição no plano. `testeAnterior` é o último concluído na mesma chamada. Motivo: REQ-N09 procura o que um teste deixa para o seguinte.
- **Refações em passadas:** todas uma vez, na ordem do plano; as que falharem de novo, em outra passada.
- **Na bateria extra, pendentes e refações rodam juntos,** na ordem do plano (REQ-E09).
- **"Ter sido chamada" (REQ-E09) é ter o evento `inicio` no `diario.jsonl`.** Conta mesmo que a bateria tenha parado logo.
- **Previsão de um teste (REQ-E08):** a maior duração na campanha; se não houver, a da preparação; se não houver, a soma da tabela 8.1, com `previsao_s`. A última é necessária porque a preparação não roda os cenários L050 a L200.
- **Interrompidos ganham um sufixo:** `<idTeste>-<tentativa>-<vez>`. Motivo: o mesmo teste pode cair mais de uma vez.

## 29/12/2026: fase 10

- **Cinco módulos novos** que não estão na lista da SPEC 13: `travas.py` (terminal, confirmação, instância única, pausa e Ctrl+C), `liberacao.py` (hash e bloqueio), `noite.py` (`./exp bateria`), `status.py` e `backup.py`. Motivo: cada um responde a uma pergunta só, e `cli.py` continua só lendo os comandos.
- **O bloqueio não olha só o hash.** Também bloqueia mudança que o git não registrou, inclusive arquivo novo. Motivo: o hash usa o commit, e uma edição sem commit no código Python não o mudaria (REQ-X03).
- **Editar só um comentário do `config.yml`** não muda o conteúdo que entra no hash (JSON canônico, REQ-F03), mas bloqueia assim mesmo: o git acusa, e o SHA-256 do arquivo está em `calibracao.json` (REQ-P01).
- **O bloqueio é conferido antes de cada teste,** e não só no começo da noite. Motivo: `gerador.js` e `compose.yml` são lidos do disco a cada teste. Leva cerca de 1 s e fica entre dois testes.
- **O que a fase 12 tem de gravar em `calibracao.json`** para as travas funcionarem: `completa` (verdadeiro só quando a preparação terminou), `x`, `commit`, `sha256` (os quatro arquivos de REQ-P01), `imagens` (os quatro IDs) e `duracaoS` (segundos por cenário, sem reinício, e `reinicio`).
- **`--motivo` é exigido** se o commit mudou desde a preparação, ou se já havia liberação com outro hash. Se mudou arquivo da medição, imagem, plano ou calibração, `liberar` recusa mesmo com motivo.
- **`liberacao.json` guarda só a última liberação.** Todas ficam no `diario.jsonl`.
- **Confirmações:** `liberar` pede `revisado`, como manda a SPEC; `bateria` pede `rodar`.
- **`preparar` já existe como comando, mas só recusa.** A fase 12 o completa. Até lá, nenhuma bateria pode rodar.
- **Instância única vale para todos os comandos,** menos `status` e `pausar`. Motivo: `ensaio` e `construir` usam os mesmos contêineres e portas, e `backup` disputaria o disco com a medição. A trava fica em `.trava`, na raiz, fora do git. O Linux a solta se o programa morrer.
- **`pausar` cria o arquivo `.pausar`,** que a bateria procura antes de cada teste. Um pedido antigo é esquecido quando outra bateria começa.
- **Docker e k6 rodam em sessão própria.** Motivo: no terminal, o Ctrl+C vai para todos os programas do grupo. Sem isso, o primeiro Ctrl+C derrubaria o k6, e o teste atual não terminaria.
- **No fim, os contêineres são removidos,** para devolver a memória. Ficam se a bateria parou por queda, por 3 inválidos ou por defeito, para se lerem os logs.
- **O limite de horas conta a partir da confirmação,** e não de quando o comando foi digitado.
- **O backup confere todos os hashes, dos dois lados, a cada vez.** Teste já gravado (`testes/`) que esteja diferente da cópia não é sobrescrito: um dos dois estragou, e a cópia pode ser o único bom. Os outros arquivos, como o diário, são atualizados. `em_andamento/` não é copiado. A linha do diário sobre o backup só vai na cópia seguinte.
- **Com uma bateria rodando, `status` só lê nomes de arquivos.** Motivo: conferir os hashes disputaria CPU e disco com o teste em andamento.
- **Falta para a fase 11:** a conferência do início da noite e a referência final entram em `noite.rodar`.

## 29/12/2026: fase 11

- **`experimento/maquina.py`** não está na lista de módulos da SPEC 13. Ele lê o computador. `conferencia.py` decide se a noite pode começar, e `relatorio.py` escreve o relatório. `scripts/windows.ps1` faz as leituras do Windows e não altera nada.
- **Item ilegível conta como falha,** com a instrução de como conferir à mão. Conferir à mão não libera a bateria: a SPEC 11.3 não dá opção para ignorar.
- **Itens que a SPEC só cita pelo nome, e como foram lidos:**
  - *Tomada e suspensão:* energia ligada, e suspensão e hibernação em "nunca" na tomada (`powercfg.exe`). O programa lê os números, e não o texto, que muda com a língua do Windows.
  - *Reinício pendente:* as duas chaves do registro que o Windows Update e a manutenção de componentes criam. `PendingFileRenameOperations` ficou de fora, porque programas comuns a preenchem sem exigir reinício.
  - *Disco:* o dos dados e o do backup, com 20 GB cada. Motivo: o disco do WSL é um arquivo que cresce, em geral dentro do C:, e o espaço livre que ele mostra não é o real.
  - *Memória:* a livre no Windows e a disponível no WSL, que tem de cobrir a soma dos limites dos contêineres. O swap tem de ser 0 (SPEC 3.4).
  - *CPU ociosa:* média de 10 s no WSL e no Windows. Um não vê o uso do outro.
  - *Contêineres:* o Docker responde e nenhum contêiner está rodando, nem de outro projeto. Na noite, os do experimento são removidos antes de conferir.
  - *Relógio:* acerto de hora do Ubuntu desligado, ritmo certo e salto de até 50 ms em 10 s. O ritmo compara dois relógios do Linux, `MONOTONIC` e `MONOTONIC_RAW`. O limite de 0,1% (`CONFERENCIA_RITMO_MAX`) é decisão desta fase; o defeito da fase 2 dava 8,3%.
- **`./exp verificar` não confere hash nem imagens,** porque roda antes de `construir` e de `preparar`. A conferência da noite confere o hash, que cobre as imagens. O resultado bom de `verificar` é "MAQUINA PRONTA", e não "PODE RODAR", que só a bateria diz.
- **A conferência roda depois da confirmação** e conta no limite de horas. Se a bateria já terminou, não há conferência. NÃO RODE conta como "ter sido chamada" (REQ-E09).
- **"Retomar no meio da noite" vale só para a mesma bateria** e só depois de uma conferência completa aprovada, com menos de 3 h. O passo 1 roda sempre.
- **A referência do fim roda se a bateria terminou ou parou no limite.** Não roda em pausa, aborto, inválidos seguidos, queda ou defeito. Fora da faixa, só avisa. Se cair ou for abortada, o fim da bateria não muda.
- **Pasta das referências:** `conferencias/<data-hora>.<idTeste>-<vez>/`, com `CONCLUIDO.json` e hashes, como os outros testes. O backup não sobrescreve cópia diferente. Na bateria extra, o uso é `ref-bextra-ini`.
- **Violação de invariante em teste de referência bloqueia todas as baterias,** como em qualquer outro (REQ-M04).
- **O que a fase 12 tem de gravar em `calibracao.json`,** além da lista da fase 10: `referencias`, com `latencia_p50_ms` (`base` em S0) e `vazao_util` (`blk` em SA1).
- **O y da referência nunca aparece em número,** nem na tela nem no relatório. Se reprovar, a mensagem diz só que menos de 99% deram certo. O p50 e a vazão útil das referências aparecem, porque a SPEC 11.4 pede.
- **O relatório tem uma seção a mais, "Interrupções",** com as quedas por combinação e cenário (pedida na fase 9).
- **O aviso de REQ-E14 soma a campanha até agora,** e não só a noite. Motivo: um inválido por noite na mesma célula também enviesaria.
- **CPU no relatório:** a maior média na janela entre os testes, como em VAL13. **Memória:** o maior pico. Entram os testes válidos e os inválidos.
- **Projeção das próximas baterias:** usa a mesma previsão de REQ-E08 (a maior duração já vista), mais a conferência e a reserva final. Tende a sobrar.
- **O relatório é gerado depois do backup,** porque mostra o resultado dele. A cópia do relatório só vai no backup seguinte. `./exp relatorio bateria N` o refaz a partir dos dados.

## 29/12/2026: fase 12

- **Módulos `calibracao.py` e `relatorio_preparacao.py`** não estão na lista da SPEC 13. `calibracao.py` diz quais testes a preparação faz e calcula x, δ, referências e durações. `preparacao.py` decide a ordem, a queda e o recomeço.
- **A preparação tem pasta e diário próprios,** em `preparacao/`, com o mesmo formato da campanha. Motivo: nenhum teste dela pode ser confundido com dado (REQ-P02), e `--do-zero` move tudo de uma vez.
- **`calibracao.json` nasce no início, com `completa` falso,** mais o commit, os hashes e os IDs das imagens. É com isso que se percebe mudança no meio (REQ-P06). O x entra depois do passo 3; o resto, no fim.
- **O projeto é conferido antes de cada teste,** como na bateria. Se mudou, a preparação para. O git também tem de estar limpo para começar, porque o commit identifica o que foi medido.
- **Máquina reprovada no passo 1 para a preparação.** A SPEC não diz se ela segue. Motivo: seriam 90 minutos de medidas suspeitas. O relatório sai com o motivo.
- **Sem as três medidas válidas de x, os passos 4 a 6 não rodam.** REQ-P05 diz que o programa segue, mas eles usam o x medido (REQ-F02). Rodar com outro x obrigaria a refazê-los.
- **`base` em S0 (passo 4) também é obrigatório para a preparação ficar completa.** Motivo: dele sai a referência de p50 da conferência da noite (REQ-P01). Os outros 13 testes do passo 4 podem ficar sem tentativa válida: vão para "fora da faixa".
- **Uma tentativa a mais por chamada** (REQ-P06) só para teste obrigatório que já gastou as duas.
- **Violação de invariante continua a parar a preparação a cada chamada.** Só `--do-zero` recomeça, depois da correção.
- **Se B, C ou k6 cair, a preparação para,** sem repetir sozinha como a bateria. Motivo: o autor está por perto. Rodar o comando de novo continua, e a queda não gasta tentativa.
- **O vigia (REQ-P04):** depois da confirmação, quem roda os passos é um processo filho. O processo do terminal só espera e segura a trava de instância única. No passo 6, o filho mata os contêineres e a si mesmo com `SIGKILL`, e o vigia cria outro, que lê tudo do disco. A SPEC diz que o vigia "é aberto por `preparar`"; aqui ele é o próprio `preparar`. Motivo: se morresse o processo do terminal, o Ubuntu devolveria a linha de comando, e o resto rodaria sem controle por Ctrl+C.
- **O vigia refaz só a queda de propósito, uma vez.** Outra morte aparece como erro. Ele espera 5 s antes (`PREPARACAO_VIGIA_ESPERA_S`), para o Docker acabar de matar os contêineres.
- **A queda ocorre na metade da carga,** pela duração do reinício medida no passo 4.
- **Consultas:** no passo 2, vão a `GET /saude` de C, como na fase 2, e C está em drenagem. No passo 3 não há consultas, porque elas não chegam a C nos testes de verdade.
- **O passo 2 não tem aquecimento.** A SPEC só o pede no passo 3, onde ele tem a mesma carga da medida (1,4x). Os dois usam o x nominal, porque o medido ainda não existe.
- **Dos registros do gerador só fica o manifesto, com as medidas.** A SPEC 8.4 manda descartar os registros.
- **x é arredondado para baixo até o inteiro.** `xReqS` é inteiro no exemplo da SPEC 7.4.
- **Relatório:** a máquina reprovada e o teste inválido que foi refeito com sucesso também aparecem na seção 0. As duas linhas de títulos das tabelas 4 e 7 do molde viraram uma. A coluna "Tempo médio de C" mostra o trecho mais distante do nominal. O teste sem tentativa válida entra na tabela com a última.
- **O relatório troca a pasta do autor por `~`,** para não levar dado pessoal.
- **A preparação não faz backup.** A SPEC só o pede na bateria. `./exp backup` já a inclui.

## 29/12/2026: fase 13

- **Empatadas que servem em cenários diferentes (SPEC 9.8, passo 2) saem todas,** sem desempate por r, consultas e recuperação. Decisão do autor, em 29/12/2026. Motivo: os piores valores viriam de cenários diferentes. O número de técnicas é comparado antes.
- **Nas recomendações, um teste `FALHOU` tira a rodada das 16 combinações naquele cenário.** Decisão do autor, em 29/12/2026: é a leitura literal de REQ-N06. Se sobrarem menos de 3 rodadas, o cenário fica sem recomendação, e a origem dele também. O mesmo vale para H11 e H12.
- **Módulos `medidas.py`, `hipoteses.py` e `recomendacao.py`** não estão na lista de `analise/` da SPEC 13. `medidas.py` cuida das rodadas comuns e da retirada de cada uma, que valem para tudo.
- **O mínimo de 3 rodadas conta antes de retirar uma.** Motivo: com 3 rodadas, cada retirada deixa 2; se o mínimo valesse ali, nada poderia ser classificado.
- **A regra do inconclusivo (REQ-N05) vale também para o efeito individual e para a contribuição.** A SPEC só fala da classe dos pares.
- **A linha de SC4 com 50% usa só as rodadas 1 a 4 em todos os pares,** inclusive nos que não têm `cb` (SPEC 9.5).
- **Contribuição com limiar de 50%: só a do `cb`.** As outras pediriam combinações que não foram medidas.
- **"Condição contrária" (SPEC 9.7) é a negação.** Se a hipótese tem várias condições, basta uma falhar para a condição contrária valer.
- **Cada condição de uma hipótese usa as suas próprias rodadas comuns.** O `n` mostrado é o da condição com menos rodadas. Com menos de 3 em qualquer uma, a hipótese fica "não avaliada".
- **H7 usa as rodadas 1 a 4 nas duas condições.**
- **Teto de H1:** sai do `config.yml` e do x medido (vagas ÷ tempo de C ÷ carga), e não do número 60 escrito na SPEC.
- **Tempo de recuperação:** mediana das rodadas, também no desempate. "Não voltou" é pior que qualquer tempo. A saída mostra em quantas rodadas a combinação voltou.
- **Desempate:** ficam as que estão a no máximo 0,05 (ou 5 s) da melhor, e não uma comparação de duas em duas. Motivo: em cadeia, A empataria com B, e B com C, sem A empatar com C.
- **Confiança olha só a escolha** (REQ-N13, passo 5). Se a escolha não muda, mas o número de cenários em que ela serve muda, a confiança continua alta.
- **A matriz do teste de aceite da recomendação:** a SPEC 11.2 só traz `base` e conjunto. As outras 14 combinações foram completadas em `testes/campanha_sintetica.py` com os valores da SPEC 1.1 e 9.5.
- **`analise/tabelas.py` escreve 7 CSVs:** medidas, efeitos, pares, contribuições, hipóteses, combinações e recomendações. Ainda não há comando: `./exp analisar`, com REQ-N12, é da fase 14.
- **Falta para a fase 14:** montar a Tab. 5 no molde da SPEC. As colunas "Por quê" e "Condição de calibração" ainda não existem. As outras saem de `recomendacoes.csv` e `combinacoes.csv`.

## 29/12/2026: fase 14

- **Pastas:** a análise completa vai para `saida/analise/`, e a parcial, para `saida/parcial/`. Motivo: uma nunca se mistura com a outra.
- **Formato:** cada figura sai em PDF, PNG e CSV. Cada tabela sai em CSV. Os textos estão em `figuras.md`, `tabelas.md` e `apendice.md`.
- **Módulos:** `tabelas.py` agora tem as Tab. 1 a 6, como na SPEC 13. O que ele fazia na fase 13 foi para `calculos.py`. `apendice.py` e `analisar.py` não estão na lista da SPEC.
- **As afirmações (AFn) ficam no texto que acompanha a figura,** e não dentro da imagem. Motivo: a banca não conhece esses códigos, e a imagem vai para a monografia.
- **Tab. 6 cita só AF17 na conferência de REQ-Q01.** A SPEC diz "todas". Se valesse assim, toda AF teria saída por causa dela, e a conferência nunca falharia.
- **Menos de 3 rodadas:** a figura ou a célula fica vazia, com aviso. É a regra de REQ-N06, aplicada também ao que só descreve.
- **Rodadas comuns também nas tabelas e figuras descritivas.** Um `FALHOU` tira a rodada das 16 combinações naquele cenário (Fig. 2 e 6, Tab. 1, 2 e 4).
- **Fig. 0 e Fig. 4 usam grupos de 5 s,** os mesmos do tempo de recuperação. Linha: média das rodadas. Faixa: mínimo e máximo.
- **Fig. 4 tem um painel por combinação.** Motivo: `adm`, `blk` e conjunto devem quase coincidir, e uma curva esconderia a outra.
- **Fig. 1 usa só as rodadas 1 a 4,** também em 0,8x e 1,5x (REQ-N08).
- **Fig. 5 mostra SC4 com 50% só para o `cb`.** É a única contribuição que se mediu com esse limiar.
- **Tab. 2 e Tab. 3 comparam 30% e 50% só nas rodadas 1 a 4,** dos dois lados. A média de 30% na Tab. 2 pode diferir da principal, que usa as 5.
- **Tab. 5, "Por quê":** só junta o que já foi classificado: o efeito de cada técnica sozinha, a classe dos pares dentro da combinação e a contribuição no conjunto. Não há texto interpretado.
- **Tab. 5, "Condição de calibração":** os parâmetros usados e, para `adm` e `blk`, o teto N < X·T da SPEC 7.3, no cenário mais apertado. X é o x medido; em SC1, vagas ÷ tempo de C. T é o *timeout* de resposta.
- **REQ-N14:** todo resultado com `cb` leva "abaixo da taxa de erro", "acima da taxa de erro" ou "sem erro injetado em C". Vale também para os CSVs, na coluna `limiar_e_erro`. Assim o texto não afirma o limiar errado em outro cenário.
- **REQ-N07:** "noite" é a bateria. Se a conferência se repetiu, vale a média. A referência do início e a do fim são comparadas em separado.
- **REQ-N09:** só a matriz. O quarto é o do plano, nas rodadas 1 a 4; a rodada 5 vem depois e tem linha própria. Refações também têm linha própria, porque rodam no fim da noite. Um teste deixado para a bateria extra continua no quarto do plano. "Cenário anterior" é "B recriado" no primeiro teste depois de cada reinício.
- **REQ-N12:** com a campanha terminada, `--parcial` não muda nada. Parcial: a marca vai no nome do arquivo, na primeira coluna dos CSVs, no título dos textos e atravessada nas figuras.
- **Só os CSVs são iguais byte a byte.** É o que REQ-N11 pede. PDF e PNG não foram comparados.
- **Falta decidir (fase 15):** a SPEC 2.1 liga AF2 à "vazão de C" e AF13 à "latência", mas a 9.9 não as põe em nenhuma saída. A p50 dos sucessos entrou na Tab. 3. A vazão de C não aparece; o mais próximo é `pressao`, em `medidas.csv`.

## 29/12/2026: fase 15

- **`docs/cobertura.md`** junta a tabela dos 93 REQ, as divergências, as propostas para o `COMECE_AQUI.md` e o que não foi verificado. Motivo: o autor decide tudo em um lugar só.
- **REQ-I02 e REQ-I04 ganharam teste em contêiner.** Antes, só C era conferido em 127.0.0.1, e os ajustes do PostgreSQL não eram conferidos.
- **Divergências 1 a 11 de `docs/cobertura.md`:** decisão do autor, em 29/12/2026, antes de qualquer dado. Aceitas como estão, menos a nº 1.
- **Vazão de C (divergência 1, AF2):** entra na Tab. 1, em S0 e SC1. É o número de atendimentos que C terminou na janela da coorte, por segundo, sem os da drenagem. A SPEC 9.2 não a define. Motivo da conta: é a mesma da capacidade x na preparação. Isto fecha o "falta decidir" da fase 14.
- **A coluna `medida` em `tab1.csv`** separa y da vazão de C.
- **`COMECE_AQUI.md` corrigido** em sete pontos, com o aval do autor. A lista está em `docs/cobertura.md`.

## 30/12/2026: README para a banca

- **`README.md` na raiz,** a pedido do autor, para a banca navegar no projeto. A SPEC 13 não o lista. Ele resume e aponta; em caso de diferença, vale a SPEC.
- **A ligação entre perguntas (P0 a P8) e hipóteses** no README foi deduzida das tabelas da SPEC 1 e 2.1. A SPEC não a traz pronta.
- **A falha total de C continua fora,** por decisão do autor, antes de qualquer dado. Motivos: y = 0 em todas as combinações; todas empatariam, e a regra da SPEC 9.8 escolheria a `base`; SC1 já exercita parte do mecanismo. Custo aceito: não se mede se `cb` libera as vagas de `adm` quando C não responde.
- **Os motivos dos limites, na seção 9 do README,** vêm da SPEC quando ela os traz. Os de falhas simultâneas, C simulado, uma só dependência, fila do Tomcat, falhas independentes e número de repetições foram redigidos agora, porque a SPEC só declara o limite.

## 30/12/2026: correções da revisão geral, antes da preparação

- **Conexões presas no Linux (SPEC 8.2, passo 5):** a espera do fim do teste agora conta também os soquetes para a porta 18080 em `SYN-SENT` ou `FIN-WAIT-1`. Motivo: em SA1 sem limitador, B chega ao teto de 8.192 conexões e não vê o excesso. O teste saía inválido (VAL10), r saía menor, e o teste seguinte recebia os atrasados. A frase da SPEC foi completada com o aval do autor. Nenhum parâmetro mudou.
- **A leitura dos soquetes vem antes da de B.** Motivo: uma conexão que sai do Linux entre as duas leituras já aparece em B.
- **Falha passageira repete o teste:** `RuntimeError`, `CalledProcessError` e `HTTPException` contam como queda (REQ-E04), até 3 seguidas. `ValueError` e `KeyError` continuam a parar o programa, porque indicam defeito de código.
- **`./exp analisar` avisa, e não recusa,** se `config.yml`, `experimento/criterios.py` ou `calibracao.json` não são os da campanha. O aviso sai na tela e no alto de `figuras.md`, `tabelas.md` e `apendice.md`. Commit diferente não avisa, porque a análise pode ser corrigida depois da coleta. O apêndice mostra x, δ, commit e hash.
- **VAL09 e VAL12 ficam como estão.** VAL09 aceita chamadas a mais em C, e VAL12 não vê amostras de B e C que parem antes do fim. Não há causa conhecida para nenhum dos dois. Na preparação, conferir no `manifesto.json` que VAL09 é 0, e não negativo: o relatório só mostra o maior.
- **Bulkhead sob a admissão e AF13:** os limites não mudam. O texto declara (`para_o_texto.md`).

## 30/12/2026: painel de progresso (REQ-X06)

- **A SPEC ganhou o REQ-X06 e a biblioteca `rich`,** a pedido do autor. Motivo: a biblioteca cuida do rodapé e das mensagens que rolam acima dele. Ela traz `markdown-it-py` e `mdurl`.
- **Os contêineres são lidos só pelo coletor.** O painel lê o fim da lista que ele já enche. Motivo: nenhuma leitura nova durante a medição. Por isso, fora da carga, aparece "so na carga".
- **A máquina vem de `/proc/stat` e `/proc/meminfo`,** uma vez por segundo. O C: é lido uma vez, ao abrir. O disco do WSL não aparece, porque o tamanho dele é só um teto.
- **A thread do painel se fixa na CPU do orquestrador.** Motivo: a afinidade é de cada thread, e a do teste só muda durante o teste.
- **O painel mostra uso de CPU e memória, mas nem y nem r** (SPEC 11.4). Uso alto pode sugerir colapso de uma combinação. Nenhuma decisão da campanha usa esses números.
- **O k6 parte com `docker compose --progress quiet`.** Motivo: o aviso "Created" do compose saía por cima do painel. Os erros continuam a aparecer.
- **Prova de que o painel não interfere (31/12/2026):** seis ensaios seguidos, com a máquina livre, na ordem sem, com, com, sem, sem, com. O terminal era o mesmo, e só o painel mudava. Os 36 testes foram válidos (`saida/ensaio/20261231-125307` a `20261231-132302`).

  | p99 do atraso de envio, em ms (limite de VAL02: 50) | com painel | sem painel |
  |---|---|---|
  | SA1, a maior carga (6 testes de cada) | 1,66 a 1,69 | 1,69 a 4,94 |
  | todos os cenários (18 testes de cada) | 1,63 a 2,50 | 1,66 a 4,94 |
  | maior lacuna do coletor | 1.006 | 1.001 |

- **O p99 em SA1 às vezes sobe para perto de 5 ms, e o painel não é a causa.** Um ensaio anterior com painel (`20261231-000221`) deu 5,17 e 5,23 ms, e por isso a prova foi refeita. A mesma alta apareceu sem painel (`20261231-131703`: 4,27 e 4,94 ms). A origem não foi achada; parece variação da máquina. São poucas execuções: mostram que não há efeito grande, e não que o efeito é zero.
- **A conta da `bateria` e da `preparar` sai do disco a cada teste.** Motivo: teste inválido volta para a fila, e uma bateria retomada não começa do zero (REQ-E02). O tempo que falta usa a mesma previsão de REQ-E08, mais a reserva final. Se passar do limite, o painel diz "para no limite". As referências não entram na conta de testes.
- **O aviso do Ctrl+C aparece dentro do painel.** Motivo: escrito direto no terminal, o painel o apagaria no segundo seguinte. Sem painel, vai para o terminal, como antes.
- **O vigia da `preparar` devolve o cursor do terminal** quando o processo morre com um sinal. Motivo: o painel o esconde, e o `SIGKILL` do passo 6 não deixa desfazer isso. O último desenho do painel fica na tela.
- **`construir` guarda a saída do `mvn` e do `docker` e só a mostra se falhar.** Motivo: o docker desenha a própria barra e estragaria o painel.
- **`status`, `pausar` e `liberar` não têm painel,** porque não são demorados.
- **`preparar` e `bateria` com o painel foram provados só com execução simulada.** Motivo: só o autor roda esses comandos. O caminho de cada teste é o mesmo do `ensaio`.
