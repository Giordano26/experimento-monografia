"""Criterios fixos da SPEC 8.6, 9 e 11 que nao tem chave no config.yml (SPEC 10).

Cada constante leva o numero da secao. Entram nas fases que as usam.
"""

AQUECIMENTO_MULTIPLO = 0.8  # SPEC 7.1 e 10: o aquecimento e sempre a 0,8x

# SPEC 8.6: validade de um teste
VAL02_ATRASO_P99_MS = 50
VAL02_ATRASO_MAX_MS = 1000
VAL03_JANELA_S = 15
VAL03_SUCESSO_MIN = 0.98
VAL05_ERRO_MIN = 0.02
VAL05_VAL06_DESVIOS = 3
VAL05_VAL06_CHAMADAS_MIN = 100
VAL06_TEMPO_MIN = 0.03
VAL08_ESPERA_BANCO_MAX = 0.01
VAL09_INACESSIVEL_MAX = 0.001
VAL11_RELOGIO_MAX_MS = 50  # tambem em REQ-A08
VAL11_LACUNA_MAX_S = 2
VAL12_LACUNA_MAX_MS = 600
VAL13_CPU_MAX_PCT = 85  # em B, o mesmo valor so gera alerta
VAL14_DIFERENCA_MAX = 0.05
VAL14_DIFERENCA_MAX_THREADS = 2

# SPEC 8.5: execucao da bateria. Decisao do autor, porque a SPEC nao fixa (docs/decisoes.md, fase 9)
QUEDAS_SEGUIDAS_PARA = 3

# SPEC 11.3 e 11.4: conferencia da noite e relatorio da bateria
CONFERENCIA_VALE_H = 3
CONFERENCIA_RITMO_MAX = 0.001  # o defeito do WSL dava 0,083. A SPEC nao fixa (docs/decisoes.md, fase 11)
RELATORIO_MEMORIA_MAX_PCT = 85
RELATORIO_INVALIDOS_AVISO = 2  # na mesma combinacao e cenario (REQ-E14)

# SPEC 9.2: metricas
POOL_CHEIO_THREADS = 190
RECUPERACAO_GRUPO_S = 5
RECUPERACAO_GRUPOS_SEGUIDOS = 3
RECUPERACAO_SUCESSO_MIN = 0.95

# SPEC 11: ./exp ensaio
ENSAIO_COMBINACOES = ("base", "adm+blk+cb+rt")
ENSAIO_CENARIOS = ("S0", "SA1", "SC1")
ENSAIO_ETAPA_S = 10  # aquecimento, janela e volta
ENSAIO_VAL03_JANELA_S = 5
