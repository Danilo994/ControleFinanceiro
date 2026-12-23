# Controle Financeiro

App pessoal para registrar **despesas, receitas e investimentos** e ver tudo num **painel**:
para onde vai o dinheiro e onde ele está.

- **Python + Streamlit** (interface e gráficos Plotly)
- **SQL Server** (SQLAlchemy + Alembic para migrações)
- **Docker** — a mesma imagem roda no Linux (dev) e no Windows Server (via WSL2)

## Funcionalidades

| Página | O que faz |
|---|---|
| **Painel** | Receitas, despesas e saldo do mês; despesas por categoria; receitas × despesas (12 meses); patrimônio investido, rendimento, alocação por tipo e instituição, evolução do patrimônio; previsão do próximo mês (parcelas + recorrências) |
| **Lançamentos** | Despesas e receitas, compras **parceladas** (uma parcela por mês), edição/exclusão (parcela ou compra inteira) |
| **Recorrentes** | Aluguel, assinaturas, salário... geram lançamentos automaticamente até o fim do mês atual |
| **Investimentos** | Aportes, resgates e **saldo informado manualmente**. Rendimento = saldo − (aportes − resgates) |
| **Configurações** | Categorias (com cor), formas de pagamento, troca de senha |
| **Importar extrato** | Lê o PDF do extrato (Itaú conta corrente, Nubank conta), mostra uma prévia e importa: não duplica o que já foi lançado, corrige data/valor divergentes, ignora transferências entre suas contas, leva o rendimento da conta para o saldo da conta e transforma compras de ações/FIIs em aportes. Cada importação pode ser desfeita |

Login com usuário/senha (bcrypt) e opção "manter conectado" (cookie assinado, 30 dias).

---

## Rodando no Linux (desenvolvimento)

Pré-requisitos: Docker e o plugin compose (`sudo pacman -S docker-compose` no Arch).

```bash
cp .env.example .env     # edite as senhas
docker compose --profile local-db up -d --build
```

Abra `http://localhost:8501` (ou `http://<ip-do-pc>:8501` de outro dispositivo na rede).
Entre com `APP_ADMIN_USER` / `APP_ADMIN_PASSWORD` do `.env` e troque a senha em **Configurações**.

Na primeira subida o container do app:
1. espera o SQL Server responder e cria o banco `DB_NAME` se não existir;
2. aplica as migrações (`alembic upgrade head`);
3. cria categorias/formas de pagamento padrão e o usuário inicial.

Comandos úteis:

```bash
docker compose logs -f app                     # logs do app
docker compose --profile local-db down         # para tudo (dados ficam no volume)
docker compose up -d --build app               # rebuild só do app após mudar o código
```

### Testes

```bash
docker compose run --rm --no-deps -e DATABASE_URL=sqlite:// --entrypoint sh app \
  -c "pip install -q -r requirements-dev.txt && pytest -q"
```

### Mudando o banco (migrações)

1. Altere `app/models.py`.
2. Gere a migração (com o banco rodando):
   ```bash
   docker compose run --rm --entrypoint alembic -v "$PWD":/srv app revision --autogenerate -m "descricao"
   ```
3. Revise o arquivo em `migrations/versions/` e faça o commit. O app aplica sozinho ao subir.

---

## Implantação no Windows Server (notebook)

Arquitetura: **SQL Server instalado direto no Windows** + **app em Docker dentro do WSL2**
(o Docker nativo do Windows Server só roda containers Windows; Docker Desktop não é suportado em Windows Server).

### 1. SQL Server
1. Instale o **SQL Server 2022 Express** (ou Developer) e o **SSMS**.
2. *SQL Server Configuration Manager* → *SQL Server Network Configuration* → Protocolos → habilite **TCP/IP**.
   Nas propriedades do TCP/IP, aba *IP Addresses*, seção **IPAll**: apague *TCP Dynamic Ports* e
   coloque **TCP Port = 1433** (o Express usa porta dinâmica por padrão). Reinicie o serviço do SQL Server.
3. SSMS → propriedades do servidor → Segurança → **SQL Server and Windows Authentication mode**.
4. Crie o banco e um login para o app:
   ```sql
   CREATE DATABASE financas;
   CREATE LOGIN financas_app WITH PASSWORD = 'UmaSenhaForte!123';
   USE financas;
   CREATE USER financas_app FOR LOGIN financas_app;
   ALTER ROLE db_owner ADD MEMBER financas_app;
   ```
5. Firewall (PowerShell como Administrador), liberando só para a rede local:
   ```powershell
   New-NetFirewallRule -DisplayName "SQL Server 1433 (rede local)" -Direction Inbound -Protocol TCP -LocalPort 1433 -RemoteAddress LocalSubnet -Action Allow -Profile Any
   ```
6. IP fixo: de preferência faça uma **reserva de DHCP** no roteador para o MAC do notebook;
   ou configure manualmente um IP fora da faixa do DHCP (ex.: `192.168.29.200`).
