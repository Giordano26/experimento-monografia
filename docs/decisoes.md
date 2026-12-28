# Decisões

Toda decisão que a SPEC não fixou, ou que muda algo já decidido, com o motivo.

## 28/12/2026: troca da regra de recomendação por origem (SPEC 9.8)

- **Regra antiga** (até a versão 1.0-rc1): por origem, escolher a combinação de menor "maior arrependimento".
- **Regra nova:** escolher a que serve em mais cenários da origem (cobertura).
- **Quando:** antes de qualquer dado, mas **depois** de ver a simulação.
- **Motivo:** na simulação, a regra antiga recomendaria `base`, sem proteção nenhuma, para falhas de saída. O arrependimento absoluto dá pouco peso ao colapso de SC1, em que o máximo possível é 0,27.
- **O que se faz com isso:** declarar na monografia (SPEC 14, item 13). O passo 4 de REQ-N13 mantém à vista o número da regra antiga.
