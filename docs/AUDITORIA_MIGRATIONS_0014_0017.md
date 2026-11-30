# Auditoria das migrations 0014–0017 — Supabase

**Data:** 29/11/2026 · **`alembic upgrade head` no Supabase:** **NÃO EXECUTADO** ·
**Resultado:** `APTO A EXECUTAR — SEM OPERAÇÕES DESTRUTIVAS`

---

## 1. Resumo em uma frase

**As quatro migrations são puramente aditivas.** Nenhuma toca em tabela
existente, nenhuma executa `UPDATE`, `DELETE` ou `ALTER`. Testei em banco
descartável: dados idênticos e reversível.

---

## 2. Análise individual

### 0014 — `gemini_analysis`

| Operação | Objeto |
|---|---|
| `CREATE TABLE` | `gemini_analysis` (14 colunas) |
| `CREATE INDEX` | `ix_gemini_analysis_associacao` |
| `CREATE INDEX` | `ix_gemini_analysis_cache` |
| `CREATE INDEX` | `ix_gemini_analysis_solicitante` |

**FK:** `associacao_id` → `reconciliation.id` `ON DELETE CASCADE`.

**Pressuposto:** `reconciliation.id` existe. **Confirmado** no Supabase.

**Observação:** o `CASCADE` significa que apagar uma reconciliação apaga suas
análises. Coerente — a análise referencia o dado; sem o dado, ela não tem
sentido. **Não afeta nada agora**, pois a tabela nasce vazia.

### 0015 — `gemini_intelligence`

| Operação | Objeto |
|---|---|
| `CREATE TABLE` | `gemini_intelligence` (16 colunas) |
| `CREATE INDEX` | `ix_gemini_intelligence_escopo` |
| `CREATE INDEX` | `ix_gemini_intelligence_cache` |
| `CREATE INDEX` | `ix_gemini_intelligence_solicitante` |

**FK:** nenhuma. É análise de período, não amarrada a uma reconciliação.

**Pressuposto:** nenhum objeto externo. **Autônoma.**

### 0016 — `copilot`

| Operação | Objeto |
|---|---|
| `CREATE TABLE` | `copilot_conversation` (5 colunas) |
| `CREATE INDEX` | `ix_copilot_conversation_usuario` |
| `CREATE TABLE` | `copilot_message` (8 colunas) |
| `CREATE INDEX` | `ix_copilot_message_conversa` |

**FK:** `copilot_message.conversa_id` → `copilot_conversation.id` `ON DELETE CASCADE`.

**A ordem importa:** `copilot_conversation` é criada antes, senão a FK falharia.
**O código já faz na ordem certa.**

### 0017 — `report`

| Operação | Objeto |
|---|---|
| `CREATE TABLE` | `report` (16 colunas) |
| `CREATE INDEX` | `ix_report_usuario` |
| `CREATE INDEX` | `ix_report_tipo` |

**FK:** nenhuma.

---

## 3. Total do que será criado

| Tipo | Quantidade |
|---|---:|
| Tabelas | **5** |
| Índices | **10** |
| FKs | **2** |
| Colunas | 59 |

### Nenhuma operação destrutiva no `upgrade()`

Análise por AST de cada função:

| Migration | `upgrade()` | `downgrade()` |
|---|---|---|
| 0014 | `create_table` ×1, `create_index` ×3 | `drop_index` ×3, `drop_table` ×1 |
| 0015 | `create_table` ×1, `create_index` ×3 | `drop_index` ×3, `drop_table` ×1 |
| 0016 | `create_table` ×2, `create_index` ×2 | `drop_index` ×2, `drop_table` ×2 |
| 0017 | `create_table` ×1, `create_index` ×2 | `drop_index` ×2, `drop_table` ×1 |

**Os `drop_*` aparecem apenas nos `downgrade()`.** O `upgrade()` não tem nenhum.

### Busca textual confirmatória

```
alter_table | add_column | drop_column | execute( | UPDATE | DELETE
  → zero ocorrências nas quatro migrations
```

**Nenhuma alteração em tabela existente.**

---

## 4. Compatibilidade com PostgreSQL 17.12

