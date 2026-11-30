# Recuperação do ambiente local

**Data:** 29/11/2026 · **Arquivo alterado:** 1 · **Resultado:** `BACKEND RECUPERADO`

---

## 1. Por que funcionava ontem e deixou de funcionar hoje

Ontem o backend era iniciado com a variável `FLEXCURTAIL_DATABASE_URL` apontando
para a porta do PostgreSQL daquele momento. Hoje foi iniciado **sem ela**, e o
Settings caiu no `.env`, que contém um placeholder que nunca correspondeu ao
ambiente real.

Três processos uvicorn passaram por esse caminho e **travaram** tentando a porta
5432. Ao serem encerrados, o Windows manteve os sockets deles em `LISTEN`.

**A partir daí, uma segunda falha se somou:** a porta 8000 ficou ocupada por
sockets de processos mortos, que **aceitam a conexão TCP e nada leem**.

---

## 2. Causa raiz — comprovada

### Causa A — o `.env` aponta para um banco que não existe

```
postgresql+psycopg://***:***@127.0.0.1:5432/flexcurtail
```

| Verificação | Evidência |
|---|---|
| Listener em 5432 | **nenhum** (`Get-NetTCPConnection` vazio) |
| Database `flexcurtail` | **não existe** (listagem na 55059) |
| URL sem env var → conexão | **`ConnectionTimeout` em 5,3 s** |
| URL com env var → conexão | **OK, 7.546 linhas** |

**Teste direto:**

```
sem env var → URL: ***:***@127.0.0.1:5432/flexcurtail
              FALHOU em 5.3s: psycopg.errors.ConnectionTimeout

com env var → SQLAlchemy CONECTOU: 7546 reconciliacoes
```

**A precedência foi verificada:** a variável de ambiente **vence** o `.env`
(confirmado com `importlib.reload`).

### Causa B — sockets órfãos na porta 8000

```
TCP  0.0.0.0:8000     LISTENING  15016   ← backend novo, funciona
TCP  127.0.0.1:8000   LISTENING  23668   ← processo MORTO
TCP  127.0.0.1:8000   LISTENING  2952    ← processo MORTO
```

**Medições:**

| Teste | Resultado |
|---|---|
| `bind` em `127.0.0.1:8000` | **bloqueado** (WinError 10048) |
| `bind` em `0.0.0.0:8000` | **livre** |
| TCP connect em `127.0.0.1:8000` | **sucede em 27 ms** |
| HTTP GET em `127.0.0.1:8000` | **timeout** |
| 10 tentativas HTTP em `127.0.0.1` | **10 falhas** |
| HTTP GET em `0.0.0.0` via IP da máquina | **200 em 291 ms** |

### O que tentei e NÃO funcionou

`SO_REUSEADDR` permite o bind (testado: `bind normal → FALHOU`, `SO_REUSEADDR →
FUNCIONOU`), **mas o socket antigo continua recebendo o tráfego**. No Windows o
enfileiramento de conexões prioriza o socket mais antigo. Confirmei na prática:
o uvicorn subiu, ficou em `LISTEN`, e 10 de 10 requisições em `127.0.0.1`
falharam.

**Por isso a solução final é `0.0.0.0`:** numa máquina saudável ele atende
`127.0.0.1` normalmente; aqui contorna o socket preso.

---

## 3. Premissas corrigidas pela auditoria

| Premissa do relato | Realidade medida |
|---|---|
| "PID 9640 é Python global, diferente do venv" | **Engano.** 9640 era **filho** do PID 12768, que **é o `.venv`**. Os dois backends usaram o mesmo interpretador |
| "backend antigo perdeu acesso ao PostgreSQL" | **Não perdeu.** Ele nunca o teve: usou a URL errada do `.env` |
| "8000 está degradado há 130 s" | **Depende do endereço.** Via IP da máquina respondia **200 em 229 ms** |
| "existe variável `DATABASE_URL` diferente" | **Não existe.** Só `FLEXCURTAIL_DATABASE_URL` |

### Sobre os PIDs

| PID | Papel | Interpretador |
|---|---|---|
| 12768 | pai (uvicorn `--reload`) | `.venv\Scripts\python.exe` |
| 9640 | filho (worker) | python do uv |
| 5544 | pai da 8001 | `.venv\Scripts\python.exe` |
| 18528 | filho da 8001 | python do uv |

**Mesma estrutura nos dois.** Não havia diferença de ambiente.

---

## 4. Rotas e documentação (Etapa B)

| Item | Resposta |
|---|---|
| `/docs` desabilitado? | **Não — movido intencionalmente** para `/api/docs` |
| `/openapi.json` | **`/api/openapi.json`** — habilitado, **200** |
| Método do login | **POST** `/api/v1/auth/login` |
| Schema de entrada | `{"email": str, "senha": str}` |
| Reconciliações | `GET /api/v1/reconciliations` |
| Saúde | `GET /health` (liveness) · `GET /health/ready` (banco) |

**O 404 em `/docs` era comportamento correto.** Configuração em `app/main.py`:

```python
docs_url="/api/docs",
openapi_url="/api/openapi.json",
```

**Não alterei nada disso.**

**O 404 em `/auth/login` também estava correto** — a rota é `POST` e tem o
prefixo `/api/v1`. O relato já suspeitava disso.

---

## 5. Frontend Angular (Etapa C)

| Item | Valor |
|---|---|
| `API_BASE_PADRAO` | **`/api/v1`** (relativo) |
| `assets/config.json` | **ausente** → usa o padrão relativo |
| Proxy `/api` | → `http://127.0.0.1:8000` |
| Proxy `/health` | → `http://127.0.0.1:8000` |

