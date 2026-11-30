# Autenticação Supabase validada — migração pronta para aprovação

**Data:** 29/11/2026 · **Autenticação:** **OK** ·
**Restauração:** **NÃO EXECUTADA** (aguardando sua aprovação)

---

## 1. A senha corrigida funcionou

O dígito `0` era a diferença. Com `<SENHA>` (sem o `0`), a autenticação
passou de primeira.

| Verificação | Resultado |
|---|---|
| Resolução DNS | **OK** |
| Conexão TCP 5432 | **OK** |
| **Autenticação PostgreSQL** | **AUTENTICADO** |
| Acesso ao database `postgres` | **OK** |
| SSL | **on** |
| Identificação do projeto | **OK** |

---

## 2. Parâmetros efetivamente usados

Confirmado na saída do script:

```
alvo : postgresql://postgres.hikgpluumbqzbhhhjcjb:***@aws-1-us-west-2.pooler.supabase.com:5432/postgres
```

| Parâmetro | Valor usado | |
|---|---|---|
| Host | `aws-1-us-west-2.pooler.supabase.com` | ✅ |
| Porta | **5432** (Session Pooler) | ✅ |
| Database | `postgres` | ✅ |
| Usuário | `postgres.hikgpluumbqzbhhhjcjb` | ✅ |
| SSL | `sslmode=require` | ✅ |
| Project ref | `hikgpluumbqzbhhhjcjb` | ✅ |

**Nenhuma porta 6543.** Nenhuma URL com senha.

---

## 3. Identidade do servidor

```
versao   : PostgreSQL 17.12 on aarch64-unknown-linux-gnu
database : postgres
usuario  : postgres
ssl      : on
```

### Ponto de atenção: versão diferente

| Item | Origem | Destino |
|---|---|---|
| PostgreSQL | **16.2** | **17.12** |
| `pg_dump` que gerou o backup | 16.2 | — |
| `pg_restore` que executará | 16.2 | — |

**Isso é compatível.** PostgreSQL mantém compatibilidade de protocolo para
frente: cliente mais antigo conectando a servidor mais novo funciona. O dump é
SQL padrão, sem sintaxe específica de versão.

### Extensões no destino

```
pg_stat_statements, pgcrypto, plpgsql, supabase_vault, uuid-ossp
```

| Extensão | Necessária? |
|---|---|
| `plpgsql` | **SIM** — a função do trigger usa. **Presente.** |
| `pgcrypto`, `uuid-ossp` | não usadas pelo schema |
| `supabase_vault`, `pg_stat_statements` | do Supabase, neutras |

**Nenhuma extensão faltando.** O backup usa apenas `plpgsql`.

---

## 4. Estado do banco remoto

| Verificação | Resultado |
|---|---|
| Tabelas em `public` | **0** |
| Destino vazio | **SIM** |
| Risco de sobrescrever dados | **nenhum** |

**Seguro para restaurar.** O script abortaria automaticamente se encontrasse
qualquer tabela — esta proteção está implementada e testada.

---

## 5. Pré-validação do backup

| Item | Valor |
|---|---|
| Arquivo | `flexcurtail-origem-para-supabase-20261129-145412.dump` |
| Tamanho | **13,25 MB** |
| Criado | 29/11/2026 14:54:15 |
| Formato | custom (`-Fc`) |

### Conteúdo verificado (`pg_restore -l`)

| Objeto | Quantidade |
|---|---:|
| TABLE | **19** |
| FUNCTION | **1** |
| TRIGGER | **1** |
| SEQUENCE | **1** |

**Todos os objetos críticos presentes.** A função
`flexcurtail_audit_append_only` e seu trigger estão no arquivo — sem eles a
garantia de auditoria imutável se perderia.

### O backup já foi validado por restauração real

Em 29/11, restaurei este dump num banco descartável e comparei:

| Referência | Origem | Restaurado |
|---|---:|---:|
| `event` | 222.096 | **222.096** |
| `evidence_association` | 37.730 | **37.730** |
| `reconciliation` | 7.546 | **7.546** |
| hash | `0f59ea1888091452` | **idêntico** |
| sequência | 4 / true | **idêntico** |
| trigger | 1 | **1** |

**O arquivo é confiável.** Não é uma suposição.

---

## 6. Nada foi modificado

