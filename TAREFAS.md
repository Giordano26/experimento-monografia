# Tarefas

Dezesseis fases (0 a 15), em ordem. Uma por vez. Não avance sem o autor mandar.

**Vale para todas:** testes antes do código; `mvn -q verify` e `.venv/bin/pytest -q` verdes; commit; resumo final com o que foi feito, o que foi executado e o que ficou em aberto. "SPEC 12" são os testes de aceite.

---

## Fase 0. Prova das versões e esqueleto
**Objetivo:** descobrir cedo se as peças funcionam juntas. A spec não pôde compilar isto.
**REQs:** V01, V02, V03, I01, I02, I03, I04, I05, H01, T02, T06.
**Comando entregue:** `./exp construir`.

Fazer:
1. Esqueleto do repositório (SPEC 13), `git init`, `.gitignore`, `config.yml` (cópia exata da SPEC 10), `docs/hipoteses.md` (cópia da 1.1), `docs/decisoes.md` com o registro da SPEC 9.8.
2. `.venv`, `requirements.lock` e o script `./exp` executável, que usa o `.venv` sozinho.
3. `pom.xml` com dois módulos: `gateway` (Spring Boot 4.1.4 + Resilience4j 2.4.0) e `adquirente` (sem Spring).
4. `compose.yml` com PostgreSQL 18.7 em `tmpfs` (em `/var/lib/postgresql`, o caminho da imagem 18), rede do host, CPU, memória e usuário por contêiner.
5. Projeto mínimo em `gateway/`: sobe com Tomcat, conecta no banco, tem a classe `CadeiaDeProtecao`.
6. Imagem do k6: conferir se `grafana/k6:2.4.0` existe e mostrar `k6 version` dentro dela. Conferir também `eclipse-temurin:21-jre-noble`. Se alguma não existir, propor alternativa da mesma família.
7. `docs/ambiente.md`: versões exatas e *digest* das imagens. `scripts/` com o arquivo de sysctl.

**Testes antes:**
- ordem das camadas: duas falhas e um sucesso dão 2 falhas e 1 sucesso no circuit breaker;
- `BulkheadFullException` não conta como sucesso nem falha, devolve a permissão no semiaberto e não é repetida;
- exceção não repetível sai do retry com o mesmo tipo;
- 3 tentativas significam 3 chamadas; esperas entre 50-151 ms e 100-301 ms.

**Pronto quando:** os testes passam; o contexto do Spring sobe; os contêineres recebem os limites pedidos (mostrar `docker inspect`); `./exp construir` termina bem em pasta limpa.
**Não fazer:** API completa, técnicas ligadas por profile, orquestrador.
**Se falhar:** se as versões não funcionarem juntas, pare e traga o erro e uma proposta. Não troque versão sozinho.

---

## Fase 1. Sistema C
**REQs:** C01, C02, C03, C04, C05, C06, C07, C08, C09.

**Testes antes** (SPEC 12): cobrança mesmo com desistência; não limita antes das vagas (17.000 chamadas, no contêiner); não atrasa a resposta (mediana ≤ 112 ms); lentidão de rede preserva a capacidade. Mais:
- média e coeficiente de variação de 100.000 sorteios a ±1%;
- 30 vagas e 105 ms, saturado por 30 s: vazão entre 262 e 290/s;
- agenda: antes, durante e depois do trecho, e também em modo de drenagem;
- `/zerar` desliga a drenagem;
- mesma semente, mesma sequência de falhas;
- em modo `rede`, `fim_ns − inicio_ns` não inclui o atraso;
- `nanoTime` de um contêiner Java e `monotonic_ns` do Python diferem menos de 50 ms, já contado o tempo da chamada.

**Pronto quando:** os testes passam e o CSV exportado tem as colunas da SPEC 7.4. Mostrar memória e maior lacuna com 17.000 chamadas retidas.
**Não fazer:** Spring em C, painel, persistência em disco, configuração além da SPEC.

---

## Fase 2. Sistema A: lista de chegadas e k6
**REQs:** A01, A02, A03, A04, A05, A06, A07, A08, A09, G05.

Partir do esqueleto da SPEC 6. A lista e a conversão são em Python; o k6 só espera, envia e anota.

**Testes antes** (SPEC 12): modelo aberto com destino que não responde; mesmas chegadas para combinações diferentes. Mais:
- contagem por trecho a ±3 desvios de Poisson; nenhuma chegada fora do trecho;
- desistência em 5 s do instante planejado;
- toda linha da lista tem um registro, e só um;
- cada caso de `resultado` (REQ-A06);
- conversão para `_ns` com dados sintéticos, inclusive com salto do relógio.

**Pronto quando:** `docs/gerador.md` tem os números de REQ-A09, medidos contra C em contêiner. Mostrar o atraso p99 e a memória máxima. Se o computador estiver em uso, dizer.
**Não fazer:** métrica, limiar ou painel do k6; repetição.

