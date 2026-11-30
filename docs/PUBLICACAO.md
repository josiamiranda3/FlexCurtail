# Checklist de publicação

Estado: **PREPARED** — toda a configuração está pronta; a publicação em si é
`NOT TESTED` por ausência de credenciais no ambiente.

Este documento separa explicitamente o que está **preparado** do que foi
**executado**.

---

## 1. Frontend (Vercel)

### O que está pronto

| Item | Estado | Evidência |
|---|---|---|
| Build de produção | **PASS** | 274,51 kB (76,78 kB gz), 0 warnings |
| `vercel.json` sem placeholder | **PASS** | nenhum `FLEXCURTAIL_API_URL` literal |
| SPA fallback | **PASS** | rewrite preserva `assets`, `favicon`, extensões |
| URL da API em runtime | **PASS** | `assets/config.json` carregado antes do bootstrap |
| Headers de segurança | **PASS** | `nosniff`, `DENY`, `Referrer-Policy`, `Permissions-Policy` |
| Cache de assets | **PASS** | 1 ano para imutáveis; `no-cache` para `config.json` |
| Nenhuma URL `localhost` no `src` | **PASS** | busca automatizada |
| Lazy loading por rota | **PASS** | 16 chunks separados |

### Variáveis necessárias na Vercel

**Nenhuma.** O build não depende de variável de ambiente: a URL da API é lida
em runtime de `assets/config.json`.

### Passos mínimos

```bash
cd frontend
npm ci
npm run build                    # verifica que compila
npx vercel --prod                # requer token/conta
```

Após o deploy, **editar `dist/frontend/browser/assets/config.json`** com a URL
real do backend e redeployar — ou configurar isso no pipeline. O arquivo é
servido com `no-cache`, então a troca não exige rebuild do bundle JS.

```json
{ "apiBase": "https://api.<seu-dominio>/api/v1" }
```

---

## 2. Backend

### O que está pronto

| Item | Estado | Evidência |
|---|---|---|
| Inicialização | **PASS** | `uvicorn app.main:app` sobe |
| Health / readiness | **PASS** | `/health` e `/health/ready` |
| Migrações | **PASS** | 12 revisões, up/down/up |
| CORS restritivo | **PASS** | `FLEXCURTAIL_CORS_ORIGINS` |
| Erros sem stack trace | **PASS** | `handler_generico` devolve só código + correlationId |
| Logs sem segredo | **PASS** | busca automatizada, nenhum achado |
| Timeouts de banco | **PASS** | `statement_timeout` + `idle_in_transaction` |
| Encerramento de sessão | **PASS** | rollback em `except` e `finally` |
| Guarda de operação destrutiva | **PASS** | 17 testes |
| Cookie seguro em prod | **PASS** | `Secure` quando `AMBIENTE=prod` |

### Variáveis obrigatórias

```bash
FLEXCURTAIL_DATABASE_URL=postgresql+psycopg://usuario:senha@host:5432/banco
FLEXCURTAIL_SECRET_KEY=<48+ caracteres aleatorios>
FLEXCURTAIL_AMBIENTE=prod
FLEXCURTAIL_CORS_ORIGINS=https://<seu-frontend>.vercel.app
```

Gerar a chave:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Variáveis opcionais

```bash
FLEXCURTAIL_RESEND_API_KEY=
FLEXCURTAIL_RESEND_FROM=alertas@seu-dominio.com
FLEXCURTAIL_FIRECRAWL_API_KEY=
FLEXCURTAIL_DEVIN_API_KEY=
```

Sem elas a aplicação funciona; as integrações aparecem como "não configurada".

### Passos mínimos

```bash
cd backend
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

**O backend exige processo persistente.** A Vercel serve funções serverless e
não é adequada. Opções: Railway, Render, Fly.io, ECS, VPS com Docker.

### Ordem de deploy correta

1. Provisionar PostgreSQL e anotar a URL.
2. Configurar as 4 variáveis obrigatórias no host do backend.
3. `alembic upgrade head`.
4. Subir o backend; validar `/health/ready`.
5. Deployar o frontend na Vercel.
6. Editar `assets/config.json` com a URL do backend.
7. Ajustar `FLEXCURTAIL_CORS_ORIGINS` com a origem exata da Vercel.
8. Criar usuário: `python -m app.cli criar-usuario --email ... --senha ... --papel ADMIN`.
9. Popular dados: `python scripts/preparar_demo.py`.

> **Atenção:** `preparar_demo.py` faz ingestão real da ONS (~49 MB). Em produção,
> rode com `FLEXCURTAIL_AMBIENTE=prod` e **sem** `FLEXCURTAIL_ALLOW_DESTRUCTIVE`,
> para que nenhuma limpeza de auditoria seja executada.

---

## 3. Banco de dados

| Item | Estado | Evidência |
|---|---|---|
| Migração em banco limpo | **PASS** | 0001 → 0012 |
| Migração em banco já inicializado | **PASS** | idempotente |
| Constraints e índices | **PASS** | `verify_c1_and_constraints.py` |
| Diff ORM × banco | **PASS** | 0 divergências |
| Trigger append-only | **PASS** | bloqueia UPDATE/DELETE |

### Guarda de operação destrutiva

`app/core/guarda_ambiente.py` exige **duas** confirmações:

1. `FLEXCURTAIL_AMBIENTE` ∈ {`test`, `dev`}
2. `FLEXCURTAIL_ALLOW_DESTRUCTIVE=1`

Protege 5 scripts: `validar_auditoria.py`, `rebuild_audit.py`,
`verify_audit_real.py`, `verify_audit_chain.py`, `run_ci_locally.py`.

Verificado: em `prod`, recusa mesmo com a flag. Em `test` sem a flag, recusa.

---

## 4. O que NÃO foi executado

| Item | Estado | Motivo |
|---|---|---|
| Deploy na Vercel | **NOT TESTED** | sem token/conta |
| Deploy do backend | **NOT TESTED** | sem host provisionado |
| CI no GitHub Actions | **NOT TESTED** | sem repositório git |
| Resend remoto | **NOT TESTED** | sem `RESEND_API_KEY` |
| Firecrawl remoto | **NOT TESTED** | sem `FIRECRAWL_API_KEY` |
| Devin remoto | **NOT TESTED** | sem `DEVIN_API_KEY` |
| CCEE | **PASS** | CKAN público: 200, 7 resources descobertos |
| Concorrência multi-host | **NOT TESTED** | ambiente single-process |

Nenhuma dessas é apresentada como concluída em qualquer documento do projeto.
