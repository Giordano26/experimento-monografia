# Comece aqui

Guia para o Stéfano. Siga na ordem. Você não precisa entender o código para rodar.

**O caminho todo**
1. Preparar o computador (uma vez).
2. Pedir ao Claude Code uma fase por vez (16 fases curtas, da 0 à 15).
3. Rodar a preparação (~1,5 h, com você por perto).
4. **Mandar o relatório para revisão no chat com o Claude.** Só depois, liberar.
5. Rodar 4 baterias, uma por noite (~10 h cada, limite de 12 h).
6. Gerar figuras e tabelas.

---

## 1. Preparar o computador

### 1.1 Windows
Primeiro, veja se a virtualização está ligada: Gerenciador de Tarefas → Desempenho → CPU → "Virtualização: Habilitado". Se estiver desabilitada, ela se liga na BIOS (em placas para Ryzen, a opção costuma se chamar **SVM**). Sem isso, o WSL2 não funciona.

Abra o **PowerShell como administrador**:
```powershell
wsl --install -d Ubuntu-24.04
```
Reinicie se ele pedir. Na primeira abertura, o Ubuntu pede para criar usuário e senha. Guarde a senha: ela é usada nos comandos com `sudo`.

Agora o limite de memória e CPU. No PowerShell:
```powershell
notepad "$env:USERPROFILE\.wslconfig"
```
Cole, salve e feche:
```ini
[wsl2]
processors=10
memory=10GB
swap=0
```
Depois:
```powershell
wsl --shutdown
```

### 1.2 Ubuntu
Abra o **Ubuntu** pelo menu Iniciar. Tudo daqui em diante é nele.
```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y openjdk-21-jdk maven git curl ca-certificates python3-venv
```
Diga ao git quem você é. Sem isto, o primeiro registro da fase 0 falha:
```bash
git config --global user.name "Seu Nome"
git config --global user.email "seu@email"
```

Confira se o systemd está ligado:
```bash
ps -p 1 -o comm=
```
Tem de aparecer `systemd`. Se aparecer outra coisa, rode a linha abaixo, depois `wsl --shutdown` no PowerShell, e abra o Ubuntu de novo:
```bash
printf '[boot]\nsystemd=true\n' | sudo tee /etc/wsl.conf
```

### 1.3 Docker, dentro do Ubuntu
Não use o Docker Desktop: ele ocupa memória à toa.
```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOT
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "$VERSION_CODENAME")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOT
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER
```
O k6, o banco e o resto rodam em contêineres: não precisa instalar mais nada. Feche o Ubuntu, abra de novo e teste:
```bash
docker run --rm hello-world
```

### 1.4 Ajustes de rede e do relógio
Rede:
```bash
sudo tee /etc/sysctl.d/99-experimento.conf <<'EOT'
net.ipv4.ip_local_port_range = 10000 65000
net.ipv4.ip_local_reserved_ports = 15432,18080-18083
net.netfilter.nf_conntrack_max = 524288
EOT
sudo sysctl --system
```
Relógio: desligue o acerto de hora do Ubuntu. O Windows continua a acertar a hora.
```bash
sudo timedatectl set-ntp false
```
Depois rode `wsl --shutdown` no PowerShell e abra o Ubuntu de novo. Isso fecha tudo o que estiver aberto nele. Confira:
```bash
timedatectl | grep NTP
```
Tem de aparecer `NTP service: inactive`. Com esse acerto ligado, o relógio do Ubuntu chegou a andar 8% devagar e a saltar quase 3 s, o que estraga as medidas (`docs/ambiente.md`).

### 1.5 Claude Code
Precisa de um plano pago do Claude.
```bash
curl -fsSL https://claude.ai/install.sh | bash
```
Feche e abra o Ubuntu. Confira com `claude --version`.