---

## Fase 3. Gateway sem técnicas
**REQs:** B01, B02, B03, B04, B05, B06, B07, B09, T05.

**Testes antes** (SPEC 12): sem repetição escondida; sem limite escondido; falha ao conectar é "não cobrado"; admin responde com B saturado. Mais:
- tabela de respostas da SPEC 5.3, linha a linha, para os casos sem técnica;
- conexão derrubada por C depois do envio vira `DESCONHECIDO`;
- pool HTTP esgotado vira `C_INACESSIVEL`;
- nenhuma conexão do banco em uso enquanto C atende.

**Pronto quando:** todos passam, inclusive `GET /config` com os valores efetivos.
**Não fazer:** técnicas.

---

## Fase 4. Técnicas
**REQs:** T01, T03, T04, B08. Rever T02 e T06 com o gateway de verdade.

**Testes antes** (SPEC 12): recusa na admissão sem efeito; sem resposta não se repete; ordem das camadas; bulkhead cheio não repete nem conta; semiaberto devolve a permissão; zerar não deixa resíduo; 409 ao zerar com algo em andamento. Mais:
- as 16 combinações sobem, e `GET /config` mostra só as técnicas pedidas;
- sem o profile, a camada não existe (não é "limite infinito");
- a 21ª requisição na espera da admissão é recusada na hora; a da espera é recusada em ~100 ms.

**Pronto quando:** todos passam.
**Não fazer:** ajustar parâmetro.

---

## Fase 5. Consulta
**REQs:** M02. Cobre `GET /pagamentos/{id}` (SPEC 5.3) com o fluxo de consultas (A03).

**Testes antes:** passa pela admissão; não chama C; lê `consulta-fixa`; responde no prazo com o bulkhead cheio.
**Pronto quando:** `a_consultas` é gravado e a métrica sai em um teste curto.
**Regra de corte:** se esta fase travar o projeto, avise o autor. Sem ela, cai a hipótese H3, e as consultas saem do desempate da SPEC 9.8.

---

## Fase 6. Executar um teste
**REQs:** E01, F01, F02, G04.
Cobre SPEC 8.2 e 7.4: passos, recriação e aquecimento de B, agenda de C, k6, drenagem, exportação, manifesto e coletor de recursos (cgroups e deslocamento do relógio, 1 amostra/s).

**Testes antes** (SPEC 12): drenagem não muda a contagem. Mais: chave desconhecida ou ausente no `config.yml` é erro; nomes de pasta; `GET /config` diferente do pedido interrompe.
**Pronto quando:** um teste curto de `base` e outro do conjunto em SC1 gravam os 8 arquivos e o manifesto, com o usuário do autor como dono.
**Não fazer:** julgar validade, campanha, relatórios.

---

## Fase 7. Validade, reconciliação e métricas
**REQs:** M01, M04.
**Comando entregue:** `./exp ensaio`.
Cobre SPEC 8.6 (VAL01 a VAL14), 9.1 e 9.2.

**Testes antes** (SPEC 12): reconciliação com violações plantadas (1, 1 e 2); relógios alinhados; o colapso é válido; validade não depende de y nem de r. Mais: cada critério VAL01 a VAL14 com um caso que passa e um que falha; tempo de recuperação com volta imediata, volta tardia e sem volta.
**Pronto quando:** `./exp ensaio` roda e a reconciliação fecha. Mostrar a tabela de categorias, o atraso de envio e o desalinhamento entre A e B.
**Não fazer:** relaxar critério para o ensaio passar.

---

## Fase 8. Planejador
**REQs:** G01, G02, G03.

**Testes antes:** SHA-256 de referência; 636 testes e 159 por bateria; cada combinação e cenário da matriz 5 vezes; complementares 4 vezes; cada combinação uma vez em cada quarto; cada técnica em 2 das 4 de cada grupo.
**Pronto quando:** o hash confere. Se não conferir, siga o algoritmo da SPEC 8.4 passo a passo; não mude o valor de referência.

---

## Fase 9. Campanha: gravação, queda e retomada
**REQs:** E02, E03, E04, E05, E06, E07, E08, E09, E13.

Separe "o que fazer" (máquina de estados) de "executar um teste" (fase 6). Aqui tudo usa um **executor simulado**.

**Testes antes** (SPEC 12): 40 quedas com `SIGKILL`; limite da bateria. Mais:
- arquivo corrompido depois de concluído é detectado e dito;
- inválido vai para o fim da fila; 3 inválidos viram `FALHOU`; 3 seguidos param;
- violação de invariante para a bateria e impede continuar;
- bateria extra roda só o que falta.

**Pronto quando:** todos passam. Mostrar a contagem após as quedas.
**Não fazer:** rodar bateria de verdade.

