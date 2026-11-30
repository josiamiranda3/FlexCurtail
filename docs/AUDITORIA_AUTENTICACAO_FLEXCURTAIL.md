# Auditoria do sistema de autenticação

**Data:** 29/11/2026 · **Correções aplicadas:** **nenhuma** ·
**Resultado:** `DIAGNÓSTICO — 3 DEFEITOS CONFIRMADOS`

---

## 1. Arquitetura de autenticação — como realmente é

**Não usa Supabase Auth.** É autenticação própria do FlexCurtail.

| Camada | Implementação |
|---|---|
| Credencial | tabela `"user"` no PostgreSQL |
| Hash de senha | **PBKDF2-HMAC-SHA256**, 260.000 iterações, salt aleatório |
| Sessão | **JWT** assinado com `secret_key`, em cookie `fc_session` |
| Cookie | `HttpOnly`, `SameSite=lax`, `Secure` quando `ambiente=prod` |
| Validação | dependência FastAPI `usuario_atual` lê o cookie |
| Frontend | `SessaoService` em memória + guard Angular |
| Isolamento | `user_id` nas consultas |

**Supabase é só o PostgreSQL hospedado.** Supabase Auth nunca foi usado — e
não precisa ser.

---

## 2. Fluxo completo do login

```
1. Usuário digita e-mail e senha em /entrar
       ↓
2. SessaoService.login() → POST /api/v1/auth/login {email, senha}
   com withCredentials: true
       ↓
3. Backend: SELECT * FROM "user" WHERE email = lower(trim(email))
       ↓
4. verificar_senha(senha, senha_hash) — PBKDF2
   ↓ falha → 401 "Credenciais invalidas"
   ↓ ok
5. criar_token(usuario_id, papel) — JWT
       ↓
6. response.set_cookie("fc_session", token, httponly, samesite=lax,
                        secure=(ambiente==prod), max_age=480min, path="/")
       ↓
7. Resposta 200 com {usuario, expiraEm}
       ↓
8. SessaoService grava usuario no signal
       ↓
9. Navega para /app/overview
       ↓
10. autenticacaoGuard: sessao.autenticado? → já está em memória → true
       ↓
11. F5 / nova aba → guard chama restaurar() → GET /api/v1/me
    (depende do cookie sobreviver)
```

**Passos 1–10 funcionam em mesma origem.** O passo 11 é onde a arquitetura
cross-origin quebra.

---

## 3. Causa identificada do loop — comprovada

### 3.1 O backend funciona. Provei.

Executei contra o banco local (mesma origem):

```
login: HTTP 200
Set-Cookie: fc_session=<token>
  atributo: HttpOnly
  atributo: Max-Age=28800
  atributo: Path=/
  atributo: SameSite=lax
GET /me com cookie: HTTP 200
logout: HTTP 204
GET /me apos logout: HTTP 401
```

**Autenticação, sessão, restauração e logout funcionam.** O problema não é a
lógica.

### 3.2 O que quebra em produção

| Item | Vercel (frontend) | Render (backend) |
|---|---|---|
| Host | `app.vercel.app` | `api.onrender.com` |
| **eTLD+1** | **`vercel.app`** | **`onrender.com`** |

**São SITES diferentes** — não apenas origens diferentes. E o cookie está:

```python
samesite="lax"
```

**`SameSite=Lax` não é enviado em requisições cross-site feitas por
`fetch`/XHR.** Só em navegação top-level (clicar num link). Um `fetch` para
outro site é bloqueado.

### 3.3 A sequência do loop, com a causa real

```
1. POST /auth/login   → 200
   Set-Cookie: fc_session=...; SameSite=lax
   O navegador RECEBE mas NÃO ARMAZENA — é cross-site.

2. Navega para /app/overview
   autenticacaoGuard → sessao.autenticado === true (está em memória)
   → passa. A tela abre.

3. Usuário aperta F5 (ou abre nova aba)
   Memória zerada. guard → restaurar() → GET /me
   O cookie não existe → 401

4. guard redireciona para /entrar
   loginGuard: usuario === null → libera a tela

5. Usuário digita credenciais de novo  ← o "loop"
```

**O sintoma parece loop de redirecionamento.** A causa é o cookie não
persistir entre sites.

### 3.4 Por que `withCredentials` não resolveu

`withCredentials: true` está aplicado corretamente em `login`, `restaurar` e
`logout`. Ele é **necessário mas não suficiente**: faz o navegador *tentar*
enviar o cookie. Mas o atributo `SameSite=Lax` **proíbe** o envio em contexto
cross-site, independentemente de `withCredentials`.

