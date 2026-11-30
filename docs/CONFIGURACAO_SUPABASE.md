# Configuração do Supabase

**Data:** 29/11/2026 · **Estado:** `PREPARADO — AGUARDA CREDENCIAIS`

---

## 1. O que falta para executar

A preparação do Supabase **exige credenciais que não estão no repositório**.
Não há como criar um projeto Supabase sem uma conta.

| # | Item | Depende de |
|---|---|---|
| 1 | Criar projeto no Supabase | conta + escolha de região |
| 2 | Obter a connection string | painel do projeto |
| 3 | Definir a senha do banco | painel do projeto |

**Quando essas três existirem, o restore é um comando.** O backup já está
validado.

---

## 2. Compatibilidade verificada

| Item | Origem | Supabase | |
|---|---|---|---|
| Versão PostgreSQL | 16.2 | 15/16 | ✅ |
| `plpgsql` | sim (única extensão) | presente por padrão | ✅ |
| Enums nativos | **nenhum** | — | ✅ |
| Sequências | 1 (`audit_event_seq`) | suportado | ✅ |
| Triggers | 1 (append-only) | suportado | ✅ |
| Views | 0 | — | ✅ |
| Extensões exóticas | nenhuma | — | ✅ |
| Tipos | `varchar`, `bigint`, `numeric`, `timestamptz` | idem | ✅ |

**Nenhum bloqueio técnico.** O schema migra sem alteração.

---

## 3. Duas portas, dois usos

O Supabase expõe o mesmo banco por dois caminhos:

| Porta | Modo | Uso |
|---|---|---|
| **5432** | conexão direta | **restore**, migrations, DDL |
| **6543** | pooler (transaction) | **aplicação em runtime** |

### Por que o restore usa 5432

O pooler em modo `transaction` não mantém sessão entre statements. O
`pg_restore` usa `SET` e transações longas — restaurar pelo 6543 pode falhar
silenciosamente ou deixar o schema incompleto.

### Por que a aplicação usa 6543

O plano gratuito do Supabase tem limite baixo de conexões diretas. O pooler
multiplexa várias conexões de aplicação sobre poucas do banco.

**Consequência para o pool do SQLAlchemy:** com `WEB_CONCURRENCY=2` workers e
`pool_size=5`, o pior caso é 10 conexões. Configurado em `render.yaml`.

---

## 4. String de conexão

### Formato

```
postgresql+psycopg://postgres.<project-ref>:<senha>@<host>:6543/postgres
```

| Componente | Observação |
|---|---|
| Driver | **`postgresql+psycopg`** — o projeto usa psycopg 3, não psycopg2 |
| Usuário | `postgres.<project-ref>` no pooler; `postgres` na conexão direta |
| Senha | do painel; **nunca** no repositório |
| Host | ex.: `aws-0-sa-east-1.pooler.supabase.com` |
| Porta | **6543** (app) / **5432** (restore) |
| Database | `postgres` |

### Onde fica

| Ambiente | Local |
|---|---|
| Produção | variável de ambiente no Render (`sync: false`) |
| Local (dev) | `.env` — continua apontando para o `pgserver` |

**O `.env` local não é alterado.** A URL remota vive só no painel do Render.

---

## 5. SSL

O Supabase **exige TLS**. Configure:

```bash
FLEXCURTAIL_DB_SSLMODE=require
```

**Já implementado** em `app/core/config.py` e `app/core/db.py`:

```python
connect_args = {"options": opcoes}
if s.db_sslmode:
    connect_args["sslmode"] = s.db_sslmode
if s.db_connect_timeout_s > 0:
    connect_args["connect_timeout"] = s.db_connect_timeout_s
```

### Por que condicional

Os dois parâmetros só entram quando configurados. **No ambiente local
(`pgserver`, loopback sem TLS) nada muda** — o comportamento é idêntico ao
anterior. Confirmado: 7.546 reconciliações lidas sem `sslmode`.

### `require` vs `verify-full`

| Modo | Valida certificado | Precisa de CA no container |
|---|---|---|
| `require` | criptografa, **não** valida a cadeia | não |
| `verify-full` | criptografa **e** valida | sim |

Usei `require` no `render.yaml` porque o container não traz o certificado raiz
do Supabase. Para produção rígida, monte a CA e use `verify-full`.

---

## 6. Supabase PostgreSQL ≠ Supabase Auth

**Distinção crítica.** O Supabase oferece dois produtos:

| Produto | O que é |
|---|---|
| **Supabase PostgreSQL** | banco gerenciado — **é o que usamos** |
| **Supabase Auth** | serviço de autenticação (GoTrue) — **não usamos** |

### Por que não migrar para Supabase Auth

O FlexCurtail tem autenticação própria:

| Componente | Implementação |
|---|---|
| Senha | hash próprio na tabela `"user"` |
| Sessão | cookie `HttpOnly` `fc_session` |
| Guard | `autenticacaoGuard` no Angular |
| Isolamento | `user_id` em todas as consultas |

Migrar para Supabase Auth exigiria:

1. Sincronizar 4 usuários para `auth.users`
2. Reescrever o router de login
3. Trocar o cookie por JWT do Supabase
4. Reescrever guards e o middleware de sessão
5. Revalidar todo o isolamento por usuário