---

## Fase 10. Comandos e travas
**REQs:** E10, E11, E12, F03, X01, X03, X04, X05.
**Comandos entregues:** `./exp liberar`, `bateria`, `pausar`, `status`, `backup`.

**Testes antes** (SPEC 12): baterias bloqueadas. Mais:
- hash muda se mudar um byte de qualquer item de REQ-F03;
- com `liberacao.json` presente, `construir` recusa;
- duas instâncias ao mesmo tempo: a segunda recusa;
- Ctrl+C uma e duas vezes;
- backup confere os hashes, e falha de backup não apaga nada;
- sem terminal interativo, `preparar`, `liberar` e `bateria` recusam; `liberar` só aceita `revisado`;
- `status` em cada situação diz a próxima ação.

**Pronto quando:** todos passam, com executor simulado.

---

## Fase 11. Verificação, conferência da noite e relatório da bateria
**REQs:** E14. Cobre SPEC 11.3 e 11.4.
**Comandos entregues:** `./exp verificar`, `./exp relatorio bateria N`.

**Testes antes:** relatório da bateria não contém y nem r por combinação; dois inválidos na mesma combinação e cenário geram aviso; conferência com cada item falhando dá NÃO RODE; item ilegível dá NÃO RODE; retomada com conferência de menos de 3 h só faz o passo 1.
**Verificação do Windows a partir do WSL:** `powercfg.exe` e `powershell.exe`. Se não der para ler um item, ele conta como falha, com instrução de como conferir à mão.
**Pronto quando:** `./exp verificar` roda na máquina do autor, e um relatório sintético é mostrado a ele.

---

## Fase 12. Preparação
**REQs:** X02, P01, P02, P03, P04, P05, P06. Cobre SPEC 11.1 e 11.2.
**Comandos entregues:** `./exp preparar`, `./exp relatorio preparacao`.

**Testes antes** (executor simulado): cada passo retoma de onde parou; `plano.csv` nasce no início; relatório com dados sintéticos comparado ao molde; "fora da faixa" aparece no topo; a palavra "aprovado" não aparece como veredito; x fora de 262,5 a 290 não ajusta nada; o vigia refaz a chamada após o `SIGKILL`; teste inválido é refeito uma vez; faltando uma medida, a preparação fica incompleta e `liberar` recusa; `--do-zero` move e não apaga, e recusa com `liberacao.json`; commit mudado no meio exige `--do-zero`; violação de invariante gera relatório "INCOMPLETA".
**Pronto quando:** todos passam e o relatório sintético é mostrado ao autor.
**Não fazer:** rodar `preparar`.

---

## Fase 13. Análise I: classificação, hipóteses, recomendação
**REQs:** N01, N02, N03, N04, N05, N06, N08, N13. Cobre SPEC 9.3 a 9.8.

Crie um gerador de campanha sintética **em `testes/`**, com valores inventados óbvios, para testar sem dado real.

**Testes antes** (SPEC 12): os 11 casos de classificação; troca de i por j em 10.000 sorteios; recomendação por cobertura. Mais: inconclusivo ao retirar uma rodada; rodada faltante sai dos dois lados; cada hipótese com um caso confirmado, um refutado e um inconclusivo, e H12 também "em parte"; recomendação com cada desempate e com empatadas que servem em cenários diferentes.
**Pronto quando:** com a campanha sintética, saem as classes, os vereditos e as recomendações em CSV.
**Não fazer:** figura.

---

## Fase 14. Análise II: figuras, tabelas e apêndice
**REQs:** N07, N09, N10, N11, N12, N14, Q01. Cobre SPEC 9.9.
**Comando entregue:** `./exp analisar`.

**Testes antes:** toda figura cita AF, e toda AF tem saída; SC4 tem duas linhas na Fig. 3; exceção na mesma linha da recomendação; frase proibida de REQ-N14 não aparece; duas execuções iguais byte a byte nos CSVs; recusa sem `--parcial`.
**Pronto quando:** com a campanha sintética, saem as 7 figuras (0 a 6), as 6 tabelas e o apêndice. Mostrar as imagens ao autor.
**Não fazer:** texto interpretativo automático além do que a SPEC pede.

---

## Fase 15. Revisão final antes da preparação
Fazer:
1. Tabela REQ → teste ou verificação → situação, em `docs/cobertura.md`. Todo REQ da SPEC aparece.
2. Reler a SPEC inteira e listar divergências do código.
3. Rodar todos os testes e `./exp ensaio` em repositório limpo.
4. Conferir que todo comando do `COMECE_AQUI.md` existe e funciona. Propor correções de texto.
5. Listar tudo que **não** foi possível verificar.

**Pronto quando:** nenhum REQ sem cobertura e nenhuma divergência sem decisão do autor. A partir daqui quem roda é ele.
