# Correções P0 de autenticação

**Data:** 29/11/2026 · **Correções aplicadas:** 4 de 4 · **Deploy:** nenhum

---

## 1. Resumo

As quatro correções P0 estão implementadas e cobertas por **38 testes novos**.

| # | Correção | Estado |
|---|---|---|
| F1 | `SessaoService` usa `ApiService` | **CONCLUÍDO** |
| B1 | `SameSite=None` + `Secure` em produção | **CONCLUÍDO** |
| B2 | `SECRET_KEY` obrigatória em produção | **CONCLUÍDO** |
| B2 | CORS com origem exata, sem wildcard | **CONCLUÍDO** |

---

## 2. F1 — URL do `SessaoService`

### O defeito

As três chamadas de autenticação usavam caminho **relativo fixo**:

```typescript
this.http.post<Sessao>('/api/v1/auth/login', ...)
this.http.get<Usuario>('/api/v1/me', ...)
this.http.post<void>('/api/v1/auth/logout', ...)
```

Em produção isso resolve contra a origem do **frontend** (`app.vercel.app`),
onde `/api/v1` não existe. O login dava **404 sem nunca chegar ao FastAPI**.

### A correção

**`api.service.ts`** — ganhou a opção `credenciais`:

```typescript
export interface OpcoesHttp {
  readonly credenciais?: boolean;
}

get<T>(caminho, params?, opcoes: {...} & OpcoesHttp = {}) {
  const { credenciais = false } = opcoes;
  this.http.get<T>(`${this.base}${caminho}`, {
    params, withCredentials: credenciais,
  })
}

post<T>(caminho, corpo?, params?, opcoes: OpcoesHttp = {}) { ... }
```

**`servicos.ts`** — as três rotas passam pelo `ApiService`:

```typescript
this.api.post<Sessao>('/auth/login', { email, senha }, undefined,
                       { credenciais: true })
this.api.get<Usuario>('/me', {}, { credenciais: true })
this.api.post<void>('/auth/logout', {}, undefined, { credenciais: true })
```

### Decisão: uma única configuração de URL

O `ApiService` já prefixa `this.base` vindo de `ConfigAppService`
(`assets/config.json → apiBase`). **Não criei uma segunda configuração.**
O `SessaoService` deixou de injetar `HttpClient` — só usa `ApiService`.

O import de `HttpClient` foi removido de `servicos.ts`.

---

## 3. B1 — SameSite e Secure

### O defeito

```python
response.set_cookie(..., samesite="lax", secure=s.ambiente == "prod")
```

Vercel (`vercel.app`) e Render (`onrender.com`) são **sites diferentes**
(eTLD+1 distintos). `SameSite=Lax` faz o navegador **descartar** o cookie em
`fetch` cross-site — login 200, nenhuma sessão.

### A correção

**`config.py`** — dois campos novos:

| Campo | Default | Papel |
|---|---|---|
| `session_samesite` | `""` | vazio = deriva do ambiente |
| `session_secure` | `None` | vazio = deriva do ambiente |

**Propriedades derivadas:**

```python
@property
def cookie_samesite(self) -> str:
    if self.session_samesite:
        return self.session_samesite.lower()
    return "none" if self.em_producao else "lax"

@property
def cookie_secure(self) -> bool:
    if self.session_secure is not None:
        return self.session_secure
    # `SameSite=None` sem `Secure` é descartado pelo navegador.
    return self.em_producao or self.cookie_samesite == "none"
```

**Comportamento verificado:**

| Ambiente | SameSite | Secure |
|---|---|---|
| `dev` | `lax` | False |
| `test` | `lax` | False |
| **`prod`** | **`none`** | **True** |

### Detalhe que evita uma regressão sutil

`SameSite=None` **só é aceito com `Secure`**. Se alguém forçar
`session_samesite=none` em dev sem `secure`, a derivação liga `secure`
automaticamente. Há teste para isso.

### `logout` precisava do mesmo ajuste

`delete_cookie` exige os **mesmos atributos** do `set_cookie`. Com `Secure`
ativo em produção e o delete sem ele, o navegador trataria como cookies
distintos — **a sessão sobreviveria ao logout**.

```python
response.delete_cookie(
    key=s.session_cookie, path="/", httponly=True,
    samesite=s.cookie_samesite, secure=s.cookie_secure,
)
```

**`HttpOnly` foi preservado nos dois.** Não removi para facilitar teste.

---

## 4. B2 — SECRET_KEY obrigatória

### O defeito

```python
secret_key: SecretStr = SecretStr("dev-only-nao-usar-em-producao")
```

