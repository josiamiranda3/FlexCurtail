# Auditoria final de prontidão para produção — FlexCurtail

**Data:** 29/11/2026 · **Natureza:** inspeção somente-leitura ·
**Alterações:** **nenhuma** · **Deploy:** não executado

---

## Legenda

| Marca | Significado |
|---|---|
| **[FATO]** | comprovado nesta auditoria, por comando ou consulta |
| **[INF]** | inferência a partir do código |
| **[REC]** | recomendação não implementada |

---

## Resumo executivo

**O produto está funcional e o backend sobe limpo. Faltam três coisas — e uma
delas é um defeito de configuração que impediria o login.**

| Item | Estado |
|---|---|
| Backend em ambiente limpo | ✅ **inicia**, `/health` e `/health/ready` 200 |
| Frontend build | ✅ **passa** (1 warning de budget pré-existente) |
| Supabase | ✅ **0017, 24 tabelas, dados íntegros** |
| Testes | ✅ **1312 passed**, ruff/mypy/tsc limpos |
| Git | ❌ **não existe** |
| **`apiBase` relativo** | ❌ **404 no login** |
| Hash de `auditor@` inválido | ⚠️ esse usuário nunca loga |

**Nenhum bloqueador de código.** Dois de configuração e um de processo.

---

## 1. Estado do repositório

### [FATO] Git não existe

```
$ git status
fatal: not a git repository (or any of the parent directories): .git
```

| Verificação | Resultado |
|---|---|
| Repositório inicializado | **NÃO** |
| Branch ativa | não aplicável |
| Alterações não commitadas | não aplicável |
| Arquivos sensíveis rastreados | não aplicável |
| `.gitignore` presente | ✅ sim (corrigido em 29/11) |

**Consequência:** Vercel e Render publicam a partir de repositório Git.
**Sem Git, não há deploy.**

O `.gitignore` cobre `backups/`, `*.dump`, `*.sql.gz`, `.env`, `.venv`,
`node_modules`, `dist` — verificado em 29/11 com `git check-ignore`.

### [FATO] Estrutura

```
Flexcurtail/
├── backend/          FastAPI + Alembic + SQLAlchemy
├── frontend/         Angular 21
├── docs/             ~50 documentos
├── backups/          179 MB (ignorado)
├── scripts/
├── entrega/
├── render.yaml       infra como código
├── .gitignore
└── README.md
```

### [FATO] Artefatos de produção presentes

| Arquivo | Estado |
|---|---|
| `render.yaml` | ✅ 16 variáveis declaradas |
| `backend/Dockerfile` | ✅ |
| `backend/requirements-prod.txt` | ✅ com `reportlab` |
| `backend/.dockerignore` | ✅ |
| `frontend/vercel.json` | ✅ |
| `frontend/public/assets/config.json` | ✅ |
| `backend/.env.example` | ✅ |

---

## 2. Auditoria do frontend

### [FATO] Build de produção

```
npm run build
→ Application bundle generation complete. [10.756 seconds]
→ Output: frontend/dist/frontend
```

| Item | Resultado |
|---|---|
| Build | ✅ sucesso |
| Warning | ⚠️ `landing.component.scss` 22,34 kB vs 22 kB (**335 bytes**, pré-existente) |
| Typecheck (`tsc --noEmit`) | ✅ sem erros |
| Segredos no bundle | ✅ **nenhum** |
| `localhost` no bundle | ✅ **nenhum** |
| Lazy loading | ✅ 28+ chunks |

### [FATO] Navegação alinhada

| Verificação | Resultado |
|---|---|
| Rotas de negócio | **15** |
| Itens no menu | **15** |
| Alinhamento | ✅ |

Rotas: `overview`, `eventos`, `fontes`, `ingestoes`, `precos`, `reconciliacao`,
`cenarios`, `calculos`, `execucoes`, `auditoria`, `configuracoes`, `perfil`,
`copilot`, `relatorios`, `inteligencia`.

### [FATO] SPA fallback correto

`vercel.json`:

```json
{"rewrites": [{"source": "/((?!api/).*)", "destination": "/index.html"}]}
```

