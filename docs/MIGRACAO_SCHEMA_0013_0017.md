# Migração do schema Supabase — 0013 → 0017 concluída

**Data:** 29/11/2026 · **Revisão anterior:** `0013_source_health` ·
**Revisão atual:** **`0017_reports`** · **Resultado:** `CONCLUÍDO E VALIDADO`

---

## 1. Resultado

**O schema do Supabase está em `0017_reports`. Todos os dados originais foram
preservados e as 5 tabelas de IA foram criadas.**

| Verificação | Esperado | Obtido |
|---|---|---|
| Revisão Alembic | `0017_reports` | **`0017_reports`** |
| Tabelas | 24 | **24** |
| Índices | 74 | **74** |
| Constraints | 101 | **101** |
| FKs | 23 | **23** |
| `event` | 222.096 | **222.096** |
| `reconciliation` | 7.546 | **7.546** |
| `evidence_association` | 37.730 | **37.730** |
| hash | `0f59ea1888091452` | **idêntico** |

---

## 2. Etapa 1 — Backup de segurança

### O obstáculo

O `pg_dump` do projeto **não tem SSL**:

```
pg_dump: error: sslmode value "require" invalid when SSL support is not
                compiled in
```

Usá-lo enviaria 222 MB de dados de auditoria **em texto claro**. Inaceitável.

### A solução

`backend/scripts/backup_supabase.py` — dump lógico via `psycopg` (que tem TLS),
reconstruindo o schema do catálogo do PostgreSQL:

| Objeto | Fonte do DDL |
|---|---|
| Colunas e tipos | `information_schema.columns` + `format_type()` |
| Defaults | `pg_get_expr(adbin)` |
| Constraints | `pg_get_constraintdef(oid)` |
| Índices | `pg_get_indexdef(oid)` |
| Funções | `pg_get_functiondef(oid)` |
| Triggers | `pg_get_triggerdef(oid)` |
| Sequências | `pg_sequences` |

**Nada inferido** — todo DDL vem do próprio servidor.

### Arquivo gerado

| Item | Valor |
|---|---|
| Nome | `supabase-0013_source_health-completo-20261129-213414.sql` |
| Local | `backups/` (fora de controle de versão) |
| Tamanho | **123,77 MB** |
| Criado | 29/11/2026 18:34:49 |
| Revisão | `0013_source_health` |

### Validação do backup

| Objeto | Quantidade |
|---|---:|
| Tabelas | **19** |
| Blocos COPY | **19** (19 terminadores) |
| FKs | **21** |
| Constraints | **94** |
| Índices | **32** |
| Triggers | **1** |
| Funções | **1** |

**BACKUP VALIDADO.** Ordem do arquivo: funções → tabelas → sequências → dados →
constraints → índices → triggers. O trigger append-only vem por último, senão
bloquearia o `COPY`.

---

## 3. Etapa 2 — Conferência pré-migration

Executada **no Supabase**, não no local:

| Item | Resultado |
|---|---|
| Database | `postgres` |
| User | `postgres` |
| Versão | **PostgreSQL 17.12** |
| Revisão | **`0013_source_health`** |
| Tabelas | **19** |
| `event` | **222.096** |
| `reconciliation` | **7.546** |
| `evidence_association` | **37.730** |
| `price_observation` | **101.664** |
| `audit_event` | **32** |
| hash | **`0f59ea1888091452`** |
| sequência | **4 / True** |
| trigger public | **1** |
| função append-only | **1** |

**Tudo conforme. Autorização aplicável.**

---

## 4. Etapa 3 — `alembic upgrade head`

```
INFO  Running upgrade 0013_source_health -> 0014_gemini_analysis
INFO  Running upgrade 0014_gemini_analysis -> 0015_gemini_intelligence
INFO  Running upgrade 0015_gemini_intelligence -> 0016_copilot
INFO  Running upgrade 0016_copilot -> 0017_reports
```

**As quatro migrations aplicaram sem erro.** Nenhum arquivo de migration foi
alterado durante a execução.

### O que foi criado

| Migration | Tabelas | Índices |
|---|---|---|
| 0014 | `gemini_analysis` | 3 |
| 0015 | `gemini_intelligence` | 3 |
| 0016 | `copilot_conversation`, `copilot_message` | 2 |
| 0017 | `report` | 2 |
| **Total** | **5** | **10** |

### As 2 FKs criadas

```
gemini_analysis.fk_gemini_analysis_associacao_id_reconciliation
copilot_message.fk_copilot_message_conversa_id_copilot_conversation
```

---

## 5. Etapa 4 — Validação pós-migration

**As 10 verificações passaram.**

