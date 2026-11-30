# Auditoria do banco de origem

**Data:** 29/11/2026 · **PostgreSQL:** 16.2 (MinGW x86_64) ·
**Database:** `postgres` · **Porta:** 55059 (dinâmica do `pgserver`)

---

## 1. Versão e extensões

| Item | Valor |
|---|---|
| Versão | **PostgreSQL 16.2** |
| Compilação | x86_64-pc-mingw64, gcc 12.2.0 |
| Extensões | **`plpgsql` 1.0** (única) |

**Somente `plpgsql`.** Não há `uuid-ossp`, `pgcrypto` ou `pg_trgm` — nada
exótico que exija atenção na migração.

---

## 2. Volume de dados

| Tabela | Registros | Tamanho |
|---|---:|---:|
| `event` | **222.096** | 147 MB |
| `price_observation` | **101.664** | 50 MB |
| `evidence_association` | **37.730** | 11 MB |
| `reconciliation` | **7.546** | 3.184 kB |
| `source_resource` | 37 | 104 kB |
| `audit_event` | **32** | 152 kB |
| `calculation` | 8 | 64 kB |
| `scenario` | 8 | 48 kB |
| `calculation_memory` | 8 | 64 kB |
| `ingestion` | 7 | 80 kB |
| `"user"` | 4 | 48 kB |
| `raw_artifact` | 3 | 80 kB |
| `execution` | 3 | 64 kB |
| `source` | 2 | 32 kB |
| `source_check` | 2 | 48 kB |
| `audit_chain_state` | 1 | 24 kB |
| `source_version` | 0 | 32 kB |
| `validation_diagnostic` | 0 | 24 kB |
| `alembic_version` | 1 | 56 kB |

**Total: ~212 MB.**

### Conferência com as referências

| Indicador | Referência | Medido | Estado |
|---|---:|---:|---|
| Reconciliações | 7.546 | **7.546** | ✅ |
| Associações | 37.730 | **37.730** | ✅ |
| Evidências | 32 | **32** | ✅ |
| Hash da cadeia | `0f59ea1888091452` | **`0f59ea1888091452`** | ✅ |

**As três referências batem exatamente.** O hash é o prefixo de 16 caracteres de
`audit_chain_state.last_hash`.

**Nota sobre "32 evidências":** o valor 32 corresponde a `audit_event`, não a
`evidence_association` (37.730). A referência está correta — apenas o rótulo
indica a tabela de auditoria.

---

## 3. Objetos do schema

| Tipo | Quantidade |
|---|---:|
| Tabelas | **19** |
| Índices | **59** |
| Constraints | **94** |
| — Chaves primárias | 19 |
| — Chaves estrangeiras | **21** |
| — Checks | **46** |
| — Unique | 8 |
| Views | **0** |
| Funções | **1** |
| Triggers | **1** |
| Sequências | **1** |

---

## 4. Objetos específicos do PostgreSQL

### 4.1 Sequência

| Nome | Valor | `is_called` |
|---|---:|---|
| `audit_event_seq` | 4 | true |

**Precisa ser migrada.** Se for recriada em 1, os próximos `INSERT` em
`audit_event` colidiriam com a PK (`sequencia`).

### 4.2 Função

```sql
CREATE OR REPLACE FUNCTION public.flexcurtail_audit_append_only()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    BEGIN
        RAISE EXCEPTION
            'audit_event e append-only: % nao permitido', TG_OP;
    END;
    $function$
```

### 4.3 Trigger

```sql
CREATE TRIGGER trg_audit_event_append_only
    BEFORE DELETE OR UPDATE ON public.audit_event
    FOR EACH ROW EXECUTE FUNCTION flexcurtail_audit_append_only();
```

**Este é o mecanismo que torna a auditoria append-only no nível do banco.**

### Por que isso importa para a migração

| Cenário | Consequência |
|---|---|
| Trigger migrado | `audit_event` continua imutável no Supabase ✅ |
| Trigger **não** migrado | `DELETE`/`UPDATE` passariam a funcionar — **perda de garantia** |

`pg_dump` inclui função e trigger no formato custom. **Verificado**:

```
235; 1255 59535 FUNCTION public flexcurtail_audit_append_only()
2685; 2620 59536 TRIGGER public audit_event trg_audit_event_append_only
```

**Atenção no restore:** `pg_restore` recria o trigger **depois** de carregar os
dados (a ordem do dump garante isso). Se o trigger existisse durante o load,
qualquer `UPDATE` de ajuste falharia.

---

## 5. Chaves estrangeiras

21 FKs. As principais, por volume:

| De | Para | Cascata |
|---|---|---|
| `reconciliation.event_id` | `event.id` | — |
| `reconciliation.execution_id` | `execution.id` | — |
| `evidence_association.reconciliation_id` | `reconciliation.id` | — |
| `event.source_id` | `source.id` | — |
| `calculation.associacao_id` | `reconciliation.id` | — |
| `audit_event.user_id` | `user.id` | — |

### Ordem de carga

O `pg_dump` já emite `TABLE DATA` na ordem topológica correta. **Não reordenar
manualmente** — a FK falharia.

---

## 6. Divergências entre modelo e banco

**Nenhuma divergência estrutural crítica encontrada.** Os nomes das constraints
refletem versões anteriores dos modelos (`pk_registro_evento` para `event`,
`fk_registro_evento_fonte_id_fonte_base`), indicando renomeações de tabela ao
longo das fases. **Isso é histórico, não defeito** — as constraints funcionam.

### Ponto de atenção

| Item | Observação |
|---|---|
| `event` tem 30 colunas e 11 checks | tabela mais complexa |
| `evidence_association` tem `ordem` + check de ordem | garante ordenação determinística |
| `audit_chain_state` é singleton (`chain_id='default'`) | 1 registro |

---

## 7. Dependências do PostgreSQL a preservar

| Dependência | Necessária | Motivo |
|---|---|---|
| `plpgsql` | **SIM** | a função do trigger usa |
| Trigger append-only | **SIM** | garante imutabilidade da auditoria |
| Sequência `audit_event_seq` | **SIM** | PK de `audit_event` |
| `statement_timeout` por sessão | recomendado | o app envia via `connect_args` |
| Índices (59) | **SIM** | performance; `event` tem 222k linhas |

### Nada específico do `pgserver`

Não há `EXTENSION`, `TABLESPACE`, `FOREIGN DATA WRAPPER` ou configuração de
cluster que amarre o banco ao embarcado. **O schema é PostgreSQL padrão.**

---

## 8. Compatibilidade com Supabase

| Item | Origem | Supabase | Compatível |
|---|---|---|---|
| Versão PG | 16.2 | 15/16 | ✅ |
| `plpgsql` | sim | sim (padrão) | ✅ |
| Sequências | 1 | suportado | ✅ |
| Triggers | 1 | suportado | ✅ |
| Tipos | `varchar`, `bigint`, `timestamptz`, `numeric` | idem | ✅ |
| Enums | **nenhum** (usa `varchar` + CHECK) | — | ✅ |
| Extensões exóticas | nenhuma | — | ✅ |

**Nenhum bloqueio técnico.** O schema migra sem alteração.