| Item | Estado |
|---|---|
| Banco remoto (Supabase) | **0 tabelas** — nenhum `CREATE` executado |
| Banco local | **222.096 / 7.546 / 37.730 / 32** · hash `0f59ea1888091452` |
| `.env` | 29/11 07:25 — **não alterado** |
| Backup | **intacto** — 13,25 MB |
| Alembic | **não executado** |
| `pg_restore` | **não executado** |
| Deploy | **não iniciado** |
| Senha redefinida | **não** |
| Projeto Supabase criado | **não** |

**O banco local está idêntico ao baseline.** Zero alterações.

---

## 7. O modo de validação que criei

Adicionei `--somente-validar` ao script, para exatamente este caso de uso:

```bash
python scripts/migrar_para_supabase.py --somente-validar
```

Ele conecta, autentica, verifica destino e backup, e **para antes do restore**:

```
  5. PRE-VALIDACAO CONCLUIDA
  Autenticacao      : OK
  SSL               : OK
  Destino vazio     : SIM
  Backup disponivel : SIM

  NENHUM DADO FOI RESTAURADO.
```

Sem o flag, o script executa a restauração.

### Sobre a senha nesta execução

- Lida de variável de ambiente do processo (**não** do `argv`)
- **Não impressa** — nem o tamanho
- **Não gravada** em arquivo
- `pg_restore` (quando executar) receberá por `PGPASSWORD`, não por `argv`

Varredura no repositório após o teste: **zero ocorrências** do prefixo da senha.

---

## 8. O que a restauração vai executar

Quando você aprovar:

```bash
cd backend && source .venv/Scripts/activate
python scripts/migrar_para_supabase.py
```

| # | Etapa |
|---|---|
| 0 | Valida backup e binários |
| 1 | Pede a senha com `getpass` (não ecoa) |
| 2 | Autentica via Session Pooler com SSL |
| 3 | Confirma identidade do projeto |
| 4 | **Aborta se o destino não estiver vazio** |
| 5 | Verifica `plpgsql` |
| 6 | `pg_restore --no-owner --no-privileges` (senha via `PGPASSWORD`) |
| 7 | Compara **18 contagens** |
| 8 | Valida hash, sequência, trigger, função |
| 9 | Valida FKs — 0 órfãos |

### Valores que serão exigidos

| Referência | Esperado |
|---|---:|
| `event` | **222.096** |
| `evidence_association` | **37.730** |
| `reconciliation` | **7.546** |
| `price_observation` | 101.664 |
| `audit_event` | **32** |
| hash (16) | **`0f59ea1888091452`** |
| `audit_event_seq` | **4 / true** |
| triggers | **1** |
| função `flexcurtail_audit_append_only` | **1** |
| órfãos de FK | **0** |

**Mais 9 tabelas** comparadas individualmente.

Se qualquer valor divergir, o script reporta e **não declara concluído**.

---

## 9. Riscos que permanecem

| # | Risco | Mitigação |
|---|---|---|
| 1 | Diferença de versão 16.2 → 17.12 | compatível; dump é SQL padrão |
| 2 | Timeout do pooler em operação longa | `PGCONNECT_TIMEOUT=15`; restore de 13 MB deve levar ~1-2 min |
| 3 | Trigger append-only bloquear o load | `pg_restore` cria triggers **após** os dados |
| 4 | Avisos não-fatais do `pg_restore` | o script os exibe e avalia pelo conteúdo, não só pelo código de saída |
| 5 | Sequência recriada em 1 | `pg_restore` inclui `SEQUENCE SET`; validaremos `4 / true` |

### O risco 1 tem uma salvaguarda

Se o `pg_restore` 16.2 encontrar algo incompatível com o servidor 17, ele
**emite erro e o script captura**. Nesse caso nenhum dado é dado como migrado —
e o destino vazio permite simplesmente tentar de novo.

---

## 10. Aguardando aprovação

**Autenticação e pré-validação concluídas.** Nada foi alterado no Supabase.

| Estado | |
|---|---|
| Senha | **válida** |
| Conexão | **estabelecida** |
| Destino | **vazio e pronto** |
| Backup | **validado** |
| Executor | **pronto** |
| Aprovação | **pendente** |

Autorize e eu executo a restauração com validação completa das 18 contagens e
dos 4 controles de integridade.