String **pública, no código**. Se a variável não fosse definida em produção,
todo token seria assinado com ela — **qualquer pessoa poderia forjar ADMIN**.

### A correção: falhar em vez de avisar

```python
def validar_producao(self) -> list[str]:
    if not self.em_producao:
        return []
    problemas = []
    chave = self.secret_key.get_secret_value() if self.secret_key else ""
    if not chave:
        problemas.append("FLEXCURTAIL_SECRET_KEY ausente...")
    elif chave == "dev-only-nao-usar-em-producao":
        problemas.append("...valor padrão de desenvolvimento...")
    elif len(chave) < 32:
        problemas.append(f"...tem {len(chave)} caracteres...")
    ...
```

E no `lifespan` do FastAPI:

```python
async def lifespan(app):
    configurar_logging()
    _validar_configuracao_de_producao()   # levanta RuntimeError
    yield
```

**Por que exceção e não log:** um log não impede o serviço de subir. Servir
com autenticação quebrada é pior que não servir.

### Comportamento verificado

| Cenário | Resultado |
|---|---|
| `dev`, sem chave | **INICIOU** |
| `test`, sem chave | **INICIOU** |
| `prod`, chave padrão | **RECUSOU** |
| `prod`, chave curta | **RECUSOU** |
| `prod`, chave forte (64 hex) | **INICIOU** |

Mensagem emitida:

```
======================================================================
  CONFIGURACAO DE PRODUCAO INSEGURA — NAO INICIANDO
======================================================================
  - FLEXCURTAIL_SECRET_KEY tem 29 caracteres. Use pelo menos 32.

  Defina as variaveis no painel do provedor e reinicie.
  Nenhum dado foi alterado. O servico nao aceitou requisicoes.
======================================================================
```

### Documentação da rotação

Trocar a chave **invalida todas as sessões emitidas**. Isso é aceitável e
esperado — registrado no próprio `render.yaml`.

---

## 5. CORS — origem exata

### O defeito

`cors_origins` default era só `localhost`. Em produção, sem a variável, o
navegador bloquearia a resposta — e o erro pareceria falha de login.

### A correção

**`config.py`** — `*` é filtrado:

```python
@property
def cors_origin_list(self) -> list[str]:
    origens = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
    return [o for o in origens if o != "*"]
```

**Por quê:** com `allow_credentials=True`, o navegador **rejeita**
`Access-Control-Allow-Origin: *` e descarta a resposta. O wildcard é removido
na origem, em vez de quebrar silenciosamente.

`validar_producao()` também recusa lista vazia em produção.

### `render.yaml`

```yaml
- key: FLEXCURTAIL_SECRET_KEY
  generateValue: true        # 256 bits gerados pelo Render, nunca no repo

- key: FLEXCURTAIL_CORS_ORIGINS
  sync: false                # preencher com a URL da Vercel
```

Total: **17 variáveis**.

---

## 6. Testes

`backend/tests/test_auth_p0.py` — **38 testes**.

| Grupo | Testes | Cobre |
|---|---|---|
| SameSite/Secure | 11 | derivação por ambiente, override, `none`+`secure`, HttpOnly, delete_cookie |
| SECRET_KEY | 8 | padrão, curta, forte, dev/test, fail-fast no lifespan |
| CORS | 5 | wildcard filtrado, vírgulas, `allow_credentials`, render.yaml |
| URL do frontend | 8 | ApiService, sem HttpClient nas rotas, 3 chamadas com credenciais |
| Cookie real | 6 | `Set-Cookie` de verdade, sessão, logout → 401, credencial inválida |

### Resultados

| Execução | Resultado |
|---|---|
| `test_auth_p0.py` | **38 passed** |
| **Suíte completa** | **1207 passed, 14 skipped, 0 failed** (era 1169) |
| Ruff | **All checks passed** |
| Mypy | **Success em 69 arquivos** |
| Build Angular | **PASS** — 289,39 kB (81,77 kB gzip) |
| Typecheck TS | **PASS** |

### Os 10 cenários exigidos

| # | Cenário | Coberto por |
|---|---|---|
| 1 | Frontend usa a URL configurada | `TestUrlDoFrontend` (8 testes) |
| 2 | Login chega ao FastAPI | `test_login_emite_cookie_httponly` |
| 3 | Login válido estabelece sessão | `test_sessao_funciona_e_logout_invalida` |
| 4 | Cookie com HttpOnly/None/Secure em prod | `TestCookieCrossSite` (11) |
| 5 | Cross-site envia o cookie | verificação estática + derivação |
| 6 | Restauração de sessão | `test_sessao_funciona_e_logout_invalida` |
| 7 | Logout encerra sessão | idem |
| 8 | Após logout, 401 | idem |
| 9 | Origem não autorizada rejeitada | `TestCors` |
| 10 | Backend não inicia com chave padrão | `TestSecretKeyProducao` + teste manual |

