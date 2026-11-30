# Migração para o Supabase — concluída e validada

**Data:** 29/11/2026 · **Restauração:** **CONCLUÍDA** ·
**Validação:** **18/18 contagens + 4/4 controles de integridade**

---

## 1. Resultado

**Os dados originais estão no Supabase, com integridade comprovada.**

| Referência | Esperado | Obtido |
|---|---:|---:|
| `event` | 222.096 | **222.096** |
| `price_observation` | 101.664 | **101.664** |
| `evidence_association` | 37.730 | **37.730** |
| `reconciliation` | 7.546 | **7.546** |
| `audit_event` | 32 | **32** |
| hash (16 chars) | `0f59ea1888091452` | **`0f59ea1888091452`** |
| `audit_event_seq` | 4 / true | **4 / True** |
| trigger append-only | 1 | **1** |
| função de auditoria | 1 | **1** |

---

## 2. As 18 contagens

| Tabela | Esperado | Obtido | |
|---|---:|---:|---|
| event | 222.096 | **222.096** | OK |
| price_observation | 101.664 | **101.664** | OK |
| evidence_association | 37.730 | **37.730** | OK |
| reconciliation | 7.546 | **7.546** | OK |
| source_resource | 37 | **37** | OK |
| audit_event | 32 | **32** | OK |
| calculation | 8 | **8** | OK |
| scenario | 8 | **8** | OK |
| calculation_memory | 8 | **8** | OK |
| ingestion | 7 | **7** | OK |
| user | 4 | **4** | OK |
| raw_artifact | 3 | **3** | OK |
| execution | 3 | **3** | OK |
| source | 2 | **2** | OK |
| source_check | 2 | **2** | OK |
| audit_chain_state | 1 | **1** | OK |
| source_version | 0 | **0** | OK |
| validation_diagnostic | 0 | **0** | OK |

**18 de 18.**

---

## 3. Os 4 controles de integridade

| # | Controle | Resultado |
|---|---|---|
| 1 | Hash da cadeia | **`0f59ea1888091452`** — idêntico |
| 2 | Sequência | **4 / True** — idêntica |
| 3 | Trigger append-only | **1** em `public` |
| 4 | Função `flexcurtail_audit_append_only` | **1** |

`last_sequencia` = **32**, igual à origem.

---

## 4. Órfãos de FK — zero

| Verificação | Resultado |
|---|---|
| Reconciliações sem evento | **0** |
| Evidências sem reconciliação | **0** |
| Cálculos sem reconciliação | **0** |

---

## 5. Objetos do schema

| Objeto | Esperado | Obtido |
|---|---:|---:|
| Tabelas | 19 | **19** |
| Índices | 59 | **59** |
| Constraints | 94 | **94** |
| FKs | 21 | **21** |

**Estrutura completa preservada.**

---

## 6. Os quatro obstáculos que tive que resolver

A tarefa parecia um comando único (`pg_restore`). Não foi.

### 6.1 O `pg_restore` do projeto não tem SSL

O binário vem do `pgserver`. Ao testar:

```
psql -c "select ssl from pg_stat_ssl where pid=pg_backend_pid()"
  ssl = f        ← texto claro
```

**Usá-lo contra o Supabase enviaria senha e 13 MB de dados sem criptografia.**

**Solução:** separar em duas fases.
1. `pg_restore -f arquivo.sql` — não conecta em banco nenhum, só converte formato.
2. O SQL é executado por `psycopg`, cuja libpq tem SSL (`ssl_in_use=True`).

### 6.2 Os metadados ficam dentro de comentários

```
-- Name: flexcurtail_audit_append_only(); Type: FUNCTION; Schema: public
```

O `;` interno fazia o divisor criar statements falsos (`Type: FUNCTION;`).
**Solução:** remover comentários antes de dividir.

### 6.3 Os dados vêm por `COPY`, não `INSERT`

O dump usa `COPY ... FROM stdin`. `cursor.execute()` **não suporta** — na
primeira execução, todas as tabelas ficaram criadas e **vazias**.

**Solução:** detectar blocos COPY e usar `cursor.copy()`. Sem isso, zero dados.

### 6.4 O divisor era O(n²)

A primeira versão fazia `"\n".join(buffer)` **a cada linha**. Com 129 MB e 370 mil
linhas, isso é quadrático — **travou por mais de 20 minutos** sem criar uma
tabela.

