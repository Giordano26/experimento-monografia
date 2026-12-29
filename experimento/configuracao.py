"""Le o config.yml e o entrega a quem precisa. Nenhum outro modulo repete valores."""

import copy
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

RAIZ = Path(__file__).resolve().parent.parent
CAMPANHAS = RAIZ / "campanha"

TECNICAS = {"adm": "admissao", "blk": "bulkhead", "cb": "circuit-breaker", "rt": "retry"}  # sigla: profile (SPEC 5.2)
CENARIOS_DA_MATRIZ = ["S0", "SA1", "SA2", "SC1", "SC2", "SC3", "SC4"]
CENARIOS = [*CENARIOS_DA_MATRIZ, "L050", "L090", "L110", "L125", "L200"]
COMPLEMENTARES = ["adm@60", "adm@60+blk", "adm@80", "adm@80+blk", "cb@50", "adm+cb@50", "blk+cb@50", "cb@50+rt",
                  "adm+blk+cb@50+rt", "base@curva", "adm+blk+cb+rt@curva"]


def _chaves(nomes: str) -> dict[str, None]:
    return dict.fromkeys(nomes.split())


# As chaves do config.yml, sem os valores. "?" no fim: pode faltar.
_CENARIO = {"fases": None, "coorte": None, "recuperacao_de?": None, "c?": _chaves("de ate media_ms rede_ms erro")}
_CHAVES = {
    **_chaves("versao_spec campanha semente"),
    "limites": _chaves("bateria_horas reserva_final_s max_refacoes invalidos_seguidos_para"),
    "metrica": _chaves("slo_ms delta_minimo delta_alerta"),
    "capacidade": _chaves("x_nominal x_min x_max arredondar"),
    "gerador": _chaves("desistencia_ms consultas_por_s vus_por_envio_s vus_folga jvm_vus"),
    "gateway": {
        **_chaves("threads_max max_connections accept_count pool_http pool_banco "
                  "timeout_conexao_ms timeout_resposta_ms timeout_obter_conexao_ms"),
        "admissao": _chaves("limite fila espera_ms"),
        "bulkhead": _chaves("limite espera_ms"),
        "circuit_breaker": _chaves("janela_s minimo_chamadas limiar_pct aberto_s semiaberto_chamadas"),
        "retry": _chaves("tentativas espera_ms multiplicador variacao"),
    },
    "adquirente": _chaves("vagas media_ms cv"),
    "tempos_s": _chaves("aquecimento preparo_partida espera_desistencia drenagem_max jvm_aquecimento jvm_taxa"),
    "previsao_s": _chaves("zeragem drenagem exportacao reinicio"),
    "cenarios": dict.fromkeys(CENARIOS, _CENARIO),
    "complementares": dict.fromkeys(COMPLEMENTARES, _chaves("base troca cenarios")),
    "conferencia": _chaves("s0_base_y_min s0_base_p50_tolerancia sa1_blk_vazao_tolerancia disco_livre_gb "
                           "windows_memoria_livre_gb cpu_ocioso_min_pct"),
    "recursos": {
        "gateway": _chaves("cpus memoria heap"),
        "adquirente": _chaves("cpus memoria heap"),
        "gerador": _chaves("cpus memoria"),
        "postgres": _chaves("cpus memoria tmpfs"),
        "orquestrador": _chaves("cpus"),
    },
    "backup": _chaves("destino"),
}


class ConfiguracaoInvalida(Exception):
    """Erro que o autor corrige no config.yml ou no comando."""


def carregar(arquivo: Path = RAIZ / "config.yml") -> dict[str, Any]:
    """Le e confere as chaves: uma a mais ou a menos e erro (REQ-F01)."""
    config = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    erros = _conferir_chaves(config, _CHAVES, "")
    if erros:
        raise ConfiguracaoInvalida(f"Corrija o {arquivo.name}:\n" + "\n".join(erros))
    for nome in COMPLEMENTARES:
        combinacao(config, nome)
    return config


def pasta_da_campanha(config: dict[str, Any]) -> Path:
    return CAMPANHAS / config["campanha"]