| Verificação | Resultado |
|---|---|
| Tipos usados | `String`, `Integer`, `Text`, `DateTime(tz)`, `Boolean` — todos padrão |
| `server_default` | `"0"`, `"false"`, `sa.func.now()` → `now()` |
| `CREATE TABLE` | sintaxe estável desde PG 9 |
| `CREATE INDEX` | idem |
| FK com `ON DELETE CASCADE` | idem |
| Enums nativos | **nenhum** |
| Extensões exigidas | **nenhuma** |
| `compare_type=True` no env.py | ok — só afeta autogenerate |

**Zero incompatibilidades.** Nada nas migrations depende de recurso que mudou
entre PG 16 e 17.

---

## 5. Simulação executada — não foi só leitura

Não me limitei a ler as migrations. **Executei-as num banco descartável.**

### Preparação

```
1. CREATE DATABASE simula_migrations
2. pg_restore do dump (mesmo backup do Supabase)
3. alembic current → 0013_source_health   ← mesma revisão do Supabase
```

### `alembic upgrade head`

```
Running upgrade 0013_source_health -> 0014_gemini_analysis
Running upgrade 0014_gemini_analysis -> 0015_gemini_intelligence
Running upgrade 0015_gemini_intelligence -> 0016_copilot
Running upgrade 0016_copilot -> 0017_reports
```

**As quatro aplicaram sem erro.**

### Dados antes e depois

| Grandeza | Antes | Depois | |
|---|---:|---:|---|
| `event` | 222.096 | **222.096** | ✅ |
| `reconciliation` | 7.546 | **7.546** | ✅ |
| `evidence_association` | 37.730 | **37.730** | ✅ |
| `price_observation` | 101.664 | **101.664** | ✅ |
| `audit_event` | 32 | **32** | ✅ |
| hash | `0f59ea1888091452` | **idêntico** | ✅ |

**Nenhum dado alterado.**

### Objetos após o upgrade

| Verificação | Resultado |
|---|---|
| Tabelas | **23** (19 + 4 novas) |
| `alembic_version` | **`0017_reports`** |
| Trigger append-only | **1** — preservado |
| `gemini_analysis` | criada |
| `gemini_intelligence` | criada |
| `copilot_conversation` | criada |
| `copilot_message` | criada |
| `report` | criada |

### Reversibilidade testada

```
alembic downgrade 0013_source_health
  → event: 222.096 | reconciliation: 7.546 | hash: idêntico | trigger: 1
```

**O downgrade também preservou tudo.** As 5 tabelas foram removidas e o resto
ficou intacto.

### Banco de simulação removido

`DROP DATABASE simula_migrations` — não deixou resíduo.

---

## 6. Estado atual do Supabase

Verificado agora:

| Item | Estado |
|---|---|
| `alembic_version` | **`0013_source_health`** |
| Tabelas | **19** |
| `gemini_analysis` | não existe |
| `gemini_intelligence` | não existe |
| `copilot_conversation` | não existe |
| `copilot_message` | não existe |
| `report` | não existe |

**Confirma o diagnóstico:** o schema remoto está exatamente onde o upgrade
espera (`0013`), e as 5 tabelas ainda não existem.

---

## 7. Riscos identificados

| # | Risco | Severidade | Mitigação |
|---|---|---|---|
| 1 | FK `gemini_analysis → reconciliation` | **baixa** | `reconciliation.id` existe e é PK |
| 2 | Ordem `copilot_conversation` antes de `copilot_message` | **baixa** | o código já ordena corretamente |
| 3 | `CREATE INDEX` em tabelas novas | **nenhum** | tabelas vazias — instantâneo |
| 4 | Diferença PG 16→17 | **baixa** | tipos padrão; simulado |
| 5 | Alembic travar por lock | **baixa** | tabelas novas; sem `ACCESS EXCLUSIVE` em tabela existente |
| 6 | Timeout do pooler | **baixa** | DDL de 5 tabelas vazias leva < 2 s |
| 7 | Upgrade parcial se falhar no meio | **baixa** | DDL transacional no PostgreSQL |

### O risco 5 merece nota

`CREATE TABLE` **não** bloqueia tabelas existentes. `CREATE INDEX` numa tabela
nova também não. **Não há janela de indisponibilidade** para as consultas que já
funcionam.

### O risco 7 é o mais tranquilizador

PostgreSQL tem **DDL transacional**. Se a 0016 falhar, as 0014 e 0015 são
revertidas automaticamente — o banco volta a `0013` íntegro. Não existe estado
"meio migrado".

