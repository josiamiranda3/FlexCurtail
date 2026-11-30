# Plano de backup e restauração

**Data:** 29/11/2026 · **Backup:** `flexcurtail-origem-para-supabase-20261129-145412.dump`

---

## 1. Backup gerado

| Item | Valor |
|---|---|
| Comando | `pg_dump -Fc --no-owner --no-privileges` |
| Arquivo | `backups/flexcurtail-origem-para-supabase-20261129-145412.dump` |
| Tamanho | **13,25 MB** |
| Origem | `postgres` @ `127.0.0.1:55059` |
| Formato | **custom** (`-Fc`) — comprimido, restaurável seletivamente |

### Por que formato custom e não SQL puro

| Vantagem do `-Fc` | |
|---|---|
| Comprimido | 13 MB em vez de ~90 MB de SQL |
| Restauração seletiva | `pg_restore -t tabela` |
| Ordem de FK preservada | o arquivo carrega o grafo topológico |
| `--no-owner` | não amarra a usuários inexistentes no destino |

---

## 2. Conteúdo verificado

`pg_restore -l` no arquivo confirma todos os tipos de objeto:

| Tipo | Quantidade |
|---|---:|
| SEQUENCE | 2 |
| TABLE | 19 |
| CONSTRAINT | 27 |
| INDEX | 32 |
| FK | 21 |
| **FUNCTION** | **1** |
| **TRIGGER** | **1** |

As entradas críticas:

```
235; 1255 59535 FUNCTION public flexcurtail_audit_append_only()
2685; 2620 59536 TRIGGER public audit_event trg_audit_event_append_only
```

**O trigger append-only e sua função estão no backup.** Sem eles, a garantia de
imutabilidade da auditoria se perderia no destino.

---

## 3. Validação de restauração — executada

**Não presumi que o backup funcionava. Restaurei.**

| Etapa | Comando | Resultado |
|---|---|---|
| 1 | `CREATE DATABASE valida_restore` | ok |
| 2 | `pg_restore --no-owner --no-privileges` | **sem erros** |
| 3 | Comparar contagens | **idênticas** |
| 4 | Comparar hash da cadeia | **idêntico** |
| 5 | Comparar sequências | **idênticas** |
| 6 | Verificar trigger | **presente** |
| 7 | `DROP DATABASE valida_restore` | limpo |

### Contagens: origem vs restaurado

| Tabela | Origem | Restaurado | |
|---|---:|---:|---|
| `event` | 222.096 | **222.096** | ✅ |
| `price_observation` | 101.664 | **101.664** | ✅ |
| `evidence_association` | 37.730 | **37.730** | ✅ |
| `reconciliation` | 7.546 | **7.546** | ✅ |
| `audit_event` | 32 | **32** | ✅ |
| `user` | 4 | **4** | ✅ |

### Integridade: origem vs restaurado

| Item | Origem | Restaurado | |
|---|---|---|---|
| `audit_chain_state.last_hash` (16 chars) | `0f59ea1888091452` | `0f59ea1888091452` | ✅ |
| `last_sequencia` | 32 | 32 | ✅ |
| `audit_event_seq.last_value` | 4 | 4 | ✅ |
| `is_called` | true | true | ✅ |
| Triggers não-internos | 1 | 1 | ✅ |

**O backup restaura fielmente.** Confirmado por restauração real, não por
inspeção do arquivo.

---

## 4. Estratégia de preservação

### Princípio: o local não é tocado até o remoto estar validado

```
1. Backup criado e VALIDADO (feito)
       ↓
2. Supabase preparado
       ↓
3. Restore no Supabase
       ↓
4. Comparação origem × destino
       ↓
5. Só então o backend aponta para o remoto
       ↓
6. Banco local PERMANECE (não é apagado)
```

**O banco local nunca é apagado.** Mesmo após a migração bem-sucedida, ele
continua disponível como origem de referência e rollback.

### Restrições respeitadas

| Restrição | Cumprida |
|---|---|
| Não apagar o banco local | ✅ intacto |
| Não executar DROP/TRUNCATE na origem | ✅ |
| Não recriar o banco | ✅ |
| Não substituir dados por fictícios | ✅ |
| Backup antes de qualquer importação | ✅ |
| Validar o backup antes de usar | ✅ |

