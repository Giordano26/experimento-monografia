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