Exclui `/api/` do fallback — correto.

### ❌ Bloqueador — `apiBase` relativo

**[FATO]** `frontend/public/assets/config.json`:

```json
"apiBase": "/api/v1"
```

**O próprio arquivo documenta o problema:**

> *"PRODUÇÃO (Vercel + Render): use a URL ABSOLUTA do backend, com HTTPS.*
> *Por que absoluta: o frontend e a API ficam em domínios diferentes. Um*
> *caminho relativo bateria no próprio Vercel e devolveria 404."*

**[FATO]** O `vercel.json` **não tem** rewrite de `/api` para o Render.

**Consequência:** em produção, `POST /api/v1/auth/login` iria para
`https://<app>.vercel.app/api/v1/auth/login` → **404**. **Ninguém consegue
entrar.**

| Campo | Valor |
|---|---|
| Gravidade | **alta — bloqueia o uso** |
| Exige | **configuração** (1 valor, antes do build) |
| Ação | `"apiBase": "https://<backend>.onrender.com/api/v1"` |

**Não é defeito de código** — o `ApiService` lê a base em runtime. É um valor a
preencher.

---

## 3. Auditoria do backend

### [FATO] Instalação limpa

Criei ambiente novo, instalei **somente** `requirements-prod.txt`:

| Verificação | Resultado |
|---|---|
| Instalação | ✅ sucesso |
| `reportlab` | ✅ **5.1.2 presente** |
| `from app.main import app` | ✅ OK |
| Startup com `AMBIENTE=prod` | ✅ **OK** |
| `GET /health` | ✅ **200** |
| `GET /health/ready` | ✅ **200** |

Pacotes-chave: `fastapi 0.165`, `sqlalchemy 2.1.9`, `psycopg 3.3.9`,
`pydantic 2.14.4`, `reportlab 5.1.2`, `uvicorn` (via `[standard]`).

### [FATO] Fail-fast funciona

Sem `SECRET_KEY` válida em `prod`:

```
ERROR app.main: CONFIGURACAO DE PRODUCAO INSEGURA — NAO INICIANDO
- FLEXCURTAIL_SECRET_KEY tem 29 caracteres. Use pelo menos 32
```

**O app recusa iniciar** em vez de subir inseguro. Correto.

### [FATO] Dockerfile

| Item | Valor |
|---|---|
| Base | `python:3.12-slim` |
| Usuário | `flexcurtail` (uid 10001) — **non-root** |
| Porta | `$PORT` (Render injeta) |
| Workers | `WEB_CONCURRENCY` |
| Proxy headers | `--proxy-headers --forwarded-allow-ips='*'` |
| Healthcheck | `HEALTHCHECK` no Dockerfile |

### [FATO] Health e readiness separados

| Endpoint | Toca no banco? |
|---|---|
| `/health` | **não** — responde mesmo com banco lento |
| `/health/ready` | **sim** — `verificar_conexao()` |

Correto: o healthcheck do Render usa `/health` e não derruba o serviço por
lentidão do Supabase.

### [FATO] 16 variáveis no `render.yaml`

Inclui `FLEXCURTAIL_RESEND_FROM` (corrigido em 29/11 — antes era
`..._REMETENTE`, nome que o código nunca lia).

---

## 4. Auditoria do banco

### [FATO] Supabase — o alvo real

| Item | Valor |
|---|---|
| Versão | **PostgreSQL 17.12** (aarch64) |
| Alembic | **`0017_reports`** ✅ |
| Tabelas | **24** ✅ |
| Índices | **74** |
| Constraints | **101** |
| Eventos | **222.096** ✅ |
| Reconciliações | **7.546** ✅ |
| Preços | **101.664** ✅ |
| Evidências | **37.730** ✅ |
| Hash | **`0f59ea1888091452`** ✅ |

**Todos os números batem com o esperado. Nada foi alterado nesta auditoria.**

### ⚠️ [FATO] Divergência no banco local