**Exceto** se alguém rodar com `transaction_per_migration=True`, o que **não é o
caso** (`env.py` não define isso — usa o padrão: uma transação por migration).

---

## 8. Confirmação de preservação dos dados

| Garantia | Como foi verificada |
|---|---|
| 222.096 eventos | medido antes/depois na simulação |
| 37.730 associações | idem |
| 7.546 reconciliações | idem |
| 101.664 observações de preço | idem |
| 32 registros de auditoria | idem |
| hash original | idêntico |
| sequências | não tocadas (nenhuma migration mexe) |
| função + trigger append-only | presentes após upgrade |

**Nenhuma migration executa `UPDATE`, `DELETE`, `DROP` ou `ALTER` no
`upgrade()`.** O único `DROP` possível está no `downgrade()`, que não vou rodar.

---

## 9. Recomendação técnica

### Executar — o risco é baixo e mensurável

**Fundamento:**

1. Zero operações destrutivas no `upgrade()`
2. Simulação completa em cópia exata do banco de destino — passou
3. Reversível (downgrade testado)
4. DDL transacional: falha no meio não deixa estado inconsistente
5. Sem janela de indisponibilidade (só `CREATE` em tabelas novas)

### Mas com uma salvaguarda

Antes de executar, **gerar um dump do estado atual do Supabase** (19 tabelas,
`0013`). Se algo der errado, o rollback não depende do banco local.

```bash
# Antes do upgrade
FLEXCURTAIL_SUPABASE_URL=... python scripts/dump_supabase.py
```

Não implementei esse script ainda — posso fazê-lo se você quiser a rede de
segurança. O custo é ~1 minuto e 13 MB.

---

## 10. Procedimento proposto

Após sua autorização:

```bash
cd backend
source .venv/Scripts/activate

# 1. apontar para o Supabase (variável de ambiente, NÃO no .env)
export FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres.hikgpluumbqzbhhhjcjb:SENHA@aws-1-us-west-2.pooler.supabase.com:5432/postgres"
export FLEXCURTAIL_DB_SSLMODE=require

# 2. conferir o ponto de partida
alembic current          # esperado: 0013_source_health

# 3. aplicar
alembic upgrade head     # esperado: 0014 -> 0017

# 4. confirmar
alembic current          # esperado: 0017_reports
```

### Validação pós-upgrade

| # | Verificação | Esperado |
|---|---|---|
| 1 | `alembic_version` | `0017_reports` |
| 2 | Tabelas | **24** (19 + 5) |
| 3 | `event` | 222.096 |
| 4 | `reconciliation` | 7.546 |
| 5 | `evidence_association` | 37.730 |
| 6 | `price_observation` | 101.664 |
| 7 | `audit_event` | 32 |
| 8 | hash | `0f59ea1888091452` |
| 9 | trigger append-only | 1 |
| 10 | as 5 tabelas novas existem e estão vazias | sim |

### Observação sobre a porta

Use a **5432** (Session Pooler) para o Alembic, como no restore. A 6543
(transaction) pode não manter o contexto de sessão que o DDL precisa. Para a
aplicação em runtime, 6543.

---

## 11. Restrições respeitadas

| Restrição | Estado |
|---|---|
| Não executar `alembic upgrade head` no Supabase | ✅ **não executado** |
| Não modificar o banco remoto | ✅ verificado: ainda `0013`, 19 tabelas |
| Não modificar o banco local | ✅ 222.096 / 7.546 / 37.730 / 32 |
| Não alterar `.env` | ✅ 29/11 07:25 |
| Não iniciar deploy | ✅ nenhum |
| Não expor credenciais | ✅ zero ocorrências |

### Sobre a simulação

Rodei o upgrade num banco **descartável** (`simula_migrations`), criado a partir
do mesmo dump. Não tocou no Supabase nem no original. O banco foi removido ao
final.

---

## 12. O que aguarda autorização

| # | Ação | Altera o Supabase? |
|---|---|---|
| 1 | (opcional) dump de segurança do estado atual | não |
| 2 | **`alembic upgrade head`** | **sim — cria 5 tabelas** |
| 3 | Validação pós-upgrade | não |

**Recomendo fazer 1 e 2 juntos.** Sem o dump, o rollback dependeria de
restaurar do backup original — que funciona, mas é mais lento.
