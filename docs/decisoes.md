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