| Banco (porta 55059) | Alembic | Tabelas |
|---|---|---|
| `postgres` | **`0013_source_health`** | **19** |
| `flexcurtail_fase2` | `0017_reports` | 24 |
| `flexcurtail_test` | `0017_reports` | 24 |

**O banco de desenvolvimento `postgres` está defasado em 4 migrations.**

**Não afeta produção** (Supabase está em 0017), mas afeta quem rodar o backend
localmente contra ele: faltam as tabelas de `0014`–`0017` (incluindo `report`).

| Campo | Valor |
|---|---|
| Gravidade | **média — só desenvolvimento** |
| Exige | `alembic upgrade head` no banco local |
| Bloqueia deploy | **não** |

### [FATO] Conexão

| Item | Valor |
|---|---|
| Driver | `postgresql+psycopg` |
| Pooler | `aws-1-us-west-2.pooler.supabase.com:5432` (Session) |
| SSL | `require` |
| Timeout | configurável (`db_connect_timeout_s`, padrão 10 s) |

**Porta 5432 (session) é a correta** para o runtime — o transaction pooler
(6543) não mantém sessão, e o startup precisa dela.

### RLS

**[FATO]** O projeto **não usa Supabase Auth** — a autenticação é própria
(tabela `"user"`, PBKDF2, JWT em cookie). O acesso ao banco é por conexão
direta com usuário `postgres`, não por `anon`/`authenticated`.

**[INF]** Portanto RLS não é o mecanismo de isolamento aqui — o isolamento é
feito na aplicação (filtro por `usuario_id`). **Isso é consistente** com a
arquitetura, mas significa que **a credencial do banco é altamente privilegiada**
e nunca pode ir para o frontend. Verificado: não vai.

---

## 5. Auditoria de autenticação

### [FATO] Contrato no código

| Item | Implementação |
|---|---|
| Cookie | `HttpOnly=True` |
| SameSite | derivado: `lax` em dev/test, **`none` em prod** |
| Secure | derivado: `True` se prod **ou** SameSite=none |
| Path | `/` |
| Max-Age | `session_ttl_minutos × 60` |
| Logout | `delete_cookie` com **os mesmos atributos** |
| CORS | `allow_origins` explícito + `allow_credentials=True` |
| Wildcard | filtrado de `cors_origin_list` |

**[FATO]** A derivação está documentada e é coerente:

> *"`SameSite=None` sem `Secure` é **descartado** pelo navegador. Forçar
> `secure=True` quando o SameSite é `none` evita o par inconsistente que
> produziria um login sem sessão."*

### [FATO] Frontend envia credenciais

`servicos.ts` usa `{ credenciais: true }` em `/auth/login`, `/me` e
`/auth/logout`.

### Requisitos cross-site que a configuração atende

| Requisito | Atendido |
|---|---|
| Cookie `SameSite=None` | ✅ derivado em prod |
| Cookie `Secure` | ✅ obrigatório com `none` |
| `Access-Control-Allow-Credentials: true` | ✅ |
| `Access-Control-Allow-Origin` **exato** (não `*`) | ✅ wildcard filtrado |
| HTTPS nos dois lados | ⚠️ depende do deploy |

### ⚠️ Não validado — e não posso validar

**[FATO] A autenticação cross-site nunca foi testada entre domínios reais.**

Em 29/11 testei contra o Supabase com `TestClient(base_url="https://...")` e
passou — mas isso é um cliente HTTP simulado, **não um navegador**.

| Teste | Só possível após deploy |
|---|---|
| Cookie `SameSite=None` aceito pelo navegador | ✅ requer 2 domínios reais |
| Preflight `OPTIONS` com a origem da Vercel | ✅ requer origem real |
| Cookie persiste após F5 | ✅ requer navegador |
| Logout remove o cookie cross-site | ✅ requer navegador |

**Não afirmo que a autenticação funciona em produção.** O contrato está correto;
a prova exige o deploy.

### ⚠️ [FATO] Primeiro administrador

| Item | Estado |
|---|---|
| Script dedicado `criar_admin.py` | ❌ **não existe** |
| Comando no CLI | ✅ `python -m app.cli criar-usuario` |
| Usuários no Supabase | 4, **todos `@flexcurtail.test`** |