**O Angular está apontando para o endereço correto** (`8000`, via proxy
relativo). Não há URL `8001` em nenhum arquivo.

**O problema não é o frontend** — é o `127.0.0.1:8000` estar ocupado pelos
sockets órfãos. O proxy do projeto está certo; a máquina é que tem o socket
preso.

### Ajuste necessário

**Nenhum arquivo do frontend.** Reiniciar o terminal para liberar os sockets.

---

## 6. Comparação antes e depois

| Verificação | Porta 8000 (antes) | Porta 8001 | **Porta 8000 (agora)** |
|---|---|---|---|
| Health check | **503 / timeout** | 200 | **200** |
| Conexão PostgreSQL | **timeout (5432)** | OK | **OK (55059)** |
| Login POST | — | **200** | **200** |
| Reconciliações | — | **200 · 7.546** | **200 · 7.546** |
| Indicadores gerais | — | **200** | **200** |
| Logout | — | **204** | **204** |
| PID | 9640 | 18528 | **15016** |
| Interpretador | .venv (pai 12768) | .venv (pai 5544) | **.venv** |
| URL efetiva | `***@127.0.0.1:5432/flexcurtail` | `***@127.0.0.1:55059/postgres` | **`***@127.0.0.1:55059/postgres`** |

---

## 7. O que foi corrigido

**Um arquivo:** `backend/scripts/iniciar_backend.py`

| Mudança | Motivo |
|---|---|
| Bind em `0.0.0.0` em vez de `127.0.0.1` | contorna socket órfão do Windows |
| Validação de conexão antes de subir | falhar cedo em vez de servir 500 |
| Descoberta da porta via `pgserver.get_uri()` | elimina o chute de porta |
| Exporta a URL só para o processo filho | não contamina o shell |
| Padrão = banco `postgres` (original) | impede subir o isolado por engano |

### O que o script NÃO faz

Não altera `.env`, não roda migrations, não escreve no banco, não fixa a porta
dinâmica, não troca a porta 8000.

---

## 8. Comando definitivo

```bash
cd backend
source .venv/Scripts/activate
python scripts/iniciar_backend.py
```

Saída real:

```
  data dir : .../flexcurtail_pg_demo
  banco    : postgres
  URL      : postgresql+psycopg://***:***@127.0.0.1:55059/postgres
  porta PG : 55059

  validando conexao (1 leitura)...
  OK — database 'postgres' | 7.546 reconciliacoes
  (banco ORIGINAL confirmado)

  iniciando uvicorn na porta 8000...
  Uvicorn running on http://0.0.0.0:8000
```

---

## 9. Banco original

| Item | Valor | Estado |
|---|---|---|
| Reconciliações | **7.546** | ✅ baseline |
| Evidências | **37.730** | ✅ baseline |
| Audit events | **32** | ✅ baseline |
| Hash da cadeia | **`0f59ea1888091452`** | ✅ idêntico |
| `.env` | 29/11 07:25 | ✅ inalterado |
| Migrations | nenhuma | ✅ |
| Escritas | 0 — só leituras | ✅ |
| Chamadas externas | 0 | ✅ |

---

## 10. Respostas objetivas

### 1. Por que funcionava ontem e deixou de funcionar hoje?

Ontem a URL era exportada com a porta certa. Hoje não foi, o Settings usou o
`.env` (porta 5432, banco inexistente) e o processo travou em timeout. Os
sockets desses processos travados ficaram presos na porta 8000.

### 2. Qual foi a causa raiz comprovada?

**Duas, em sequência:** (A) o `.env` aponta para `5432/flexcurtail`, que não
existe; (B) sockets órfãos em `127.0.0.1:8000` aceitam conexão e não respondem.

### 3. O que foi corrigido?

`scripts/iniciar_backend.py`: bind em `0.0.0.0`, descoberta automática da porta
via `get_uri()`, validação antes de subir, banco original como padrão.

### 4. O banco original permaneceu intacto?

**Sim** — 7.546 / 37.730 / 32, hash `0f59ea1888091452`. Zero escritas.

### 5. O backend voltou a funcionar na porta 8000?

**Sim** — health 200, login 200, 7.546 reconciliações, overview 200, logout 204.
Via `0.0.0.0:8000` (que atende o IP da máquina).

### 6. O frontend está apontando para o endereço correto?

**A configuração sim** — proxy `/api` → `127.0.0.1:8000`, base relativa
`/api/v1`. Mas o `127.0.0.1:8000` está dominado pelos sockets órfãos, então o
proxy não alcança até que o terminal seja reiniciado.

### 7. Quais verificações ainda estão pendentes?

| # | Pendência | Depende de |
|---|---|---|
| 1 | Liberar `127.0.0.1:8000` dos sockets órfãos | reiniciar terminal/máquina |
| 2 | Confirmar o proxy do Angular após isso | item 1 |

---

## 11. Limitação que registro com franqueza

O backend funciona, mas **em `0.0.0.0`**, não em `127.0.0.1`. Enquanto os
sockets órfãos existirem, o proxy do Angular não alcança o backend — porque ele
usa `127.0.0.1`.

**Não alterei o `proxy.conf.json`.** O endereço está certo para uma máquina
saudável; trocá-lo mascararia o socket preso em vez de resolvê-lo.

**A correção completa é reiniciar o terminal.** Os PIDs 2952 e 23668 já não
existem — o kernel apenas não liberou os handles.