**Os dois precisam estar certos.** Um está; o outro não.

### 3.5 Uma correção anterior era parcial

O comentário no código afirma:

> *"`withCredentials: true` faz o navegador guardar e reenviar o cookie."*

**Isso está incompleto.** Sem `SameSite=None; Secure`, o navegador continua
descartando. A correção de `withCredentials` foi real e necessária, mas não
suficiente — e registrei isso como se fosse a solução completa.

---

## 4. Problemas no frontend

### F1 — URL da API relativa nas rotas de autenticação *(crítico)*

`SessaoService` injeta `HttpClient` e usa caminhos **fixos**:

```typescript
this.http.post<Sessao>('/api/v1/auth/login', ...)
this.http.get<Usuario>('/api/v1/me', ...)
this.http.post<void>('/api/v1/auth/logout', ...)
```

**Mas o projeto tem `ApiService`, que usa a base configurável:**

```typescript
private get base(): string { return this.config.apiBase; }
```

`SessaoService` **não usa** o `ApiService`. Em produção, `/api/v1/...` resolve
contra a origem do **frontend** (`app.vercel.app`), não do backend.

**Consequência:** em produção, o login chamaria `https://app.vercel.app/api/v1/auth/login`
— que não existe na Vercel. O `vercel.json` até tem um rewrite que exclui
`/api/` justamente para não capturar isso; logo, o resultado é **404**.

Este é um defeito independente do cookie, e mais grave: **o login nem chega ao
backend**.

### F2 — `withCredentials` correto, mas sem o par no backend

Já descrito. O frontend está certo; o backend não fecha o requisito.

### F3 — Guard pode redirecionar em cascata

```typescript
return sessao.restaurar().pipe(
  map((usuario) => usuario !== null ? true : router.createUrlTree(['/entrar'])),
  catchError(() => of(router.createUrlTree(['/entrar']))),
);
```

Não há loop infinito — `restaurar()` tem `catchError` que devolve `null`. **Mas**
se o cookie nunca existe, todo acesso a rota protegida gera um `GET /me` que
falha. Em navegação rápida, isso é uma requisição 401 por transição.

**Não é a causa**, mas amplifica o sintoma.

---

## 5. Problemas no backend

### B1 — `SameSite=lax` impede uso cross-site *(crítico)*

```python
response.set_cookie(
    key=s.session_cookie,
    value=token,
    httponly=True,
    samesite="lax",              # ← impede envio cross-site
    secure=s.ambiente == "prod",
    max_age=s.session_ttl_minutos * 60,
    path="/",
)
```

Para Vercel ↔ Render, precisa ser:

```python
samesite="none",   # exige secure=True
secure=True,
```

**`SameSite=None` só é aceito pelo navegador acompanhado de `Secure`.** Como
`secure` já é `True` em `prod`, a mudança é coerente.

### B2 — CORS default não inclui a origem de produção

```python
cors_origins: str = "http://localhost:4200,http://127.0.0.1:4200"
```

Em produção, `FLEXCURTAIL_CORS_ORIGINS` precisa conter a URL exata da Vercel.
Sem isso, o navegador bloqueia a resposta — e o erro parece falha de login.

**Não é bug de código**, é configuração a preencher no Render.

### B3 — `secret_key` tem default inseguro

```python
secret_key: SecretStr = SecretStr("dev-only-nao-usar-em-producao")
```

Se `FLEXCURTAIL_SECRET_KEY` não for definida em produção, **todos os tokens
seriam assinados com uma chave pública conhecida** — qualquer pessoa poderia
forjar uma sessão.

**Verifiquei que o `render.yaml` não inclui essa variável.** É uma falha de
configuração do artefato de deploy que eu mesmo criei.

### B4 — Logout não invalida o token no servidor

```python
def logout(response: Response) -> Response:
    response.delete_cookie(get_settings().session_cookie, path="/")
```

Remove o cookie no cliente. **O JWT continua válido até expirar** (8 h). Se
alguém tiver capturado o token, ele funciona após o logout.

**Não é a causa do loop**, mas é uma limitação de segurança a registrar.

---

## 6. Problemas na integração com o Supabase

### S1 — Um usuário tem hash inválido