| E-mail | Papel | Hash válido? |
|---|---|---|
| `demo@flexcurtail.test` | ADMIN | ✅ |
| `sec-admin@flexcurtail.test` | ADMIN | ✅ |
| `sec-viewer@flexcurtail.test` | VIEWER | ✅ |
| **`auditor@flexcurtail.test`** | AUDITOR | ❌ **inválido** |

**O hash do `auditor@` tem 1 caractere** (`len=1`, sem `$`). O formato esperado
é `pbkdf2_sha256$<iter>$<salt>$<hash>` (4 partes, ~90 chars).

**Consequência:** esse usuário **nunca consegue logar** — `verificar_senha` faz
`split("$")` e recebe 1 parte, retornando `False`.

**[INF] Impacto em produção: baixo** — é usuário de teste. Mas se estiver na
demonstração, falha visível.

### [FATO] Não há usuário de produção

Todos são `@flexcurtail.test` — domínio de teste. **O proprietário precisa da
própria conta**, criada via CLI com `getpass` (o CLI já existe).

---

## 6. Auditoria das integrações

### Resend — [FATO] implementado, config externa pendente

| Item | Estado |
|---|---|
| Logging | ✅ `_log` + `_registrar()` (29/11) |
| `FLEXCURTAIL_RESEND_FROM` no `render.yaml` | ✅ corrigido |
| Testes | 30 novos (29/11) |
| Domínio verificado | ❌ **não existe** |
| Remetente atual | `alertas@flexcurtail.local` — **não entrega** |
| **Consumidor no código** | ❌ **nenhum** |

**[FATO]** Nenhum módulo de `app/` chama `notificar()`. A integração está
implementada e **não conectada**.

### Firecrawl — [FATO] SSRF corrigida, coleta não exposta

| Item | Estado |
|---|---|
| Cliente v2 | ✅ |
| `_ip_proibido` com `ipaddress` | ✅ |
| `_resolver_e_validar` (DNS) | ✅ |
| Testes SSRF | 34 testes |
| **Flag de habilitação em produção** | ❌ **não existe ainda** |
| Rota de coleta | ❌ **não existe** |
| Risco residual (redirect) | ⚠️ documentado |

**A flag `firecrawl_coleta_habilitada` foi recomendada mas não implementada.**
Como a rota também não existe, **não há exposição** — a decisão arquitetural de
"desabilitado em produção" está garantida pela ausência da rota.

### Devin — [FATO] bloqueado por quota

| Item | Estado |
|---|---|
| Cliente v3 | ✅ |
| Teste real | ❌ **403 `billing_restricted` / `out_of_quota`** |
| ACUs consumidos | **0** |
| Ação necessária | créditos no painel Devin (**você**) |

**Investigação encerrada por decisão de orçamento.** Não reabrir.

---

## 7. Estado dos módulos

### [FATO] Conectados e funcionais

| Módulo | Backend | Frontend | Dados |
|---|---|---|---|
| Dashboard | ✅ | ✅ | 222.096 / 7.546 |
| Eventos | ✅ | ✅ | ✅ |
| Ingestão (ONS/CCEE) | ✅ | ✅ | ✅ |
| Reconciliação | ✅ | ✅ | ✅ |
| Preços | ✅ | ✅ | 101.664 |
| Cálculos | ✅ | ✅ | ✅ |
| Cenários | ✅ | ✅ | ✅ |
| Fontes | ✅ | ✅ | ✅ |
| Auditoria | ✅ | ✅ | cadeia de hash |
| Perfil/Configurações | ✅ | ✅ | ✅ |

### [FATO] Dependem de serviço externo

| Módulo | Dependência | Estado |
|---|---|---|
| Copilot | Gemini | ✅ testado em real (2 POST) |
| Intelligence | Gemini | ✅ testado (HTTP 200) |
| Reports | Gemini + ReportLab | ✅ PDF gerado (7.262 bytes) |

### [FATO] Implementado sem consumidor

