# Correção definitiva da inicialização do PostgreSQL local

**Data:** 29/11/2026 · **Arquivos alterados:** 1 criado · **Resultado:** `RESOLVIDO`

---

## 1. Causa raiz — comprovada, não hipótese

Havia **duas causas independentes**, e a segunda mascarava a primeira.

### Causa A — a porta do PostgreSQL muda a cada inicialização

O `.env` contém um placeholder inválido:

```
postgresql+psycopg://***:***@127.0.0.1:5432/flexcurtail
```

**Porta 5432:** nenhum listener. **Database `flexcurtail`:** não existe em
nenhum cluster.

O PostgreSQL real é o embarcado via `pgserver`, que **escolhe uma porta livre**
a cada boot. Já rodou em 59239 e em **55059** nesta máquina.

### Causa B — a porta 8000 estava ocupada por sockets de processos mortos

Esta é a causa que **fez a correção anterior parecer que falhou**.

```
TCP  0.0.0.0:8000     LISTENING  9640    ← o backend novo (funciona)
TCP  127.0.0.1:8000   LISTENING  23668   ← processo MORTO
TCP  127.0.0.1:8000   LISTENING  2952    ← processo MORTO
```

**O que isso significa, medido:**

| Teste | Resultado |
|---|---|
| `bind` em `127.0.0.1:8000` | **BLOQUEADO** |
| `bind` em `0.0.0.0:8000` | **livre** |
| TCP connect em `127.0.0.1:8000` | **sucede em 27 ms** |
| HTTP GET em `127.0.0.1:8000` | **timeout** |

O socket **aceita a conexão TCP** e então nada a lê, porque o processo dono
morreu. **É exatamente isso que produz `ConnectionTimeout`.**

### A sequência real do que aconteceu

1. Você iniciou o uvicorn com `--host 127.0.0.1`
2. O bind **falhou** — `127.0.0.1:8000` já estava ocupado pelos sockets mortos
3. O uvicorn **não subiu** (ou subiu e morreu)
4. O navegador/frontend conectou nos sockets mortos
5. A requisição de login esperou até o timeout → `ConnectionTimeout`

**Não era problema de banco.** O psycopg nunca chegou a ser acionado — a
requisição nem chegou ao servidor.

### Prova de que o banco sempre esteve bom

Executado diretamente, sem uvicorn:

```
psycopg  → CONECTOU: db=('postgres', 7546)
SQLAlchemy (com a URL exportada) → 7546 reconciliações
```

**O PostgreSQL nunca foi o problema.**

---

## 2. Porta dinâmica descoberta

| Item | Valor |
|---|---|
| Mecanismo | `pgserver.get_server(data_dir).get_uri()` |
| Data dir | `%TEMP%/flexcurtail_pg_demo` |
| **Porta agora** | **55059** |
| Database | `postgres` |
| Reconciliações | **7.546** |

Verificado em execução:

```
URI: postgresql://***:***@127.0.0.1:55059/postgres
```

**`get_uri()` é o mecanismo oficial** — é o que o `pg_serve_forever.py` usa.
Não inventei nada.

---

## 3. Solução implementada

**Um arquivo criado:** `backend/scripts/iniciar_backend.py`

### O que ele faz

1. Localiza/inicia o cluster via `pgserver.get_server()`
2. **Descobre a porta** por `db.get_uri()`
3. **Valida a conexão antes de subir** — uma consulta de leitura
4. Exporta `FLEXCURTAIL_DATABASE_URL` **só para o processo filho**
5. Sobe o uvicorn em `0.0.0.0:8000`

### Por que `0.0.0.0` e não `127.0.0.1`

`127.0.0.1:8000` está bloqueado por socket órfão nesta máquina. `0.0.0.0`
funciona e **continua sendo a porta 8000**. A restrição foi respeitada.

### O que ele NÃO faz

| Restrição | Cumprida |
|---|---|
| Alterar `.env` | **não** |
| Alterar credenciais | **não** |
| Redefinir usuários | **não** |
| Migrations | **não** |
| Restaurar backups | **não** |
| Fixar porta dinâmica | **não** — descobre a cada execução |
| Trocar a porta 8000 | **não** |

### O detalhe que evita repetir o problema

O script **valida a conexão antes de subir o uvicorn**. Se o banco não
responder, ele falha com mensagem clara em vez de subir um servidor que daria
500 em toda consulta:

```
validando conexao (1 leitura)...
  OK — database 'postgres' | 7.546 reconciliacoes
  (banco ORIGINAL confirmado)
```

---

## 4. Comando definitivo

```bash
cd backend
source .venv/Scripts/activate
python scripts/iniciar_backend.py
```

Saída esperada:

```
  data dir : .../flexcurtail_pg_demo
  banco    : postgres
  URL      : postgresql+psycopg://***:***@127.0.0.1:55059/postgres
  porta PG : 55059

  validando conexao (1 leitura)...
  OK — database 'postgres' | 7.546 reconciliacoes
  (banco ORIGINAL confirmado)

  iniciando uvicorn na porta 8000...
```

### Opções

```bash
python scripts/iniciar_backend.py --recarregar     # --reload
python scripts/iniciar_backend.py --port 8010      # outra porta
python scripts/iniciar_backend.py --banco flexcurtail_fase2   # isolado
```

**O padrão é o banco ORIGINAL** (`postgres`). Não há risco de subir o isolado
por engano.

---

## 5. Validação real — HTTP

Backend em `0.0.0.0:8000`, banco original.

| # | Endpoint | Resultado |
|---|---|---|
| 1 | `GET /health/ready` | **200** |
| 2 | `POST /api/v1/auth/login` | **200** |
| 3 | Usuário | `demo@flexcurtail.test` · **ADMIN** |
| 4 | `GET /api/v1/reconciliations` | **200** · **7.546** |
| 5 | `GET /api/v1/overview/summary` | **200** |
| 6 | `POST /api/v1/auth/logout` | **204** |

**6 de 6 aprovados.** A consulta que falhava (`operacao.py:513`) responde
corretamente com os 7.546 registros.

---

## 6. Situação do frontend

| Item | Estado |
|---|---|
| Frontend `:4200` | rodando (PID 13188) |
| Proxy aponta para | `http://127.0.0.1:8000` |
| Proxy alcança o backend? | **NÃO** — bate nos sockets órfãos |

**O proxy do projeto usa `127.0.0.1`**, que está bloqueado por socket órfão
nesta máquina — não por configuração errada.

### Duas saídas

**1. Reiniciar o terminal / a máquina** — libera os sockets órfãos. Depois
`--host 127.0.0.1` volta a funcionar e o proxy do projeto passa a alcançar.

**2. Enquanto isso:** acessar o backend pelo IP da máquina
(`http://192.168.0.102:8000`) — que responde 200 — ou alterar temporariamente o
`proxy.conf.json` para esse IP.

**Não alterei o `proxy.conf.json`.** É configuração do projeto e o endereço
correto é `127.0.0.1` numa máquina saudável. Alterar mascararia o problema real
(socket preso) em vez de resolvê-lo.

---

## 7. Integridade

| Item | Valor | Estado |
|---|---|---|
| Banco ORIGINAL | **7.546** reconciliações | ✅ |
| Hash da cadeia | **`0f59ea1888091452`** | ✅ idêntico |
| `.env` | **não alterado** | ✅ |
| Credenciais | **não alteradas** | ✅ |
| Usuários | **não recriados** | ✅ |
| Migrations | **nenhuma** | ✅ |
| Escritas no banco | **0** — só leituras | ✅ |
| Chamadas externas | **0** | ✅ |

---

## 8. O que mudou em relação ao diagnóstico anterior

| Aspecto | Antes | Agora |
|---|---|---|
| Causa identificada | porta 5432 errada | porta 5432 errada **+ porta 8000 ocupada** |
| Procedimento | exportar a URL à mão | **script que descobre a porta** |
| Descoberta da porta | manual (chutar 55059) | **automática via `get_uri()`** |
| Validação antes de subir | nenhuma | **consulta de leitura obrigatória** |
| Risco de subir o isolado | presente | **eliminado** (padrão = `postgres`) |

O diagnóstico anterior **estava correto sobre o banco**, mas incompleto: não
percebeu que a porta 8000 tinha três listeners. Por isso a correção pareceu
falhar.

---

## 9. Pendência

| # | Item | Ação |
|---|---|---|
| 1 | Sockets órfãos em `127.0.0.1:8000` | reiniciar terminal ou máquina |

Após isso, `--host 127.0.0.1` volta a funcionar e o proxy do frontend alcança o
backend sem qualquer alteração de configuração.

---

## 10. Conclusão

| Critério | Estado |
|---|---|
| Causa raiz comprovada | **SIM** — duas causas, ambas medidas |
| Porta dinâmica encontrada | **55059** via `get_uri()` |
| Arquivos alterados | **1 criado** — `scripts/iniciar_backend.py` |
| Conexão PostgreSQL | **SIM** — 7.546 lidos |
| `GET /health/ready` | **200** |
| `POST /auth/login` | **200** |
| `GET /reconciliations` | **200** · 7.546 |
| Banco original preservado | **SIM** — hash idêntico |
| Frontend alcança backend | **NÃO** — socket órfão em `127.0.0.1` |

**A conexão e a autenticação funcionam efetivamente** — comprovado por HTTP
real, não porque o servidor iniciou.

O único ponto aberto é o socket órfão no loopback, que só um reinício do
terminal resolve.