| E-mail | Papel | Hash |
|---|---|---|
| `demo@flexcurtail.test` | ADMIN | `pbkdf2_sha256$260000...` ✅ |
| `sec-admin@flexcurtail.test` | ADMIN | `pbkdf2_sha256$260000...` ✅ |
| `sec-viewer@flexcurtail.test` | VIEWER | `pbkdf2_sha256$260000...` ✅ |
| `auditor@flexcurtail.test` | AUDITOR | **`x...`** ❌ |

O hash começa com `x` — não é PBKDF2. `verificar_senha` retorna `False` para
qualquer senha (o algoritmo não é reconhecido).

**Esse usuário nunca conseguirá logar.** Se for o que o proprietário está
usando, o sintoma é "credenciais inválidas" — não loop.

### S2 — Schema e modelo consistentes

| Item | Estado |
|---|---|
| Tabela | `"user"` (nome reservado, sempre entre aspas) |
| Colunas | `id`, `email`, `nome`, `senha_hash`, `papel`, `ativo`, `criado_em`, `ultimo_login_em` |
| Modelo SQLAlchemy | consistente |
| Migrations 0014–0017 | **não tocam em `"user"`** |
| Constraint `uq_user_email` | presente |
| Check `ck_user_papel_valido` | presente |

**As migrations de IA não afetaram nada da autenticação.**

### S3 — Isolamento por usuário

Verificado nos testes anteriores: as consultas filtram por `user_id`. Não há
vazamento entre usuários.

---

## 7. Situação do usuário administrador

### Já existe? Sim — 4 usuários

| E-mail | Papel | Ativo |
|---|---|---|
| `demo@flexcurtail.test` | ADMIN | sim |
| `sec-admin@flexcurtail.test` | ADMIN | sim |
| `sec-viewer@flexcurtail.test` | VIEWER | sim |
| `auditor@flexcurtail.test` | AUDITOR | sim (mas hash quebrado) |

### Existe mecanismo de registro?

**Não.** Não há endpoint de signup, nem tela de cadastro. Usuários só entram por
script ou SQL direto.

### Existe script de criação de admin?

**Não.** Há `preparar_demo.py`, que cria os usuários de demonstração, mas não há
um `criar_admin.py` para o primeiro administrador real.

### Como as senhas são geradas

```python
def gerar_senha(senha: str) -> str:
    """pbkdf2_sha256$<iteracoes>$<salt_b64>$<hash_b64>"""
    salt = secrets.token_bytes(16)
    derivado = hashlib.pbkdf2_hmac("sha256", senha.encode(), salt, 260_000)
```

**Seguro**: PBKDF2-HMAC-SHA256, 260k iterações, salt aleatório de 16 bytes.

**Nota:** o próprio código registra que *"Em produção, Argon2id seria
preferível"*. PBKDF2 é aceitável (recomendado pelo NIST), mas Argon2id é
superior contra ataques com GPU.

### Procedimento recomendado para o primeiro admin

**Sem inserir senha em texto puro, sem eu escolher credenciais:**

```bash
# O proprietário define o próprio e-mail e senha.
# A senha é lida por getpass e nunca aparece em log/histórico.
python scripts/criar_admin.py
```

O script (a criar) faria:

1. `getpass` para e-mail e senha (com confirmação)
2. Validar formato do e-mail
3. `gerar_senha(senha)` — hash PBKDF2
4. `INSERT INTO "user" (id, email, nome, senha_hash, papel, ativo)`
   com `papel='ADMIN'`, `ativo=true`
5. Recusar se o e-mail já existir
6. Confirmar criação **sem imprimir o hash**

**Não criei o script nem o usuário** — a tarefa proíbe.

---

## 8. Correções necessárias, por prioridade

### P0 — bloqueia o login em produção

| # | Correção | Arquivo | Risco |
|---|---|---|---|
| **1** | `SessaoService` usar `ApiService` (base configurável) em vez de URL relativa | `frontend/src/app/data-access/servicos.ts` | baixo |
| **2** | `samesite` configurável; `"none"` + `secure` quando `ambiente=prod` | `backend/app/api/routers/operacao.py` + `config.py` | baixo |
| **3** | `FLEXCURTAIL_CORS_ORIGINS` com a URL da Vercel | config do Render | nenhum |
| **4** | `FLEXCURTAIL_SECRET_KEY` no Render | `render.yaml` | **alto se esquecido** |

### P1 — necessário antes de usuários reais