| Componente | Situação |
|---|---|
| `notificar()` (Resend) | nenhum módulo chama |
| `FirecrawlCliente.coletar()` | nenhuma rota expõe |
| `DevinCliente.criar_sessao()` | nenhum módulo chama |

**Isso é intencional nos três casos** — os três são integrações de escopo do
Hack Brasil, não funcionalidades do produto.

---

## 8. Resultados dos testes

### [FATO] Backend

| Rodada | Resultado |
|---|---|
| 1ª | `1 failed, 1311 passed, 14 skipped` |
| **2ª** | **`1312 passed, 14 skipped`** |

**A falha da 1ª rodada é transitória:** `test_gemini_integracao::test_forcar_ignora_cache`
falha por resíduo do cache em `gemini_analysis`. Passa isolado, passa na 2ª
rodada, e já foi observado em 29/11. **Não é regressão.**

### [FATO] Qualidade

| Verificação | Resultado |
|---|---|
| Ruff | **All checks passed** |
| Mypy | **Success em 69 arquivos** |
| TypeScript (`tsc --noEmit`) | **sem erros** |
| Build Angular | **sucesso** |

### O que **não** foi testado

| Teste | Por quê |
|---|---|
| Cookie cross-site real | exige 2 domínios implantados |
| Login em produção | exige deploy |
| Ingestão real | proibido nesta fase |
| Chamadas pagas (Gemini/Firecrawl/Devin) | proibido |

---

## 9. Bloqueadores

### A. BLOQUEADOR DE DEPLOY

| # | Item | Evidência | Ação |
|---|---|---|---|
| **A1** | **Git não inicializado** | `fatal: not a git repository` | `git init` + commit + remoto |
| **A2** | **`apiBase` relativo** | `config.json: "/api/v1"` | valor absoluto do Render |

**A2 é bloqueador de deploy** porque, mesmo com o deploy feito, **o login
retorna 404** — o produto não funciona.

### B. BLOQUEADOR DE PRODUÇÃO

| # | Item | Evidência | Ação |
|---|---|---|---|
| **B1** | Nenhum usuário de produção | 4 contas `@flexcurtail.test` | criar admin via CLI |
| **B2** | Valores não cadastrados no Render | `sync: false` em 16 vars | preencher no painel |
| **B3** | Domínio de e-mail não verificado | sem domínio próprio | comprar/verificar **ou** aceitar `resend.dev` |
| **B4** | Auth cross-site não validada | nunca testada com navegador | testar após deploy |

### C. PENDÊNCIA MANUAL

| # | Item | Onde |
|---|---|---|
| C1 | `FLEXCURTAIL_DATABASE_URL` | Render |
| C2 | `FLEXCURTAIL_SECRET_KEY` (`generateValue`) | Render |
| C3 | `FLEXCURTAIL_CORS_ORIGINS` | Render (após URL da Vercel) |
| C4 | `apiBase` com URL do Render | `config.json`, antes do build |
| C5 | Root Directory = `frontend/` | Vercel |
| C6 | Devin: créditos | painel Devin |

### D. MELHORIA NÃO BLOQUEANTE

| # | Item |
|---|---|
| D1 | Hash do `auditor@` inválido (usuário de teste) |
| D2 | Banco local `postgres` em 0013 (só dev) |
| D3 | Budget do `landing.component.scss` (+335 bytes) |
| D4 | Parser ONS sem testes unitários |
| D5 | 4 melhorias do pré-processamento |
| D6 | Flag `firecrawl_coleta_habilitada` |

### E. DOCUMENTAÇÃO (limitação aceita)

| # | Item |
|---|---|
| E1 | Risco residual de SSRF por redirect remoto |
| E2 | Devin bloqueado por quota |
| E3 | Resend sem consumidor |
| E4 | `notificar()` não conectado |

---

## 10. Plano mínimo de implantação

### Sequência com dependências