7. Notebook como servidor: não suspender com a tampa fechada nem por inatividade:
   ```powershell
   powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0; powercfg /change standby-timeout-ac 0; powercfg /setactive SCHEME_CURRENT
   ```

### 2. WSL2 + Docker Engine
```powershell
wsl --install -d Ubuntu      # reinicie se pedir
```
Crie `C:\Users\<usuario>\.wslconfig` para o WSL compartilhar a rede do Windows:
```ini
[wsl2]
networkingMode=mirrored
```
`wsl --shutdown` e abra o Ubuntu. Dentro dele instale o Docker Engine
(https://docs.docker.com/engine/install/ubuntu/) e adicione seu usuário ao grupo `docker`.

> Sem `networkingMode=mirrored` (versões antigas), exponha a porta com
> `netsh interface portproxy add v4tov4 listenport=8501 listenaddress=0.0.0.0 connectport=8501 connectaddress=<ip-do-wsl>`.

### 3. App
No Ubuntu (WSL):
```bash
git clone https://github.com/<seu-usuario>/ControleFinanceiro.git
cd ControleFinanceiro
cp .env.example .env
```
Ajuste o `.env`:
```
DB_HOST=192.168.x.x          # IP fixo do servidor (onde o SQL Server escuta na 1433)
DB_USER=financas_app
DB_PASSWORD=UmaSenhaForte!123
```
> Não use `127.0.0.1`: dentro do container isso aponta para o próprio container.
> Teste a conexão com `docker compose run --rm app python -m app.bootstrap`.

Suba **só o app** (sem o profile `local-db`):
```bash
docker compose up -d --build app
```
Libere a porta **8501** no firewall do Windows e acesse `http://<ip-fixo>:8501`.

### 4. Iniciar com o Windows
O compose usa `restart: unless-stopped`. Para o WSL subir no boot, crie uma tarefa no
*Agendador de Tarefas* (ao iniciar o sistema, executar mesmo sem login):
```
wsl.exe -d Ubuntu -u root -- service docker start
```

### Alternativa: Docker Desktop (para ver e gerenciar pela interface)

> Docker Desktop **não é oficialmente suportado em Windows Server** e só inicia **depois que
> alguém faz login** no Windows: após uma queda de energia/reinício, o app fica fora do ar até o
> login (a menos que o Windows faça logon automático). Se preferir que suba sozinho, mantenha o
> Docker Engine no WSL e use o Portainer para ter interface.

1. **Use um Docker só.** No Ubuntu (WSL), pare o app e desinstale o Docker Engine que estava lá,
   para não conflitar com o do Docker Desktop (as duas engines disputariam a porta 8501):
   ```bash
   cd ~/ControleFinanceiro && docker compose down
   sudo apt-get purge -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
   ```
   Remova também a tarefa agendada `service docker start` criada no passo 4, se existir.
2. Docker Desktop → *Settings*:
   - *General* → marque **Use the WSL 2 based engine** e **Start Docker Desktop when you sign in**.
   - *Resources* → *WSL integration* → ative o **Ubuntu** (opcional, para usar `docker` dentro do WSL).
3. Suba o app pelo **PowerShell** (ou pelo Ubuntu com a integração ativa):
   ```powershell
   git clone https://github.com/<seu-usuario>/ControleFinanceiro.git C:\ControleFinanceiro
   cd C:\ControleFinanceiro
   copy .env.example .env    # edite: DB_HOST=host.docker.internal (ou o IP fixo), DB_USER, DB_PASSWORD...
   docker compose up -d --build app
   ```
   O container aparece em *Containers* no Docker Desktop (logs, reiniciar, parar).
   Com `restart: unless-stopped`, ele volta sozinho sempre que o Docker Desktop iniciar.
4. Firewall: com o Docker Desktop a porta 8501 é publicada pelo Windows; se o acesso pela rede
   falhar, libere-a:
   ```powershell
   New-NetFirewallRule -DisplayName "Controle Financeiro 8501" -Direction Inbound -Protocol TCP -LocalPort 8501 -RemoteAddress LocalSubnet -Action Allow -Profile Any
   ```

### 5. Backup
O Express não tem SQL Agent; agende no Windows (diariamente) um `.bat`:
```bat
sqlcmd -S localhost -E -Q "BACKUP DATABASE financas TO DISK='D:\Backups\financas.bak' WITH INIT, COMPRESSION"
```
(`COMPRESSION` não existe no Express; remova se der erro.) Copie o `.bak` para outro disco/nuvem.

### Atualizar a versão no servidor
```bash
git pull && docker compose up -d --build app
```

---

## Estrutura

```
app/
  main.py          # login + navegação
  views/           # páginas (painel, lançamentos, recorrentes, investimentos, configurações)
  services/        # regras de negócio (parcelas, recorrências, saldo de investimentos, painel)
  importers/       # leitores de extrato em PDF (Itaú, Nubank)
  models.py        # tabelas
  auth.py          # senha bcrypt + token "manter conectado"
  bootstrap.py     # cria banco, migra e faz seed antes do Streamlit
migrations/        # Alembic
tests/             # pytest (SQLite em memória)
```
