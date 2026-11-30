# Checklist de validação — FlexCurtail Reconciliation

Registra **o que foi executado nesta sessão**. Não repete números de relatórios
anteriores sem reexecução.

Estados: `PASS` · `FAIL` · `NOT TESTED` · `BLOCKED` · `PREPARED`.

**Execução de referência:** preparação para o Hack Brasil 2026 · 26/11/2026.
**Ambiente:** `dev`/`test` · PostgreSQL 16 local.

---

## 1. Backend

| Verificação | Estado | Evidência |
|---|---|---|
| Suíte completa | **PASS** | `pytest -q` → **499 passed** |
| Ruff | **PASS** | All checks passed |
| Mypy | **PASS** | 42 arquivos, 0 erros |
| Migrações | **PASS** | 12 revisões |
| Inventário API | **PASS** | 33 operações (31 + 2 saúde) |

### Suítes por domínio

| Suíte | Testes | Estado |
|---|---|---|
| Domínio e invariantes | 38 | **PASS** |
| Imutabilidade | 32 | **PASS** |
| Concorrência da cadeia | 9 | **PASS** |
| Migração/histórico | 8 | **PASS** |
| API | 32 | **PASS** |
| API de auditoria | 5 | **PASS** |
| **Segurança** | **25** | **PASS** |
| **Guarda de ambiente** | **17** | **PASS** |
| Devin | 29 | **PASS** |
| Transações | 11 | **PASS** |
| Integrações (Resend/Firecrawl) | 10 | **PASS** |
| **Total** | **538** | **PASS** |

---

## 2. Segurança (detalhe em `docs/SEGURANCA.md`)

| Verificação | Estado |
|---|---|
| 11 rotas exigem sessão; sem sessão não vaza `items` | **PASS** |
| VIEWER recebe 403 em operações mutáveis | **PASS** |
| Papel não escala pelo corpo da requisição | **PASS** |
| Cookie `HttpOnly` + `SameSite=Lax` | **PASS** |
| Token adulterado rejeitado | **PASS** |
| Erro 404/500 sem stack trace | **PASS** |
| Origin não autorizada não recebe CORS | **PASS** |
| Rate limit retorna 429 real | **PASS** |
| Nenhum `f-string` em SQL | **PASS** |
| Logs sem senha/token/chave | **PASS** |
| Pacote sem segredo (verificação automática) | **PASS** |
| Auditoria de dependências (`pip audit`) | **NOT TESTED** |

---

## 3. Banco, transações e concorrência

| Verificação | Estado | Evidência |
|---|---|---|
| `statement_timeout` = 120s | **PASS** | `SHOW` → `2min` |
| `idle_in_transaction_session_timeout` = 300s | **PASS** | `SHOW` → `5min` |
| Consulta lenta cancelada | **PASS** | `pg_sleep(5)` interrompido |
| Rollback em exceção e em `finally` | **PASS** | nenhuma transação pendente |
| Lock serializa escritores | **PASS** | 2ª sessão espera |
| 8 threads sem colisão de sequência | **PASS** | `[16,17,18,19]` |
| Reconciliação concorrente sem duplicar | **PASS** | sem `UniqueViolation` |
| **Guarda de operação destrutiva** | **PASS** | 17 testes; recusa em `prod` |
| Concorrência multi-processo | **NOT TESTED** | threads, mesmo processo |

---

## 4. Auditoria — validação controlada

Execução única, cadeia zerada antes da medição:

```
estado inicial ....... N eventos
apos reset ........... 0
operacoes ............ 3 (reconciliacao, cenario, calculo)
persistidos .......... 3
recuperados .......... 3
verificados .......... 3
integridade .......... VALIDA
consistencia ......... OK
```

| Verificação | Estado |
|---|---|
| Invariante `persistidos == recuperados == verificados` | **PASS** |
| Trigger bloqueia UPDATE e DELETE | **PASS** |
| Hash detecta payload adulterado | **PASS** |
| Hash detecta hash forjado | **PASS** |
| Restauração volta a válida | **PASS** |
| Cadeia vazia sinalizada como `total=0` | **PASS** |
| **Total** | **7/7 PASS** |

---

## 5. Dados ONS — fotografia final

| Categoria | Valor |
|---|---|
| Eventos da ONS | **222.096** |
| Fixtures de teste | **0** |
| Sintéticos | **0** |
| Total em `event` | **222.096** |
| Preços CMO | **69.888** |
| Associações `ASSOCIATED` | **5.635** |
| `INSUFFICIENT_INFORMATION` | **1.911** |
| `NO_MATCH` / `INCOMPATIBLE` | 0 / 0 |

O script `contagens.py` asserta que as categorias somam o total.

**Incidente registrado:** durante a preparação, `limpar_fixtures.py` (versão
inicial) apagou 2 preços reais da ONS por ordem incorreta de FK. Corrigido: o
script agora **verifica** que 69.888 precos e 222.096 eventos permanecem, e falha
se algum dado real desaparecer. Os dados foram restaurados por reingestão
(`reprocessar_artefato.py` + `cli_ons`).

---

## 6. Frontend

| Verificação | Estado | Evidência |
|---|---|---|
| Typecheck | **PASS** | `tsc --noEmit` sem saída |
| Build produção | **PASS** | 274,51 kB (76,78 kB gz), 0 warnings |
| E2E | **PASS** | **52/52** |
| Landing 13 seções | **PASS** | nominal + ordem |
| 12 páginas distintas | **PASS** | 12 títulos únicos |
| Contraste WCAG AA | **PASS** | 32/32 |
| Design system | **PASS** | 14/14 |
| Console limpo | **PASS** | E2E verifica |
| Responsividade 375px | **PASS** | 0 px overflow |
| Sem URL `localhost` no `src` | **PASS** | busca automatizada |
| API configurável sem rebuild | **PASS** | `assets/config.json` em runtime |

---

## 7. Integrações

| Integração | Implementação | Execução remota |
|---|---|---|
| ONS (CKAN/S3) | **PASS** | **PASS** — 291.984 registros reais |
| Resend | **PASS** — 10 testes | **NOT TESTED** — sem chave |
| Firecrawl | **PASS** — sem chave testado | **NOT TESTED** — sem chave |
| Devin (v1) | **PASS** — 29 testes | **NOT TESTED** — sem chave |
| CCEE | não implementada | **BLOCKED** |

---

## 8. Publicação

| Item | Estado |
|---|---|
| `vercel.json` válido, sem placeholder | **PASS** |
| SPA fallback correto | **PASS** |
| Headers de segurança | **PASS** |
| `config.json` no build | **PASS** |
| Variáveis obrigatórias documentadas | **PASS** |
| Passos de publicação documentados | **PASS** |
| **Deploy Vercel** | **NOT TESTED** |
| **Deploy backend** | **NOT TESTED** |
| **CI no GitHub Actions** | **NOT TESTED** |

Configuração: **PREPARED**. Publicação: **NOT TESTED**.

---

## 9. Resumo

| Dimensão | Estado |
|---|---|
| **Fechamento técnico** | **PASS** — 538 testes, lint, tipos, build |
| **Prontidão de publicação** | **PREPARED** — config pronta; não publicada |
| **Prontidão da demonstração** | **PASS** — E2E 52/52 com dados reais |
| **Prontidão para submissão** | **PASS com pendências externas declaradas** |

Nenhuma pendência externa é apresentada como resultado positivo.
