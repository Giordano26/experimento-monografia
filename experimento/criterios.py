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

# SPEC 11.1: preparacao
PREPARACAO_GERADOR_MULTIPLO = 2.0  # passo 2; em x nominal, porque o x ainda nao foi medido
PREPARACAO_GERADOR_S = 60
PREPARACAO_X_MULTIPLO = 1.4  # passo 3
PREPARACAO_X_AQUECIMENTO_S = 15
PREPARACAO_X_S = 60
PREPARACAO_COMBINACOES = ("base", "adm+blk+cb+rt")  # passo 4
PREPARACAO_GRUPOS = (("blk", "SA1"), ("blk+rt", "SC4"))  # passo 5
PREPARACAO_REPETICOES = 3  # passos 3 e 5
PREPARACAO_TENTATIVAS = 2  # por teste: a primeira e uma refacao (REQ-P05)
PREPARACAO_VIGIA_ESPERA_S = 5  # para o Docker acabar de matar tudo. A SPEC nao fixa (docs/decisoes.md, fase 12)

# SPEC 11.2: relatorio da preparacao
RELATORIO_CPU_B_SA1_MAX_PCT = 70
RELATORIO_Y_DIFERENCA = 0.10
Y_PREVISTO = {  # [SIM]
    "base": {"S0": 1.00, "SA1": 0.02, "SA2": 0.33, "SC1": 0.00, "SC2": 1.00, "SC3": 0.90, "SC4": 0.60},
    "adm+blk+cb+rt": {"S0": 1.00, "SA1": 0.67, "SA2": 0.90, "SC1": 0.26, "SC2": 0.25, "SC3": 1.00, "SC4": 0.05}}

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

# SPEC 9.6 e 9.7: comparacoes e hipoteses
RODADAS_MIN = 3  # REQ-N06
H0_POOL_CHEIO_MIN = 0.90
H0_POOL_CHEIO_MAX_SEM_FALHA = 0.05
H3_CONSULTAS_MIN = 0.95
H3_DIFERENCA = 0.05
H8_REDUCAO_DE_R = 0.05
H9_VOLTAS_DA_BASE_MAX = 1  # rodadas
H9_LIMITADOR_S = 5
H9_CIRCUITO_S = 15

# SPEC 9.8: ate aqui, e empate
RECOMENDACAO_EMPATE = 0.05
RECOMENDACAO_EMPATE_S = 5
