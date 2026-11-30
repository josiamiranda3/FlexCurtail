# Registro de Execução — FlexCurtail Reconciliation

Diário de bordo. Registra o que foi executado, o que quebrou e por quê.

**Última atualização:** rodada de fechamento técnico.

---

## Estado consolidado

| Camada | Estado | Evidência |
|---|---|---|
| Backend | ✅ **538 testes** | ruff + mypy limpos (42 arquivos) |
| API | ✅ 33 operações | `inventario_api.py` (OpenAPI) |
| Devin | ✅ contrato v1 corrigido | 29 testes |
| Transações | ✅ 5 defesas | 11 testes |
| Auditoria | ✅ 3 camadas | 7/7 · consistência assertada |
| Dados ONS | ✅ 222.096 | soma assertada por categoria |
| Frontend | ✅ 13 seções · 12 páginas | E2E 52/52 |
| Acessibilidade | ✅ 32/32 | contraste WCAG AA medido |
| Build produção | ✅ 274,51 kB | 0 warnings |
| Pacote | ✅ | 0 segredos |
| Deploy publicado | ❌ NOT TESTED | sem credenciais |

---

## Correções desta rodada

### 1. Devin — `idempotent_id` não existe no contrato

**Causa raiz.** O adaptador enviava `corpo["idempotent_id"] = idempotent_id` e
afirmava que isso dava idempotência. A especificação OpenAPI oficial define:

```yaml
idempotent:
  default: false
  type: boolean
```

Não há `idempotent_id`. O campo era inventado; a alegação de idempotência era
falsa.

**Arquivos.** `app/infrastructure/devin.py`, `tests/test_devin.py`,
`docs/DEVIN.md`, `docs/INTEGRACOES.md`

**Solução.**
- Payload passa a usar `idempotent: bool`, omitido quando `false` (default).
- `session_id` (string não vazia) é obrigatório para `criada=True`.
- Timeout diferenciado: o detalhe avisa que a sessão **pode** ter sido criada.
- Endpoint `GET /v1/sessions/{session_id}`; `status` obrigatório no retorno.
- Versão v1 mantida; migração para v3 documentada como futura, não feita.
- Teste proíbe explicitamente `idempotent_id` no payload.

**Testes.** 29 (eram 10). **Resultado:** PASS.

### 2. Auditoria — divergência 3 vs 5 eventos

**Causa raiz.** Não era inconsistência de implementação: os números vinham de
momentos diferentes do banco. Uma execução gerou 3 eventos; outra, depois de
mais operações, gerou 5.

**Arquivos.** `scripts/validar_auditoria.py` (novo), `docs/VALIDACAO.md`

**Solução.** Script que zera a cadeia, executa um conjunto conhecido de
operações e mede cada estágio, com invariante
`verificados == recuperados == persistidos`. Grava
`docs/_auditoria_ultima.json` para que a documentação cite a mesma execução.

**Resultado.** 3 eventos, 3 recuperados, 3 verificados, consistência OK. PASS.

### 3. Transações longas — `idle in transaction` por 25 minutos

**Causa raiz.** `dependencia_sessao()` fazia `close()` sem `rollback()`
explícito. `Session.close()` devolve a conexão ao pool mas não garante o
encerramento da transação. Um `SELECT ... FOR UPDATE` sem commit mantinha o
lock. Sem timeouts no servidor, o lock ficava indefinidamente.

**Arquivos.** `app/core/db.py`, `app/core/config.py`, `tests/test_transacoes.py`

**Solução — cinco defesas.**

1. `rollback()` explícito em `except` **e** em `finally` (idempotente);
2. `pool_reset_on_return='rollback'`;
3. `statement_timeout=120s` — cancela consulta longa;
4. `idle_in_transaction_session_timeout=300s` — **defesa decisiva**: o servidor
   encerra a transação ociosa mesmo que o cliente trave;
5. `medir_transacao()` — log estruturado acima de 30s.

**Testes.** 11. **Resultado:** PASS.

---

## Bugs encontrados durante a própria correção

Registrados porque cada um só apareceu por execução.

### Bug no teste de concorrência

O teste usava ids fixos (`AUD-CONC-{i}`). Em reexecução, colidiam com a PK
`pk_audit_event` de execuções anteriores. O teste falhava alegando problema de
concorrência **que não existia** — o código estava correto (sequências 16, 17,
18, 19 sem colisão). Corrigido com `uuid4()`.

**Lição:** teste que não isola o próprio estado acusa o código por defeito do
teste.

### Limiar de observabilidade exclusivo

`if duracao_ms > limiar` nunca disparava para operação de duração 0 com limiar 0.
O teste de observabilidade revelou. Trocado por `>=`.

### Timeouts não verificáveis por comparação direta

O PostgreSQL exibe `statement_timeout` como `2min`, não `120000`. O teste
comparava texto com inteiro e dava falso negativo. Corrigido com conversão de
unidade explícita.

---

## Comandos

```powershell
$env:FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres:@127.0.0.1:PORT/postgres"

cd backend
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe scripts\preparar_demo.py     # usuario + dados + reconciliacao

# Validacao
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check app tests migrations scripts
.venv\Scripts\python.exe -m mypy app
.venv\Scripts\python.exe scripts\validar_auditoria.py
.venv\Scripts\python.exe scripts\verify_audit_real.py
.venv\Scripts\python.exe scripts\contagens.py
.venv\Scripts\python.exe scripts\inventario_api.py

# Frontend
cd ..\frontend
npx ng serve --port 4300 --proxy-config proxy.conf.json
node scripts\e2e.cjs
node scripts\verify-contrast.cjs
node scripts\verify-ui.cjs

# Pacote
cd ..
backend\.venv\Scripts\python.exe scripts\empacotar.py
```

---

## Armadilha operacional

A suíte inclui migração `alembic downgrade base`, que **apaga todas as tabelas**.
Rodar `pytest` depois de preparar a demonstração deixa o banco vazio.

**Ordem correta:** validar primeiro, preparar a demo por último.

---

## Pendências externas

| Item | Causa | Solução |
|---|---|---|
| Deploy publicado | sem token Vercel/hosting | fornecer credencial |
| CI remoto | sem repositório git | criar repo + push |
| Resend | sem `RESEND_API_KEY` | fornecer chave |
| Firecrawl | sem `FIRECRAWL_API_KEY` | fornecer chave |
| Devin | sem `DEVIN_API_KEY` | fornecer chave |
| Vídeo do hero | sem arquivo de mídia | fornecer MP4 + poster |
| CCEE | **PASS** — descoberta + 67 mil obs. | Plataforma de Integração (mTLS) |
| Concorrência multi-host | ambiente single-process | infraestrutura distribuída |
