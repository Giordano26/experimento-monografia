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