| # | Correção | Motivo |
|---|---|---|
| 5 | Script `criar_admin.py` com `getpass` | bootstrap do primeiro admin real |
| 6 | Corrigir o hash de `auditor@flexcurtail.test` (ou desativar) | usuário inutilizável |
| 7 | `SameSite=None` exige `Secure`; validar que `prod` sempre tem HTTPS | segurança do cookie |

### P2 — melhoria, não bloqueia

| # | Correção | Motivo |
|---|---|---|
| 8 | Invalidar token no logout (lista de revogação) | JWT vale 8 h após logout |
| 9 | Argon2id em vez de PBKDF2 | resistência a GPU |
| 10 | Rate limit específico no `/auth/login` | hoje é global (240/min) |
| 11 | `restaurar()` com cache curto no guard | evita 401 por transição |

---

## 9. Matriz de testes

Nenhum teste abaixo foi executado contra produção. É o plano.

| # | Cenário | Esperado | Como verificar |
|---|---|---|---|
| 1 | Login válido | 200 + `Set-Cookie` com `SameSite=None; Secure` | DevTools → Network → Cookies |
| 2 | Senha incorreta | 401 `{"codigo":"NAO_AUTENTICADO"}` | curl |
| 3 | E-mail inexistente | 401 (mesma mensagem — não revela existência) | curl |
| 4 | F5 após login | sessão restaurada, sem voltar ao login | navegar e recarregar |
| 5 | Rota protegida direta | redireciona para `/entrar` se não autenticado | acessar `/app/copilot` |
| 6 | Expiração | após 480 min, 401 → `/entrar` | reduzir `session_ttl_minutos` em teste |
| 7 | Logout | 204, cookie removido, `/me` → 401 | DevTools |
| 8 | Cross-origin | login funciona com Vercel → Render | ambiente real |
| 9 | Cookie enviado | `Cookie: fc_session=...` em `GET /me` | DevTools → Request Headers |
| 10 | Persistência | fechar aba, reabrir → sessão ativa | teste manual |

### Teste adicional que recomendo

**Verificar o atributo do cookie antes de qualquer teste funcional.** Se
`SameSite` não for `None` em produção, os outros 10 falham por consequência:

```bash
curl -i -X POST https://<backend>/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"...","senha":"..."}' | grep -i set-cookie
```

Esperado:

```
Set-Cookie: fc_session=...; HttpOnly; Secure; SameSite=None; Path=/; Max-Age=28800
```

---

## 10. Sequência recomendada para produção

```
1. Corrigir P0-1 (URL no SessaoService)
2. Corrigir P0-2 (SameSite + Secure)
3. Criar scripts/criar_admin.py
4. Deploy do backend no Render com:
     FLEXCURTAIL_DATABASE_URL     (pooler 6543)
     FLEXCURTAIL_SECRET_KEY       ← NÃO ESQUECER
     FLEXCURTAIL_CORS_ORIGINS     (URL da Vercel)
     FLEXCURTAIL_AMBIENTE=prod
     FLEXCURTAIL_DB_SSLMODE=require
5. Deploy do frontend na Vercel com assets/config.json apontando para o Render
6. Criar o admin real via script
7. Executar a matriz de testes (10 cenários)
8. Só então liberar para uso
```

**Nenhum passo foi executado.** Esta é a etapa de diagnóstico.

---

## 11. Resumo dos defeitos

| # | Defeito | Camada | Severidade | É a causa do loop? |
|---|---|---|---|---|
| F1 | URL relativa no `SessaoService` | frontend | **crítico** | **sim** — login nem chega ao backend |
| B1 | `SameSite=lax` cross-site | backend | **crítico** | **sim** — cookie não persiste |
| B3 | `secret_key` default sem env var | deploy | **crítico** | não, mas invalida segurança |
| B2 | CORS default sem origem de prod | config | alto | sim, se não configurado |
| S1 | `auditor` com hash inválido | dados | médio | não — falha de credencial |
| B4 | Logout não revoga token | backend | médio | não |
| F3 | `restaurar()` a cada transição | frontend | baixo | amplifica |

### A conclusão que importa

**Havia dois defeitos independentes, e eu havia corrigido apenas um deles.**

- `withCredentials` — corrigido antes, correto, mas **insuficiente sozinho**
- `SameSite` + URL relativa — **não corrigidos**, são os que faltam

E um terceiro que eu introduzi no `render.yaml`: **falta `FLEXCURTAIL_SECRET_KEY`**.
Sem ela, todo o sistema de sessão usaria uma chave pública.

**Não apliquei nenhuma correção.** Aguardo autorização.
