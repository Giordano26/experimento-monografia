# Hipóteses

Cópia da tabela da SPEC 1.1 (REQ-H01). Registradas antes de qualquer execução. Este arquivo não muda depois da liberação.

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
