# Migração e validação — Gemini Flash-Lite

**Data:** 29/11/2026 · **Chamadas reais (tarefa anterior):** 3 de 4 ·
**Chamadas adicionais nesta tarefa:** **0**

> Este documento consolida a migração. O incidente do banco isolado e sua
> recuperação estão em [`RECUPERACAO_INCIDENTE_BANCO_ISOLADO.md`](./RECUPERACAO_INCIDENTE_BANCO_ISOLADO.md).

---

## 1. Migração

| Item | Valor |
|---|---|
| Modelo anterior | `gemini-2.5-flash` (descontinuado, HTTP 404) |
| **Novo modelo** | **`gemini-3.5-flash-lite`** |
| Arquivos alterados | `backend/.env` — **1 linha** |
| Ajustes de código necessários | **2**, nenhum relacionado ao modelo |

### Prova da alteração byte-safe

| Verificação | Resultado |
|---|---|
| Delta de bytes | **+5** (exato: 17 → 22 chars) |
| Prefixo (0..1198) | **idêntico** |
| Sufixo (deslocado +5) | **idêntico** |
| API Key | **não tocada** |

Backup: `backups/env-antes-flash-lite-20261129-072530.env.bak`.

### Os dois ajustes de código

| # | Arquivo | Correção | Motivo |
|---|---|---|---|
| 1 | `copilot_gemini.py` | timestamp monotônico no histórico | mensagens no mesmo µs saíam em ordem arbitrária (`assistant` antes de `user`) |
| 2 | `gemini_tools.py` | `role: "function"` → **`role: "user"`** | **a API rejeitou `function` com HTTP 400** |

**Nenhum ajuste foi necessário nos schemas, parsers ou orçamento.** Os 7
parâmetros enviados são todos suportados pelo Flash-Lite.

---

## 2. Testes

| Item | Resultado |
|---|---|
| **Suíte completa** | **1117 passed, 14 skipped, 0 failed** |
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 69 source files** |
| Build Angular | **não aplicável** — frontend não alterado |

### Testes novos nesta fase

| Arquivo | Testes | Foco |
|---|---|---|
| `test_gemini_flash_lite.py` | 26 | configuração, parâmetros, orçamento, fallback |
| `test_copilot_function_calling.py` | 21 | protocolo corrigido, `role`, correspondência call/response |
| `test_guarda_destrutiva.py` | 29 | proteção contra TRUNCATE indevido |

**Total: 76 testes novos.** Nenhum teste existente foi removido.

### Os 14 skips

Todos explícitos e legítimos:
- 7 de `test_migrations_db.py` — reset de schema exige `ALLOW_SCHEMA_RESET=1`
- 3 de `test_fase03_migration_history.py` — idem
- 4 de guarda destrutiva em banco não descartável

---

## 3. Validação real — resultado da execução anterior

> Executada em 29/11 às 07:30, com `gemini-3.5-flash-lite`. **Não repetida.**

| Módulo | Chamada | HTTP | JSON / Function Calling | Parser | Resultado |
|---|---:|---|---|---|---|
| **Analyst** | 0 de 1 | — | — | — | **BLOQUEADO** *(desbloqueado em 29/11 — ver CONCLUSAO)* |
| **Intelligence** | 1 de 1 | **200** | JSON completo | **OK** | **APROVADO** |
| **Copilot** | 2 POST | **400** | `functionCall` OK; retorno falhou | parcial | **REPROVADO** |
| **Relatórios** | 1 de 1 | **200** | JSON completo + PDF | **OK** | **APROVADO** |

### Métricas reais

| Módulo | `promptTokenCount` | `candidatesTokenCount` | `totalTokenCount` | `finishReason` |
|---|---:|---:|---:|---|
| Intelligence | 437 | 424 | **861** | **STOP** |
| Copilot | 500 | 80 | 580 *(turno 1)* | STOP |
| Relatórios | 720 | 391 | **1.111** | **STOP** |
| **Total** | **1.657** | **895** | **2.552** | — |

**O orçamento de 4.000 por módulo é folgado**: uso real de 10–11% em
Intelligence e Relatórios. `finishReason=STOP` nos dois — **sem truncamento**.

### O bloqueio do Analyst

```
NaoEncontrado: associacao nao encontrado: AS-000978bd8a864718
```

A associação foi apagada pelo TRUNCATE do incidente. **Zero requisições HTTP**
foram feitas. Não é falha do módulo.

**Após a restauração**, essa associação continua ausente — ela não existe no
backup de 27/11 (foi criada depois, pela Fase 5). **O Analyst segue bloqueado**
até que uma associação válida seja escolhida.

### A reprovação do Copilot

```
HTTP 400: Role 'function' is not supported.
          Please use a valid role: user, model.
```

**Achado importante:** o `functionDeclarations` **funcionou** — o modelo pediu
`resumo_por_veredito`, a ferramenta executou read-only e retornou 1 linha. O que
quebrou foi o turno de retorno.

**Corrigido nesta tarefa.** `turno_funcao` agora usa `role: "user"`. Coberto por
21 testes, incluindo um que falha se `role: "function"` voltar.

**Não revalidado com o provedor** — a tarefa proíbe chamadas adicionais.

---

## 4. Correções desta tarefa

### 4.1 Copilot — protocolo de Function Calling

| Antes | Depois |
|---|---|
| `{"role": "function", "parts": [{"functionResponse": ...}]}` | `{"role": "user", "parts": [{"functionResponse": ...}]}` |