### Limitação honesta do teste 5

**Não testei cross-site com navegador real.** Testar `SameSite=None` exige um
navegador de verdade em dois domínios distintos — o `TestClient` não aplica
política SameSite. O que verifiquei:

- A derivação produz `none` + `secure` em produção (teste unitário)
- O `set_cookie` usa essas propriedades (verificação estática)
- `withCredentials` está nas três chamadas (verificação estática)

**A prova final será em produção**, com DevTools mostrando
`SameSite=None; Secure` no `Set-Cookie` e o cookie em `Request Headers` do
`GET /me`.

---

## 7. Arquivos alterados

| Arquivo | Alteração |
|---|---|
| `frontend/src/app/data-access/api.service.ts` | `OpcoesHttp`, `credenciais` em `get`/`post` |
| `frontend/src/app/data-access/servicos.ts` | 3 rotas via `ApiService`; remove `HttpClient` |
| `backend/app/core/config.py` | `session_samesite`, `session_secure`, `em_producao`, `cookie_samesite`, `cookie_secure`, `validar_producao()`, CORS sem `*` |
| `backend/app/api/routers/operacao.py` | `set_cookie` e `delete_cookie` com atributos derivados |
| `backend/app/main.py` | `_validar_configuracao_de_producao()` no lifespan |
| `render.yaml` | `SECRET_KEY` com `generateValue`; CORS documentado |
| `backend/tests/test_auth_p0.py` | **novo** — 38 testes |

---

## 8. Variáveis a cadastrar no Render

| Variável | Como obter | Obrigatória |
|---|---|---|
| `FLEXCURTAIL_DATABASE_URL` | painel Supabase → Session Pooler, porta **6543** | **sim** |
| `FLEXCURTAIL_SECRET_KEY` | **`generateValue: true`** — Render gera | **sim** |
| `FLEXCURTAIL_CORS_ORIGINS` | URL da Vercel, com `https://` | **sim** |
| `FLEXCURTAIL_DB_SSLMODE` | já em `require` no yaml | já definida |
| `FLEXCURTAIL_AMBIENTE` | já em `prod` no yaml | já definida |

### Depende da URL da Vercel

**Apenas `FLEXCURTAIL_CORS_ORIGINS`.** Deve ser a origem **exata**:

```
https://flexcurtail.vercel.app
```

- com `https://`
- sem barra no final
- sem `*`
- se houver domínio próprio, usar o domínio próprio
- múltiplas origens separadas por vírgula

**Ordem recomendada:** publicar o frontend primeiro (para ter a URL), depois
preencher essa variável, depois publicar o backend. Ou publicar o backend com
um valor provisório e ajustar após.

---

## 9. Preservação

| Item | Estado |
|---|---|
| Banco local | **7.546 / 37.730** · hash `0f59ea1888091452` |
| `.env` | 29/11 07:25 — **não alterado** |
| Schema do Supabase | **não alterado** |
| Migrations | **nenhuma executada** |
| Usuários | **nenhum criado ou alterado** |
| Senhas | **nenhuma redefinida** |
| Deploy (Vercel/Render) | **nenhum** |
| `criar_admin.py` | **não implementado** (fora do escopo) |
| P2 | **não implementado** (fora do escopo) |
| Segredos em arquivo | **zero ocorrências** |

---

## 10. Pendências para a próxima etapa

| # | Item | Bloqueia o quê |
|---|---|---|
| 1 | Publicar o frontend → obter URL da Vercel | preencher `CORS_ORIGINS` |
| 2 | Publicar o backend no Render | tudo |
| 3 | Cadastrar as 3 variáveis obrigatórias | login |
| 4 | **Validar o cookie em produção** (DevTools) | confirmação real |
| 5 | `scripts/criar_admin.py` (P1) | primeiro admin real |
| 6 | Corrigir o hash de `auditor@flexcurtail.test` (P1) | esse usuário |

### Sobre o item 4

É o único teste que **não posso fazer localmente**. Precisa de dois domínios
reais. Verificação:

```bash
curl -i -X POST https://<backend>/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"...","senha":"..."}' | grep -i set-cookie
```

Esperado:

```
Set-Cookie: fc_session=...; HttpOnly; Secure; SameSite=None; Path=/; Max-Age=28800
```

Se vier `SameSite=lax`, algo não pegou — e o login falhará com F5.