### 1.6 Onde pôr os arquivos
Os quatro arquivos ficam na **raiz** da pasta `experimento-monografia`, dentro do Ubuntu (não em `C:\`, que é lento):
```bash
mkdir -p ~/experimento-monografia && cd ~/experimento-monografia && explorer.exe .
```
A pasta abre no Windows. Arraste para ela `CLAUDE.md`, `SPEC.md`, `TAREFAS.md` e `COMECE_AQUI.md`. Confira com `ls`.

Se aparecerem arquivos terminados em `Zone.Identifier`, apague: `rm -f *:Zone.Identifier`. São etiquetas do Windows, sem utilidade aqui.

---

## 2. Construir com o Claude Code

```bash
cd ~/experimento-monografia && claude
```
Na primeira vez, ele pede login no navegador.

**Uma mensagem por fase.** Comece cada fase em uma conversa nova (`/clear`). O `CLAUDE.md` é lido sozinho.

| Fase | Mensagem |
|---|---|
| 0 | `Leia a SPEC.md inteira e faça a fase 0 do TAREFAS.md. Pare no fim.` |
| 1 | `Faça a fase 1 do TAREFAS.md. Pare no fim.` |
| 2 a 14 | a mesma, trocando o número |
| 15 | `Leia a SPEC.md inteira e faça a fase 15 do TAREFAS.md. Pare no fim.` |

**Ao fim de cada fase**, confira três coisas no resumo:
- mostrou os testes passando?
- disse que algo não rodou ou ficou em aberto?
- fez alguma pergunta?

Se ficou estranho: `Mostre a saída real de cada item do "Pronto quando" da fase N.`

Se ele perguntar algo da spec e você não souber, traga a pergunta para o chat. **A fase 0 é a que tem mais chance de dar problema**, porque testa se as versões funcionam juntas.

---

## 3. Preparação (uma vez, ~1,5 h)

**Antes**
- [ ] Computador na tomada.
- [ ] Suspensão desligada. No PowerShell como administrador:
  ```powershell
  powercfg /change standby-timeout-ac 0
  powercfg /change hibernate-timeout-ac 0
  ```
- [ ] Windows Update **pausado** (Configurações → Windows Update → Pausar).
- [ ] Sem reinício pendente.
- [ ] Atualização automática do Ubuntu desligada (ela roda de madrugada):
  ```bash
  sudo systemctl disable --now apt-daily.timer apt-daily-upgrade.timer
  ```
- [ ] Jogos, navegador, Steam, Discord e programas de RGB fechados.
- [ ] Tudo salvo no git: `git status` sem mudanças. Se aparecer alguma, peça ao Claude Code: `Mostre o que falta registrar no git e registre.`

**Rodar**
```bash
cd ~/experimento-monografia
./exp verificar
./exp construir
./exp preparar
```
- `./exp verificar` tem de mostrar **MAQUINA PRONTA**. Se mostrar **NÃO RODE**, corrija o que ele listar e rode de novo.
- `./exp preparar` pede para você digitar `preparar`.
- Se a preparação parar antes do fim, corrija o que ela disser e rode `./exp preparar` de novo. Ela continua de onde parou.

Não use o computador enquanto roda. No meio, o programa **se derruba de propósito** para testar a retomada, e volta sozinho.

**No fim**, mande este arquivo no chat com o Claude, dentro do Projeto "Monografia POLI" (a spec está lá), para revisão:
```
~/experimento-monografia/campanha/final/relatorios/preparacao.md
```
Para achá-lo pelo Windows: `explorer.exe "$(wslpath -w campanha/final/relatorios)"`

O programa não aprova nada. Ele só mede e bloqueia as baterias até você liberar.

**Depois da revisão, e só depois:**
```bash
./exp liberar --hash CODIGO_QUE_ESTA_NO_RELATORIO
```
Ele pede para você digitar `revisado`.

A partir daqui, **não mude mais nada** no projeto nem no `config.yml`, e **não rode `./exp construir`**.

---

## 4. Baterias (4 noites, não precisam ser seguidas)

Repita os cuidados da seção 3. Então:
```bash
cd ~/experimento-monografia
./exp bateria 1
```
Digite `rodar` e espere: ele confere a máquina por ~10 minutos e mostra **PODE RODAR** ou **NÃO RODE**. Só vá dormir depois do PODE RODAR. Desligue só o monitor, e **não feche a janela do Ubuntu**.

De manhã:
```bash
./exp status
```

- Depois da **bateria 1**, mande `campanha/final/relatorios/bateria-1.md` no chat antes de rodar a 2. Ele mostra se tudo funcionou, sem mostrar resultado.
- Depois, `./exp bateria 2`, `3` e `4`, uma por noite.
- Se sobrar algo, o `status` avisa. Rode `./exp bateria extra`.
- Se o prazo apertar, depois da bateria 3 já há 3 repetições completas.

| Quero | Faço |
|---|---|
| Pausar | Ctrl+C **uma vez** ou, em outra janela do Ubuntu, `./exp pausar`. Ele termina o teste atual (até ~6 min) e para |
| Parar já | Ctrl+C duas vezes. O teste atual será refeito |
| Continuar | o mesmo comando: `./exp bateria 1` |
| Usar menos horas hoje | `./exp bateria 1 --limite-horas 8` |
| Continuar tarde, depois de uma queda | o limite de 12 h **recomeça** a cada chamada. Diga quantas horas ainda tem: `./exp bateria 1 --limite-horas 5` |

---

## 5. Backup
O programa copia tudo para `C:\experimento-backup` ao fim de cada bateria. Copie essa pasta também para um pendrive ou para a nuvem. Para copiar na hora: `./exp backup`.

---

## 6. Resultados
Com as quatro baterias prontas:
```bash
./exp analisar
explorer.exe "$(wslpath -w saida)"
```
Figuras e tabelas ficam em `saida/analise/`. A Tabela 5 é a das recomendações. Não olhe resultado antes de terminar tudo: isso evita decidir algo influenciado por ele.

**Devolver o computador ao normal**, depois da última bateria:
- PowerShell como administrador (30 e 180 são minutos; use os que preferir):
  ```powershell
  powercfg /change standby-timeout-ac 30
  powercfg /change hibernate-timeout-ac 180
  ```
- Windows Update: Configurações → Windows Update → Retomar.
- Ubuntu: `sudo systemctl enable --now apt-daily.timer apt-daily-upgrade.timer`

---

## 7. Se der errado

| O que houve | O que fazer |
|---|---|
| Caiu a luz | Ligue, abra o Ubuntu e rode o mesmo comando. Perde-se só o teste em andamento |
| Fechei a janela | Igual à queda de luz |
| **NÃO RODE** | Leia o motivo, corrija e rode de novo. Não tente burlar |
| `NÃO RODE` sem motivo claro | Reinicie o Windows, espere 5 min e tente de novo. Se repetir, mande a mensagem no chat |
| "Baterias bloqueadas" | Algo mudou depois da liberação. Não libere de novo por conta: mande a saída de `./exp status` no chat |
| "DEFEITO DE CODIGO" | É erro de código. Pare e mande o relatório no chat |
| A revisão pediu correção | Não libere. Leve o pedido ao Claude Code, espere os testes passarem e rode `./exp construir` e `./exp preparar --do-zero` |
| 3 testes inválidos seguidos | Ele para sozinho. Mande o relatório da bateria |
| Bateria não coube em 12 h | Normal. O resto vai para a bateria extra |
| `docker: permission denied` | Feche e abra o Ubuntu. Se continuar: `sudo usermod -aG docker $USER` |
| Pouco espaço em disco | Libere espaço no `C:`. **Não apague a pasta `campanha`** |
| O Claude Code quer rodar `preparar` ou `bateria` | Negue. Só você roda |
| O Claude Code quer mudar um parâmetro | Negue e pergunte no chat |

**Nunca** apague nem edite a pasta `campanha`. Ela é a prova dos seus resultados.
