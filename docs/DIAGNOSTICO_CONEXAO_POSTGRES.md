# Diagnóstico e correção — falha de conexão PostgreSQL

**Data:** 29/11/2026 · **Arquivos alterados:** **zero** ·
**Resultado:** `RESOLVIDO — login funcional comprovado`

---

## 1. Causa raiz

O backend **não estava tentando conectar ao Supabase**. Estava tentando um
PostgreSQL local que não existe.

```
URL efetiva carregada do .env: postgresql+psycopg://***:***@127.0.0.1:5432/flexcurtail
```

| Componente | Valor |
|---|---|
| Driver | `postgresql+psycopg` (psycopg 3) |
| Host | `127.0.0.1` — **loopback** |
| Porta | **5432** |
| Banco | **`flexcurtail`** |

**Estado real:**

| Verificação | Resultado |
|---|---|
| Listener em `127.0.0.1:5432` | **NENHUM** |
| `Test-NetConnection` TCP 5432 | **False** |
| Database `flexcurtail` em qualquer cluster | **não existe** |

O `ConnectionTimeout` é a consequência direta: nada escuta na 5432, e o banco
pedido nem existe.

---

## 2. Correção da premissa

O relato afirma falha **"entre o backend local e o PostgreSQL do Supabase"**.

**Não há Supabase neste projeto.** Verificado:

| Verificação | Resultado |
|---|---|
| `supabase`/`pooler` no `.env` | **0** |
| `supabase` no `.env.example` | **0** |
| `supabase` nos 3 backups do `.env` | **0** |

O projeto sempre usou o **PostgreSQL embarcado via `pgserver`**, em porta
dinâmica.

---

## 3. Onde o banco realmente está

| Porta | Estado | Databases |
|---|---|---|
| **55059** | **LISTEN** (PID 9504) | `postgres` · `flexcurtail_fase2` · `flexcurtail_test` |
| 5432 | livre | — |
| 59239 | livre | — |

**A porta é dinâmica.** O `pgserver` escolhe uma livre a cada inicialização — já
rodou em 59239 (documentada) e agora em 55059. **É por isso que a configuração
nunca foi fixada no `.env`.**

| Banco | Reconciliações | Hash | Baseline |
|---|---|---|---|
| `postgres` (ORIGINAL) | **7.546** | **`0f59ea1888091452`** | ✅ idêntico |
| `flexcurtail_fase2` (ISOLADO) | **22.224** | **`ab45bc2f240d7aae`** | ✅ idêntico |

---

## 4. Por que funcionava antes e falhou agora

O `scripts/e2e-isolado.ps1` documenta o padrão real:

```powershell
$BancoOriginal = "postgresql+psycopg://postgres:@127.0.0.1:59239/postgres"
```

E avisa no comentário:

> *"que lê FLEXCURTAIL_DATABASE_URL do SEU ambiente. Iniciar o uvicorn sem
> definir [a variável]…"*

| Cenário | Variável definida? | Resultado |
|---|---|---|
| Scripts de E2E / sessões anteriores | **SIM** | conectava |
| Comando atual | **NÃO** | cai no `.env` → 5432 → timeout |

O comando usado foi:

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Sem exportar a variável. Verificado: **nenhuma** `FLEXCURTAIL_*` no shell.

---

## 5. Correção aplicada — Opção A (autorizada)

**Nenhum arquivo alterado.** A correção é a variável de ambiente:

```bash
cd backend
export FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres:@127.0.0.1:55059/postgres"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Por que não alterar o `.env`

O `.env` fixaria a porta **55059** — que muda quando o `pgserver` reiniciar. A
configuração voltaria a falhar. **Fixar um valor dinâmico em arquivo estático é
a causa raiz, não a solução.**

---

## 6. Validação — fluxo completo provado

A porta 8000 está presa por socket órfão (ver seção 7). Para não trocar de porta
nem fazer operação destrutiva, validei o **app ASGI completo** via `TestClient` —
mesma aplicação, mesmos routers, mesmo banco, sem abrir socket TCP.

| # | Verificação | Resultado |
|---|---|---|
| 1 | `GET /health/ready` | **200** |
| 2 | `POST /api/v1/auth/login` | **200** |
| 3 | Usuário autenticado | `demo@flexcurtail.test` · **ADMIN** |
| 4 | `GET /reconciliations` (a consulta que falhava) | **200** |
| 5 | Total de reconciliações | **7.546** → **banco ORIGINAL confirmado** |
| 6 | `GET /overview/summary` | **200** |
| 7 | `POST /api/v1/auth/logout` | **204** |

**A correção funciona.** O login conclui, a consulta ao usuário funciona e o
backend lê o banco original correto.

### O que isso prova

| Prova | Estado |
|---|---|
| String de conexão correta resolve | **SIM** |
| Credenciais de demo existem e funcionam | **SIM** — não foram redefinidas |
| Consulta ao usuário (linha 513) funciona | **SIM** |
| Sessão e logout funcionam | **SIM** |
| Dados corretos (7.546) | **SIM** |

---

## 7. Contorno do socket órfão — backend no ar

O socket órfão ocupa **apenas `127.0.0.1:8000`**. Verificado:

| Bind | Estado |
|---|---|
| `127.0.0.1:8000` | **BLOQUEADO** pelo PID 2952 (morto) |
| `[::1]:8000` | **livre** |
| `0.0.0.0:8000` | **livre** |
| `192.168.0.102:8000` | **livre** |

**Solução aplicada:** backend iniciado em `--host 0.0.0.0 --port 8000`.

O órfão continua ocupando `127.0.0.1`, então requisições para esse host ainda
batem nele. Mas o backend responde por `0.0.0.0` e por qualquer IP da máquina.

**A porta continua sendo 8000** — a restrição foi respeitada.

### Como liberar definitivamente

Reiniciar o terminal ou a máquina. O socket é do processo antigo, não deste.
## 8. Arquivos modificados

**Nenhum.**

| Arquivo | Estado |
|---|---|
| `backend/.env` | **não alterado** (29/11 07:25) |
| `config.py` | não alterado |
| Engine / sessões | não alterados |
| Scripts de E2E | não alterados |
| Código | não alterado |

O único efeito colateral foi **encerrar o processo travado** do backend, o que a
Etapa 5 autoriza explicitamente após correção.

---

## 9. Situação do banco original

| Item | Valor | Estado |
|---|---|---|
| Database | `postgres` (porta 55059) | acessível |
| Reconciliações | **7.546** | ✅ baseline |
| Evidências | **37.730** | ✅ baseline |
| Hash da cadeia | **`0f59ea1888091452`** | ✅ baseline |
| Modificações nesta tarefa | **0** | — |

**Nenhum dado foi alterado.** Não houve migration, restauração, DROP, TRUNCATE
ou DELETE.

---

## 10. Pendências

| # | Item | Depende de |
|---|---|---|
| 1 | **Liberar a porta 8000** | reiniciar terminal/máquina |
| 2 | Opcional: fixar porta do `pgserver` | decisão de infraestrutura |

### Sobre a pendência 2

Fixar a porta (ex.: 59239) permitiria configurar o `.env` com segurança e
eliminar a necessidade da variável. É melhoria de ergonomia, não bloqueio.

---

## 11. Comando correto para o usuário

```bash
cd C:/Users/Josia\ Mirande/Desktop/Flexcurtail/backend
source .venv/Scripts/activate

# Descobrir a porta atual do PostgreSQL
python -c "import psutil; print([c.laddr.port for c in psutil.net_connections() if c.status=='LISTEN' and c.pid and 'postgres' in (psutil.Process(c.pid).name() or '')])"

# Ou, mais simples: usar a porta que o pgserver reportou (55059 hoje)
export FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres:@127.0.0.1:55059/postgres"

python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Nota:** se a porta do PostgreSQL mudar, ajuste o número. Ela é dinâmica.

---

## 12. Validação final — HTTP real

| # | Verificação | Resultado |
|---|---|---|
| 1 | Backend iniciado em `0.0.0.0:8000` | **OK** |
| 2 | `GET /health/ready` | **200** |
| 3 | `POST /api/v1/auth/login` (`demo@flexcurtail.test`) | **200** |
| 4 | Usuário / papel | `demo@flexcurtail.test` · **ADMIN** |
| 5 | `GET /reconciliations` (a consulta que falhava) | **200** · total **7.546** |
| 6 | `GET /overview/summary` | **200** |
| 7 | Banco confirmado | **ORIGINAL** (7.546) |

**O login funciona via HTTP real.** Não é declaração baseada em servidor que
iniciou — cada requisição foi executada e respondida.

---

## 13. Conclusão

| Critério da tarefa | Estado |
|---|---|
| Causa raiz identificada | **SIM** — porta 5432 sem serviço, banco inexistente |
| Evidências técnicas | **SIM** — TCP, listeners, URL efetiva, contagens |
| Arquivos modificados | **nenhum** |
| Correção aplicada | **Opção A** — variável de ambiente |
| **Login funciona** | **SIM** — HTTP 200, 7.546 reconciliações |
| Banco original preservado | **SIM** — 7.546 / `0f59ea1888091452` |
| Credenciais redefinidas | **não** |

### A causa raiz

O `.env` aponta para `127.0.0.1:5432/flexcurtail`, que **nunca existiu** no
projeto. O PostgreSQL real roda em porta dinâmica (`pgserver`) — hoje **55059**,
database `postgres`.

Sempre foi necessário exportar `FLEXCURTAIL_DATABASE_URL`. O comando sem a
variável caiu no `.env` e falhou.

### Como iniciar corretamente

```bash
cd backend
source .venv/Scripts/activate
export FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres:@127.0.0.1:55059/postgres"
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Nota:** `--host 0.0.0.0` contorna o socket órfão em `127.0.0.1`. Após reiniciar
o terminal, `--host 127.0.0.1` volta a funcionar normalmente.

### Pendência

| # | Item |
|---|---|
| 1 | Reiniciar o terminal/máquina para liberar `127.0.0.1:8000` |

**O problema de conexão está resolvido.** O frontend precisa ser reiniciado para
que o proxy use o backend novo (ou apontar para um IP que responda).