---

## 5. Contagens de referência

Registradas para comparação pós-migração:

```json
{
  "event": 222096,
  "price_observation": 101664,
  "evidence_association": 37730,
  "reconciliation": 7546,
  "source_resource": 37,
  "audit_event": 32,
  "calculation": 8,
  "scenario": 8,
  "calculation_memory": 8,
  "ingestion": 7,
  "user": 4,
  "raw_artifact": 3,
  "execution": 3,
  "source": 2,
  "source_check": 2,
  "audit_chain_state": 1,
  "source_version": 0,
  "validation_diagnostic": 0,
  "alembic_version": 1
}
```

### Integridade de relacionamentos

Verificado na origem:

| Verificação | Resultado |
|---|---|
| Reconciliações órfãs (evento inexistente) | **0** |
| Evidências órfãs (reconciliação inexistente) | **0** |
| `evidence_association` por reconciliação | **5** (constante, 7546 × 5 = 37.730) |

**A relação 7.546 × 5 = 37.730 é exata** — bom sinal de consistência.

---

## 6. Procedimento de recuperação

### Restaurar o backup localmente

```bash
BIN=backend/.venv/Lib/site-packages/pgserver/pginstall/bin

# 1. Criar banco vazio (NUNCA sobre o original)
$BIN/psql -h 127.0.0.1 -p 55059 -U postgres -d postgres \
  -c "CREATE DATABASE restaurado;"

# 2. Restaurar
$BIN/pg_restore -h 127.0.0.1 -p 55059 -U postgres -d restaurado \
  --no-owner --no-privileges backups/flexcurtail-origem-para-supabase-20261129-145412.dump

# 3. Conferir
$BIN/psql -h 127.0.0.1 -p 55059 -U postgres -d restaurado \
  -c "SELECT count(*) FROM reconciliation;"   -- esperado 7546
```

### Restaurar no Supabase

```bash
# A URL do Supabase vem do painel (Settings → Database → Connection string).
# Use a porta 5432 (conexão direta) para restore; o pooler 6543 não aceita
# todas as operações de DDL.

pg_restore \
  --no-owner --no-privileges \
  --dbname="$SUPABASE_URL" \
  backups/flexcurtail-origem-para-supabase-20261129-145412.dump
```

**Por que conexão direta (5432) e não o pooler (6543):** o pooler em modo
`transaction` não mantém sessão entre statements, e o `pg_restore` usa
`SET`/transações longas. Restore pelo pooler pode falhar silenciosamente.

---

## 7. Cuidados específicos do destino

| Item | Cuidado |
|---|---|
| **Trigger append-only** | `pg_restore` o cria **após** os dados. Correto. |
| **Sequência** | `pg_restore` restaura `setval`; sem isso a PK colidiria |
| **`public` schema** | Supabase já tem; `--no-owner` evita conflito de roles |
| **Extensões** | só `plpgsql`, já presente |
| **`alembic_version`** | migra junto; mantém o head `0017_reports` |

### Sobre o `alembic_version`

O backup carrega `0017_reports`. **Isso é desejado**: o Supabase nasce no mesmo
head que a origem, e `alembic upgrade head` não terá nada a fazer.

**Não rode `alembic upgrade head` antes do restore** — o banco vazio não tem
`alembic_version`, e o Alembic tentaria aplicar todas as 17 migrations do zero,
criando um schema diferente do dump.

---

## 8. Rollback

Se a migração falhar em qualquer ponto:

| Cenário | Ação |
|---|---|
| Supabase com problema | **nada a fazer** — o local está intacto |
| Backend apontando errado | reverter `FLEXCURTAIL_DATABASE_URL` para o local |
| Dados divergentes no destino | `DROP DATABASE` no Supabase e reimportar |
| Perda no destino | restaurar do dump |

**O local é o ponto de recuperação.** Ele permanece intocado.

---

## 9. Retenção

| Item | Política |
|---|---|
| Dump do dia | manter |
| Dumps anteriores da Fase 5 | manter (histórico) |
| Backup pós-migração | gerar novo após validar o Supabase |
| Local | **não apagar** até decisão explícita |

**Nenhum backup anterior foi removido nesta tarefa.**
