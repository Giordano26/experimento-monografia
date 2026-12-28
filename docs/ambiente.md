# Ambiente

Medido na fase 0, em 28/12/2026.

## Versões

| Peça | Versão | Como foi conferida |
|---|---|---|
| Windows / WSL2 | kernel 6.18.58.1-microsoft-standard-WSL2; 10 CPUs, 9,7 GiB, sem swap | `uname -r`, `docker info`, `free` |
| Ubuntu | 24.04.5 LTS | `lsb_release -d` |
| Docker Engine / Compose | 29.10.2 / 5.8.1; cgroup v2 | `docker version` |
| Java para compilar | OpenJDK 21.0.13.1 (pacote do Ubuntu) | `java -version` |
| Java nos contêineres | Temurin 21.0.13.1+2-LTS | `java -version` no contêiner de B |
| Maven | 3.8.7 | `mvn -v` |
| Spring Boot | 4.1.4 | teste `ContextoTest` |
| Tomcat | 11.0.30 | teste `ContextoTest` |
| HikariCP / driver PostgreSQL / Testcontainers | 7.0.2 / 42.7.15 / 2.0.5 | gerenciadas pelo Spring Boot 4.1.4 |
| HttpClient 5 | 5.6.5 | gerenciada pelo Spring Boot; ainda não usada (fase 3) |
| Resilience4j | 2.4.0 | teste `CadeiaDeProtecaoTest` |
| k6 | v2.4.0 (commit dd9395906d, go1.27.3) | `k6 version` no contêiner |
| PostgreSQL | 18.7 | `select version()` no contêiner |
| Python | 3.12.3; bibliotecas em `requirements.lock` | `.venv/bin/python -V` |

## Imagens

| Imagem | Digest |
|---|---|
| `grafana/k6:2.4.0` | `sha256:d41bb79cd8de5a7ad619b53570e3712633e8bff0937010a5c6c57a4747e7a276` |
| `postgres:18.7-bookworm` | `sha256:d010eedf02d9fddccef1645e12d6ea4154b2b412606e130bc2149740613fcbc0` |
| `eclipse-temurin:21-jre-noble` (base de B e C) | `sha256:24993b031606539deb2743c4623a63285995177fcabbf8f99378a241dddab5f7` |

B e C são geradas por `./exp construir` como `experimento-gateway:1.0` e `experimento-adquirente:1.0`.
O ID delas muda a cada geração.

## Limites dos contêineres

Pedidos no `config.yml`, conferidos com `docker inspect` e lidos no cgroup de dentro de cada contêiner.

| Contêiner | CPUs | Memória | Usuário | `nofile` |
|---|---|---|---|---|
| gateway | 0-3 | 2 GiB | o do autor | 100000 |
| adquirente | 4-5 | 3 GiB | o do autor | 100000 |
| gerador | 6-7 | 2 GiB | o do autor | 100000 |
| postgres | 8 | 1,5 GiB; `tmpfs` de 768 MiB em `/var/lib/postgresql` | o da imagem | 100000 |

## Ajustes do Linux (REQ-I05)

Uma vez, na pasta do projeto, pelo autor:

```
sudo cp scripts/99-experimento.conf /etc/sysctl.d/99-experimento.conf && sudo sysctl --system
```

Para conferir:

```
sysctl net.ipv4.ip_local_port_range net.ipv4.ip_local_reserved_ports net.netfilter.nf_conntrack_max
```

Situação: aplicados pelo autor e conferidos em 28/12/2026, depois da fase 0. Voltam sozinhos após reiniciar o WSL (conferido no mesmo dia, com o Docker no ar).

## Sistema C no contêiner (fase 1)

Repetido em 28/12/2026, às 13:22, depois da correção do relógio (abaixo), por `testes/test_adquirente.py`, com os limites e a JVM do `compose.yml`. Para repetir: `.venv/bin/pytest -q testes/test_adquirente.py`.

| Medida | Valor | Limite |
|---|---|---|
| 17.000 chamadas simultâneas, atendimento de 5 s | 30 em atendimento, o resto na fila | 30 |
| Maior lacuna nas amostras, com elas retidas | 128 ms | 600 ms |
| Pico de memória do contêiner | 2.269 MB, dos quais 2.048 MB são o heap reservado na partida | 3.072 MB |
| Heap em uso após a última coleta (medida à parte, com `-Xlog:gc`) | 456 MB; maior pausa de 31 ms (não repetida; medida com o relógio 8,3% lento) | 2.048 MB |
| Vazão com 30 vagas e 105 ms, saturado por 30 s | 283,8/s | 262 a 290/s |
| Atendimento fixo de 105 ms, 25 chamadas juntas | mediana de 108,5 ms | 112 ms |
| Rede +600 ms a 0,8x por 30 s | 6.761 de 6.792 concluídas nos 30 s; fila máxima 0 | sem fila crescente |
| `nanoTime` do contêiner contra `monotonic_ns` do Python | nenhuma diferença visível; chamada mais longa de 1,6 ms | 50 ms |

## Defeito do relógio do WSL (achado e corrigido na fase 2)

| Medida, em 28/12/2026 | 13:11, com defeito | 13:18, corrigido |
|---|---|---|
| `tick` do núcleo (`adjtimex`, só leitura) | 9167 | 10000 |
| Relógio monotônico contra o do Windows | 0,917 (35 s) | 1,000 (55 s) |
| Saltos do relógio de parede | +2,9 s a cada ~35 s | nenhum em 60 s |

- `nanoTime` e `monotonic_ns` andavam 8,3% devagar: um atendimento de "105 ms" durava ~115 ms de verdade.
- Correção, feita pelo autor: `sudo timedatectl set-ntp false` no Ubuntu e `wsl --shutdown` no PowerShell. A hora continua a ser acertada pelo Windows.
- Causa provável, não provada: dois ajustes de hora ao mesmo tempo, o do Hyper-V e o `systemd-timesyncd`.
- Para conferir: `timedatectl` tem de mostrar `NTP service: inactive`.
