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
