# Perguntas difíceis que a banca pode fazer

Saíram da revisão geral de 30/12/2026, antes da preparação. A resposta é a que o projeto sustenta **hoje**, sem dados da campanha. Valor marcado com [SIM] é previsão da simulação, e não resultado. Rever cada resposta quando houver dados.

1. **O bulkhead alguma vez agiu no conjunto completo?**
   Não, e não poderia. A admissão está por fora e já limita a 40; cada pagamento faz uma chamada a C por vez. O bulkhead só recusaria a 41ª. Ele só age sob a admissão com `adm@60` e `adm@80`. (SPEC 5.2)
2. **H2, H4, H11 e H12 não são só a lei de Little?**
   Em boa parte, sim, e a SPEC admite (7.3; 14, item 3). O dado confirma que o sistema real segue a conta. A contribuição está em H6, H7 e H9.
3. **Você escolheu 30% para o circuit breaker parecer ruim?**
   Foi escolhido para expor a interação com o retry, e isso está declarado. SC4 também roda com 50%, com o mesmo destaque (Fig. 3, Tab. 3). A falha total de C, que mais o favorece, não foi medida.
4. **Onde há *pool* cheio sem perda?**
   Há para o limite da admissão (Tab. 3). Para as 200 threads, as saídas não mostram esse caso. Por isso o texto deve falar em "limite de concorrência cheio".
5. **Em SC4, `cb+rt` é "prejuízo", mas I é positivo. Qual vale?**
   Os dois, porque respondem a perguntas diferentes. A classe compara o par com a `base`. I compara com a soma dos efeitos. Dois prejuízos grandes não se somam, porque y não desce de zero.
6. **Cinco repetições provam o quê?**
   Não provam significância, e isso está declarado (REQ-N04). Mostram diferença maior que δ e estável ao retirar uma rodada.
7. **Por que confiar em δ, se veio de duas células medidas em seguida?**
   Resposta parcial. Ele tem piso de 0,05, e o apêndice compara as noites. As 4 duplas de combinações que se comportam igual (pergunta 1) dariam outra conferência do ruído, mas nenhuma saída faz essa conta.
8. **`blk+rt` ganha de `adm+rt` em SC4 por quanto?**
   Previsto: 0,76 contra 0,69 [SIM], ou 0,07 para δ de 0,05. Se δ subir além disso, as duas servem, e o desempate decide.
9. **Você viu a simulação, mudou a regra de recomendação e depois registrou as hipóteses?**
   Sim. A mudança veio antes de qualquer dado e está declarada (SPEC 9.8; 14, item 13).
10. **Em SA1, a `base` perde 98% ou só atrasa?**
    y só conta sucesso até 1 s. A resposta que chega depois conta como perda. A Fig. 2 separa "sucesso tardio" de "sem resposta". O texto precisa dizer que y depende desse prazo.