**Solução:** streaming com acumulador em lista e `join` **uma vez por
statement**. Resultado: **0,5 s** para dividir os 129 MB.

---

## 7. Tentativas e o que cada uma revelou

| # | Resultado | Aprendizado |
|---|---|---|
| 1 | 514 ok, 5 falhas | metadados em comentários criavam SQL inválido |
| 2 | 514 ok, 5 falhas | filtro errado: os metadados estão em `--`, não em linha própria |
| 3 | estrutura criada, dados vazios | `with conn:` fez commit e desfez os INSERTs |
| 4 | 147 ok, 5 falhas | **`COPY` não funciona em `execute()`** |
| 5 | travou 20+ min | divisor O(n²) |
| **6** | **134 comandos, 19 COPY** | **sucesso** |

**Nenhuma tentativa apagou dados da origem.** O destino foi limpo entre as
tentativas 3–6 (eram estruturas vazias ou parciais criadas por mim).

---

## 8. Sobre o `alembic_version`

O Supabase ficou em **`0013_source_health`** — e **a origem também**.

| Banco | `alembic_version` |
|---|---|
| Origem (local) | `0013_source_health` |
| **Supabase** | **`0013_source_health`** |

**Não é divergência.** O backup foi tirado quando o banco estava em 0013. As
migrations 0014–0017 (tabelas de IA: `gemini_*`, `report`, `copilot_*`) foram
aplicadas **apenas no banco isolado**, nunca no original.

**Consequência para o deploy:** ao apontar o backend para o Supabase, será
necessário rodar `alembic upgrade head` para criar as tabelas de IA. Isso **não
foi feito** — a tarefa proíbe executar Alembic sem autorização específica.

---

## 9. Preservação

| Item | Estado |
|---|---|
| Banco local | **222.096 / 7.546 / 37.730 / 32** · hash `0f59ea1888091452` |
| `.env` | 29/11 07:25 — **não alterado** |
| Backup | **13,25 MB — intacto** |
| Alembic | **não executado** |
| Deploy | **não iniciado** |
| Senha em arquivo | **zero ocorrências** |
| Senha redefinida | **não** |
| Projeto Supabase recriado | **não** |

**O banco original está idêntico ao baseline.**

---

## 10. Credenciais

| Uso | Como foi passada |
|---|---|
| Autenticação e validação | `FLEXCURTAIL_SUPABASE_SENHA` no ambiente do processo |
| `pg_restore` | **não conecta** — só gera SQL |
| Execução dos statements | `psycopg` com `sslmode=require` |

- Não foi impressa em nenhum momento
- Não foi para `argv` (que é visível via WMI)
- Não foi gravada em arquivo
- Removida de um documento onde eu a havia citado por engano

**Verificação final:** zero ocorrências no repositório.

---

## 11. Estado final

| Componente | Estado |
|---|---|
| Banco local | **intacto** |
| **Banco Supabase** | **222.096 eventos · 7.546 reconciliações · 37.730 evidências** |
| Hash | **`0f59ea1888091452`** — idêntico |
| Auditoria append-only | **ativa** (trigger + função) |
| Backend | preparado (`db_sslmode`) |
| Frontend | build OK, `config.json` configurável |
| Artefatos de deploy | prontos |

---

## 12. Próximos passos — aguardam autorização

| # | Ação | Observação |
|---|---|---|
| 1 | `alembic upgrade head` no Supabase | cria as 4 tabelas de IA (0014–0017) |
| 2 | Configurar `FLEXCURTAIL_DATABASE_URL` no Render | usar o pooler, porta **6543** em runtime |
| 3 | Deploy do backend no Render | `render.yaml` pronto |
| 4 | Deploy do frontend na Vercel | apontar `config.json` para a URL do backend |
| 5 | Validar login em produção | cookie `withCredentials` + CORS |

**O item 1 é o único que altera o banco do Supabase.** Os demais são deploy.

### Sobre a porta em runtime

| Fase | Porta |
|---|---|
| Restore (feito) | **5432** (Session Pooler) |
| Runtime da aplicação | **6543** (Transaction Pooler) |

A aplicação usa 6543 porque multiplexa conexões — melhor para o plano do
Supabase. O restore usou 5432 porque precisa de sessão contínua.
