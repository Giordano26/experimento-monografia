# Validação do gerador (REQ-A09)

Medido em 28/12/2026, às 13:27, com o relógio do WSL já corrigido (`docs/ambiente.md`).
Para repetir (~2 min, com o computador livre): `.venv/bin/pytest -q testes/test_gerador.py`.

**Como:** k6 no contêiner de produção, direto em C, também em contêiner, em modo de drenagem. São 30 s a 0,8x e 60 s a 2,0x (566 pagamentos/s), mais 20 consultas/s, com x = 283. Computador sem uso: carga do WSL abaixo de 0,5 e CPU do Windows em 5%, lida uma vez, logo depois.

## Critérios

| Medida | Valor | Limite |
|---|---|---|
| Pagamentos de -30 a 0 s | 6.801, esperado 6.792 (+0,11 desvio) | ±3 desvios |
| Pagamentos de 0 a 60 s | 33.899, esperado 33.960 (-0,33 desvio) | ±3 desvios |
| Consultas de -30 a 0 s | 599, esperado 600 (-0,04 desvio) | ±3 desvios |
| Consultas de 0 a 60 s | 1.181, esperado 1.200 (-0,55 desvio) | ±3 desvios |
| Intervalo médio a 2,0x | 1,770 ms, esperado 1,767 ms (+0,2%) | ±5% |
| Coeficiente de variação dos intervalos planejados | 0,998 | 1 ± 5% |
| Atraso de envio a 2,0x, p99 | 2,1 ms | 50 ms |
| Latência do k6 menos `fim − chegada` em C, mediana | 0,86 ms | 5 ms |

## Outras medidas

| Medida | Valor |
|---|---|
| Registros | 42.480 de 42.480 envios, todos com HTTP 200 |
| Usuários virtuais | 3.623 |
| Atraso de envio a 2,0x, p50 e máximo | 0,5 ms e 38,4 ms |
| Memória máxima do contêiner do k6 | 1.118 MB de 2.048 |
| CPU do k6 a 2,0x | 13% da cota |
| Variação do deslocamento do relógio | 0,003 ms |
| Desalinhamento entre A e C, pela conta de REQ-A08 | 0,52 ms |
| Destino que nunca responde, 200/s por 10 s | atraso p99 de 5,7 ms, máximo de 21,2 ms |
| Desistência nesse destino | de 4.999 a 5.022 ms depois do planejado |

O desalinhamento de ~0,5 ms é o esperado: o k6 anota em ms inteiros, arredondados para baixo.

## O que o k6 enviou não é Poisson exato

O coeficiente de variação dos intervalos **enviados** foi 1,149; na execução anterior, 1,111. Fica fora de 1 ± 5%. O autor decidiu que o critério vale para os planejados (`docs/decisoes.md`), depois de ver o primeiro valor. As causas:

- anotação em ms inteiros: sozinha, leva 0,998 a 1,023;
- variação de ~1 ms em cada envio: sem os segundos com pausa, o valor é 1,084;
- pausas curtas do k6: duas nesta execução, de até 38 ms. Atingiram 287 dos 33.899 pagamentos.

A latência conta do instante planejado. Por isso, esses atrasos aparecem na medida, em vez de sumir.