| # | Verificação | Resultado |
|---|---|---|
| 1 | Revisão alembic | **`0017_reports`** |
| 2 | 5 tabelas novas | **5/5** |
| 3 | 10 índices novos | **10/10** |
| 4 | 2 FKs novas | **2/2** |
| 5 | Contagens das 18 tabelas | **18/18 idênticas** |
| 6 | hash | **`0f59ea1888091452`** |
| 7 | sequência | **4 / True** |
| 8 | trigger + função append-only | **1 + 1** |
| 9 | órfãos de FK | **0 / 0 / 0** |
| 10 | totais do schema | **24 tab · 74 idx · 101 constr · 23 FK** |

### Contagens preservadas

| Tabela | Esperado | Obtido |
|---|---:|---:|
| event | 222.096 | **222.096** |
| price_observation | 101.664 | **101.664** |
| evidence_association | 37.730 | **37.730** |
| reconciliation | 7.546 | **7.546** |
| source_resource | 37 | **37** |
| audit_event | 32 | **32** |
| calculation | 8 | **8** |
| scenario | 8 | **8** |
| calculation_memory | 8 | **8** |
| ingestion | 7 | **7** |
| user | 4 | **4** |
| raw_artifact | 3 | **3** |
| execution | 3 | **3** |
| source | 2 | **2** |
| source_check | 2 | **2** |
| audit_chain_state | 1 | **1** |
| source_version | 0 | **0** |
| validation_diagnostic | 0 | **0** |

### Uma aparente divergência que investiguei

Na primeira validação, os totais pareciam errados:

```
indices     : 74  (eu esperava 69)
constraints : 101 (eu esperava 96)
```

**Não era erro do Alembic.** Cada `CREATE TABLE` gera automaticamente um índice
para a PK (`pk_*`) e uma constraint de PK. São 5 tabelas novas → +5 índices e
+5 constraints, além dos 10 índices e 2 FKs declarados.

| Origem | Índices | Constraints |
|---|---:|---:|
| Estado em 0013 | 59 | 94 |
| + 5 PKs (automáticas) | +5 | +5 |
| + 10 `ix_*` (declarados) | +10 | — |
| + 2 FKs (declaradas) | — | +2 |
| **Total** | **74** | **101** |

**Confirmei listando os 15 índices das tabelas novas:** 10 `ix_*` explícitos e 5
`pk_*` automáticos.

---

## 6. Preservação

| Item | Estado |
|---|---|
| **Banco local** | **222.096 / 7.546 / 37.730 / 32** · hash `0f59ea1888091452` |
| `.env` | 29/11 07:25 — **não alterado** |
| Backup original (`flexcurtail-origem-para-supabase-*.dump`) | **intacto** |
| Backup de segurança novo | **123,77 MB** em `backups/` |
| Downgrade no Supabase | **não executado** |
| Deploy | **não iniciado** |
| Senha em arquivo | **zero ocorrências** |

**O banco local nunca foi tocado.** O Alembic rodou exclusivamente contra o
Supabase, via variável de ambiente do processo.

---

## 7. Estado final do Supabase

| Componente | Estado |
|---|---|
| Revisão | **`0017_reports`** |
| Tabelas | **24** (19 de domínio + 5 de IA) |
| Dados | **222.096 eventos · 7.546 reconciliações · 37.730 evidências** |
| Hash | **`0f59ea1888091452`** |
| Auditoria append-only | **ativa** |
| Tabelas de IA | **criadas e vazias** — prontas para uso |

---

## 8. O que isso habilita

As quatro funcionalidades de IA agora têm onde persistir:

| Módulo | Tabela |
|---|---|
| Analyst | `gemini_analysis` |
| Intelligence | `gemini_intelligence` |
| Copilot | `copilot_conversation` + `copilot_message` |
| Relatórios | `report` |

**O banco remoto está pronto para a aplicação.**

---

## 9. Próximos passos — aguardam autorização

| # | Ação | Observação |
|---|---|---|
| 1 | Configurar `FLEXCURTAIL_DATABASE_URL` no Render | **porta 6543** (transaction) para runtime |
| 2 | Deploy do backend no Render | `render.yaml` pronto |
| 3 | Deploy do frontend na Vercel | `config.json` com a URL do backend |
| 4 | Configurar `FLEXCURTAIL_CORS_ORIGINS` | com a URL exata da Vercel |
| 5 | Validar login em produção | cookie `withCredentials` |

### Sobre a porta

| Uso | Porta | Modo |
|---|---|---|
| Alembic / restore / backup | **5432** | Session — mantém contexto |
| Aplicação em runtime | **6543** | Transaction — multiplexa |

**Nenhum deploy foi iniciado.**

---

## 10. Rede de segurança

Se algo der errado no futuro, há dois pontos de recuperação:

| Backup | Conteúdo | Estado |
|---|---|---|
| `flexcurtail-origem-para-supabase-*.dump` | estado em 0013, formato custom | **intacto** |
| `supabase-0013-...-completo-*.sql` | estado em 0013, SQL + schema completo | **novo** |
| Banco local | estado em 0013, 222.096 eventos | **intacto** |

**Três origens independentes.** O banco local é o mais confiável — nunca foi
tocado nesta operação.