```
[1] GIT
    git init · commit inicial · remoto (GitHub)
    ⚠ BLOQUEIA 3, 4 (Vercel e Render publicam de Git)
        ↓
[2] SUPABASE (já pronto)
    verificar 0017 e 24 tabelas — ✅ FEITO nesta auditoria
    nenhuma ação necessária
        ↓
[3] RENDER
    3.1 criar Web Service (Blueprint lê render.yaml)
    3.2 FLEXCURTAIL_DATABASE_URL = pooler 5432 + ?sslmode=require
    3.3 FLEXCURTAIL_SECRET_KEY = generateValue
    3.4 FLEXCURTAIL_AMBIENTE = prod
    3.5 FLEXCURTAIL_CORS_ORIGINS = (aguarda 4.1)
    ⚠ 3.5 depende de 4.1
        ↓
[4] VERCEL
    4.1 criar projeto, Root Directory = frontend/
    4.2 anotar a URL: https://<projeto>.vercel.app
    4.3 config.json: apiBase = https://<render>.onrender.com/api/v1
    4.4 rebuild (o config.json é copiado no build)
    ⚠ 4.3 depende de 3 (URL do Render)
    ⚠ 3.5 depende de 4.2
        ↓
[5] FECHAR O CICLO
    voltar ao Render e preencher CORS_ORIGINS com a URL da Vercel
    redeploy do backend
        ↓
[6] PRIMEIRO ADMIN
    python -m app.cli criar-usuario --email <real> --papel ADMIN
    (via Render Shell ou localmente contra o Supabase)
        ↓
[7] VALIDAÇÃO
    /health 200 · /health/ready 200
    login · F5 mantém sessão · logout · 15 módulos
```

### Ordem crítica — o ciclo CORS

**Há uma dependência circular real:**

```
Render precisa da URL da Vercel (CORS)
Vercel precisa da URL do Render (apiBase)
```

**Solução:** deploy do Render primeiro (com CORS vazio), depois Vercel, depois
voltar e preencher o CORS. **Duas passadas no Render.**

**[FATO] Com CORS vazio, o backend não sobe** em `prod` — o `validar_producao()`
recusa. Então na primeira passada use um valor provisório (a URL da Vercel já
pode ser prevista antes do build, ou use `https://placeholder.vercel.app` e
corrija depois).

---

## 11. Critérios de aceite

| # | Critério | Como verificar |
|---|---|---|
| 1 | Backend responde | `GET /health` → 200 |
| 2 | Banco conectado | `GET /health/ready` → `{"banco":true}` |
| 3 | Login funciona | `POST /auth/login` → 200 + cookie |
| 4 | **Cookie cross-site aceito** | DevTools → Application → Cookies |
| 5 | Sessão persiste | F5 mantém autenticado |
| 6 | Logout funciona | `/me` → 401 após logout |
| 7 | 15 módulos navegam | manual |
| 8 | Dashboard com dados reais | **222.096 / 7.546** |
| 9 | Nenhum 404 de API | DevTools → Network |
| 10 | Logs sem stack trace | painel Render |

**O critério 4 é o único que só o navegador prova.**

---

## 12. Estimativa de esforço

Sem inventar precisão — apenas ordem de grandeza:

| Etapa | Esforço |
|---|---|
| Git + remoto | dezenas de minutos |
| Render (config + deploy) | dezenas de minutos |
| Vercel (config + build) | dezenas de minutos |
| `config.json` + rebuild | minutos |
| Primeiro admin | minutos |
| Validação (10 critérios) | cerca de 1 hora |
| **Total** | **meio período**, sem contar imprevistos |

**Nenhuma linha de código precisa ser escrita** para o deploy — só configuração.

---

## Conclusão

### O que está pronto

Backend que sobe limpo, frontend que compila, Supabase íntegro em 0017, 1312
testes passando, lint e tipos limpos, 15 módulos alinhados, três integrações
implementadas.

### O que falta

**Git** (processo), **`apiBase`** (1 valor), **admin** (1 comando) e **variáveis
no painel** (configuração).

### O que não posso afirmar

**Não afirmo que a autenticação funciona em produção.** O contrato está correto
e testado com cliente HTTP; a prova exige dois domínios reais e um navegador.

**Não afirmo que o projeto está implantado.** Não está.