**Nada disso é necessário para "hospedar o banco na nuvem".** O Supabase
PostgreSQL aceita a autenticação atual sem alteração.

**Decisão: preservar o mecanismo atual.** Se houver motivo para trocar, que seja
uma decisão de produto com justificativa — não um efeito colateral da migração.

---

## 7. O que foi preparado no código

| Arquivo | Alteração |
|---|---|
| `app/core/config.py` | +`db_sslmode`, +`db_connect_timeout_s` |
| `app/core/db.py` | passa SSL e timeout ao driver quando configurados |
| `backend/Dockerfile` | imagem de produção |
| `backend/requirements-prod.txt` | dependências sem `pgserver`/dev |
| `backend/.dockerignore` | exclui venv, testes, `.env` |
| `render.yaml` | serviço web + variáveis |
| `frontend/vercel.json` | build, SPA fallback, headers |
| `frontend/public/assets/config.json` | base da API configurável |

**Nenhuma migration foi executada.** **Nenhum modelo SQLAlchemy foi alterado.**
**O `.env` não foi tocado.**

---

## 8. Roteiro de execução (quando as credenciais existirem)

### Passo 1 — criar o projeto

1. Painel do Supabase → New project
2. Região: a mais próxima dos usuários
3. Anotar a senha do banco

### Passo 2 — restaurar

```bash
SUPABASE_DIRECT="postgresql://postgres:<senha>@<host>:5432/postgres"

pg_restore --no-owner --no-privileges \
  --dbname="$SUPABASE_DIRECT" \
  backups/flexcurtail-origem-para-supabase-20261129-145412.dump
```

**Use a porta 5432.** O pooler não aceita todo o DDL do restore.

### Passo 3 — validar

```sql
SELECT count(*) FROM reconciliation;          -- 7546
SELECT count(*) FROM evidence_association;    -- 37730
SELECT count(*) FROM audit_event;             -- 32
SELECT count(*) FROM event;                   -- 222096
SELECT left(last_hash,16) FROM audit_chain_state;  -- 0f59ea1888091452
SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal;  -- 1
SELECT last_value FROM audit_event_seq;       -- 4
```

**Os sete valores precisam bater.** Se algum divergir, investigar antes de
apontar o backend.

### Passo 4 — configurar o backend

No Render:

```
FLEXCURTAIL_DATABASE_URL = postgresql+psycopg://postgres.<ref>:<senha>@<host>:6543/postgres
FLEXCURTAIL_DB_SSLMODE   = require
FLEXCURTAIL_DB_POOL_SIZE = 5
FLEXCURTAIL_AMBIENTE     = prod
FLEXCURTAIL_CORS_ORIGINS = https://<app>.vercel.app
```

### Passo 5 — configurar o frontend

Em `frontend/public/assets/config.json`, antes do build:

```json
{ "apiBase": "https://flexcurtail-api.onrender.com/api/v1" }
```

### Passo 6 — validar

| Verificação | Esperado |
|---|---|
| `GET /health` | 200 |
| `GET /health/ready` | 200 `banco:true` |
| `POST /api/v1/auth/login` | 200 + `Set-Cookie` |
| `GET /api/v1/me` (com cookie) | 200 |
| `GET /api/v1/reconciliations` | 200 · 7.546 |

---

## 9. Riscos identificados

| # | Risco | Mitigação |
|---|---|---|
| 1 | Restore pelo pooler falhar parcialmente | usar 5432 |
| 2 | Limite de conexões do plano gratuito | `pool_size=5`, 2 workers |
| 3 | Trigger append-only bloquear ajustes | `pg_restore` o cria após os dados |
| 4 | `alembic upgrade` no banco vazio | **não rodar** — o dump já traz `0017_reports` |
| 5 | CORS bloquear o cookie | `CORS_ORIGINS` explícito, nunca `*` |
| 6 | Hibernação do Render free | primeiro acesso ~30 s; usar `starter` em produção |

### Sobre o risco 5

Com `allow_credentials=True`, o navegador **rejeita** `Access-Control-Allow-
Origin: *`. A origem precisa ser exata. Já é assim em `main.py`
(`allow_origins=s.cors_origin_list`), mas `FLEXCURTAIL_CORS_ORIGINS` precisa
estar preenchido em produção — senão o login retorna 200 e o cookie não é
aceito.

---

## 10. Estado atual

| Etapa | Estado |
|---|---|
| Auditoria do schema | ✅ `AUDITORIA_BANCO_ORIGEM.md` |
| Backup validado | ✅ restore testado, contagens e hash idênticos |
| Backend adaptado para SSL/pooler | ✅ local preservado |
| Artefatos de deploy | ✅ Dockerfile, render.yaml, vercel.json |
| Config de runtime do frontend | ✅ `assets/config.json` |
| **Criação do projeto Supabase** | ⛔ **aguarda credenciais** |
| **Restore no Supabase** | ⛔ **aguarda o projeto** |
| **Validação origem × destino** | ⛔ **aguarda o restore** |

**A migração não pode ser declarada concluída** enquanto os três itens com ⛔
não forem executados. Ter a conexão funcionando não basta — é preciso comparar
as contagens e o hash.