def _conferir_chaves(lido: Any, esperado: dict[str, Any], caminho: str) -> list[str]:
    lido = lido if isinstance(lido, dict) else {}
    nomes = {nome.removesuffix("?"): filhos for nome, filhos in esperado.items()}
    erros = [f"chave desconhecida: {caminho}{nome}" for nome in lido if nome not in nomes]
    for nome, filhos in nomes.items():
        if nome not in lido and f"{nome}?" in esperado:
            continue
        if filhos is not None:
            erros += _conferir_chaves(lido.get(nome), filhos, f"{caminho}{nome}.")
        elif nome not in lido:
            erros.append(f"chave ausente: {caminho}{nome}")
    return erros


def combinacao(config: dict[str, Any], nome: str) -> tuple[list[str], dict[str, Any]]:
    """Os profiles da combinacao e o config com as trocas dela. Na matriz nao ha troca (REQ-T01)."""
    complementar = config["complementares"].get(nome, {"base": nome, "troca": {}})
    siglas = [] if complementar["base"] == "base" else complementar["base"].split("+")
    if siglas != [s for s in TECNICAS if s in siglas]:  # uma so ordem de escrita: um so nome por combinacao
        raise ConfiguracaoInvalida(f"combinacao desconhecida: {nome!r}")
    config = copy.deepcopy(config)
    for chave, valor in complementar["troca"].items():
        tecnica, _, parametro = chave.partition(".")
        if parametro not in config["gateway"].get(tecnica, {}):
            raise ConfiguracaoInvalida(f"complementares.{nome}: troca de parametro que nao existe: {chave}")
        config["gateway"][tecnica][parametro] = valor
    return [TECNICAS[s] for s in siglas], config


def config_esperada_de_b(config: dict[str, Any], profiles: Sequence[str]) -> dict[str, Any]:
    """O que GET /config de B tem de responder: os parametros simples e so as tecnicas ligadas."""
    ligadas = [p.replace("-", "_") for p in profiles]
    return {"profiles": list(profiles)} | {
        nome: valor for nome, valor in config["gateway"].items() if not isinstance(valor, dict) or nome in ligadas}


def id_teste(uso: str, nome_da_combinacao: str, cenario: str) -> str:
    """Nome do teste e da pasta dele (REQ-G04). Exemplo: k1.adm60_blk.SC1."""
    return f"{uso}.{nome_da_combinacao.replace('+', '_').replace('@', '')}.{cenario}"


def em_mb(memoria: str) -> float:
    """"3g" -> 3072; "1536m" -> 1536. E como o config.yml escreve memoria."""
    return float(memoria[:-1]) * {"m": 1, "g": 1024}[memoria[-1]]


def x_em_uso(config: dict[str, Any], calibracao: Path | None) -> float:
    """O x medido (REQ-F02). None pede o nominal: so antes da calibracao e no ensaio."""
    if calibracao is None:
        return config["capacidade"]["x_nominal"]
    if not calibracao.exists():
        raise ConfiguracaoInvalida(f"Falta {calibracao}. A calibracao e feita por ./exp preparar.")
    return json.loads(calibracao.read_text(encoding="utf-8"))["x"]


def variaveis_do_compose(config: dict[str, Any], profiles: Sequence[str] = ()) -> dict[str, str]:
    """Variaveis que o compose.yml usa. Exemplo: RECURSOS_GATEWAY_CPUS=0-3. profiles: as tecnicas ligadas em B."""
    variaveis = {"VERSAO_SPEC": config["versao_spec"], "USUARIO": f"{os.getuid()}:{os.getgid()}"}
    for parte, limites in config["recursos"].items():
        for nome, valor in limites.items():
            variaveis[f"RECURSOS_{parte}_{nome}".upper()] = str(valor)
    for nome, valor in config["adquirente"].items():
        variaveis[f"ADQUIRENTE_{nome}".upper()] = str(valor)
    for nome, valor in config["gateway"].items():
        if isinstance(valor, dict):  # uma tecnica. Exemplo: GATEWAY_RETRY_TENTATIVAS=3
            for chave, v in valor.items():
                variaveis[f"GATEWAY_{nome}_{chave}".upper()] = str(v)
        else:
            variaveis[f"GATEWAY_{nome}".upper()] = str(valor)
    variaveis["GATEWAY_PROFILES"] = ",".join(profiles)
    return variaveis