O nome em `functionResponse.name` continua idêntico ao do `functionCall.name` —
verificado por teste.

### 4.2 Proteção contra operações destrutivas

Ver `RECUPERACAO_INCIDENTE_BANCO_ISOLADO.md`, seção 6. Resumo:

| Arquivo | Antes | Depois |
|---|---|---|
| `test_fase01_db.py` | `skipif(not URL)` | guarda destrutiva |
| `test_fase02_db.py` | **sem guarda** | guarda destrutiva |
| `test_fase03_concurrency.py` | **sem guarda** | guarda destrutiva |

### 4.3 limpar_fixtures — dois bugs

| Bug | Efeito | Correção |
|---|---|---|
| `id LIKE 'EVT-TEST-%' OR source_id='SYNTH-DEMO'` | apagava `EVT-SYN-*` do dataset | predicado só por prefixo de ID |
| `NOT IN (subquery)` | **320 s** para 22k×222k | `NOT EXISTS` → **0,23 s** (1.400×) |

Também: `DELETE FROM execution` protegido por checagem de FK, que falhava
quando uma reconciliação de fixture sobrevivia.

**Resultado:** `test_limpeza_atomica.py` passou de **25 min com 7 falhas** para
**11 s com 9 aprovados**.

---

## 5. Integridade

| Item | Valor | Estado |
|---|---|---|
| **Banco ORIGINAL** | 222.096 ev / **7.546** rec / **37.730** evd / 32 aud | **INTACTO** |
| **Hash da cadeia (original)** | **`0f59ea1888091452`** | **idêntico** |
| Migration (original) | `0013_source_health` | **não alterada** |
| `.env` | só `GEMINI_MODELO` mudou | API Key intacta |
| Porta 8000 | não tocada | — |
| Deploy | nenhum | — |
| Firecrawl / Resend / Devin | **0 chamadas** | — |

### Banco isolado (após restauração final)

| Item | Valor |
|---|---|
| Fonte | `flexcurtail-fase2-antes-fase5-20261128-015847.dump` |
| `event` | 222.096 |
| `reconciliation` | **22.224** *(baseline anterior: 26.844 — perda de 4.620)* |
| `evidence_association` | **111.120** *(baseline: 134.220)* |
| `audit_event` | 20 |
| `user` | 4 |
| Migration | `0017_reports` |
| Hash da cadeia | novo (cadeia reconstruída) |

### Registro `FALHA_PROVEDOR`

A tarefa pede para não apagá-lo. **Ele foi apagado pelo TRUNCATE**, não por
decisão. Estava em `gemini_analysis` e não existe em nenhum dump — **irrecuperável**.

Registro como perda permanente, causada pelo meu erro.

### Divergência na especificação

A tarefa cita *"Evidências: 32"*. O valor real é **37.730 evidências**; 32 é o
número de `audit_event`. Registro a divergência.

---

## 6. Situação por módulo

| Módulo | Implementação | Testes offline | Validação real | Estado |
|---|---|---|---|---|
| **Analyst** | ✅ pronta | ✅ 26+ | ⛔ sem chamada (associação inexistente) | **BLOQUEADO** |
| **Intelligence** | ✅ pronta | ✅ | ✅ HTTP 200, JSON, parser, STOP | **APROVADO** |
| **Copilot** | ✅ **corrigido** | ✅ 21 | ❌ HTTP 400 (corrigido, não revalidado) | **PENDENTE DE VALIDAÇÃO REAL** |
| **Relatórios** | ✅ pronta | ✅ | ✅ HTTP 200, JSON, PDF, STOP | **APROVADO** |

### Distinção exigida

| Módulo | Implementação | Testes | Validação real |
|---|---|---|---|
| Intelligence | completa | passam | **comprovada** |
| Relatórios | completa | passam | **comprovada** |
| Copilot | completa e corrigida | passam | **falhou antes da correção** |
| Analyst | completa | passam | **nunca executada** |

---

## 7. Chamadas reais

| Momento | Módulo | Chamadas | Resultado |
|---|---|---|---|
| Tarefa anterior (07:30) | Analyst | 0 | bloqueado antes do HTTP |
| Tarefa anterior (07:30) | Intelligence | 1 | HTTP 200 |
| Tarefa anterior (07:30) | Copilot | 2 POST | HTTP 400 no retorno |
| Tarefa anterior (07:30) | Relatórios | 1 | HTTP 200 |
| **Esta tarefa** | **todos** | **0** | — |

**Nenhuma chamada real nesta tarefa.** Nenhum retry em nenhum momento.

---

## 8. Pendências

| # | Item | Prioridade |
|---|---|---|
| 1 | Escolher associação existente para validar o Analyst | alta |
| 2 | Revalidar o Copilot com `role: "user"` | alta |
| 3 | Decidir sobre os 4.620 registros perdidos do isolado | média |
| 4 | Restaurar `EVT-SYN-*` (dataset sintético) se necessário | baixa |

### Sobre o item 1

A associação `AS-000978bd8a864718` não existe mais em nenhum backup. Para
validar o Analyst é preciso escolher uma associação do dataset restaurado.

### Sobre o item 3

O isolado tem **22.224** reconciliações, não 26.844. Tentei regenerar e produzi
**148.176** — número 5,5× maior, porque o caminho atual reconcilia todos os
eventos do dia, diferente do fluxo da Fase 5. **Abortei e mantive o backup
verificável.** Um banco de fonte conhecida vale mais que um regenerado por
suposição.
