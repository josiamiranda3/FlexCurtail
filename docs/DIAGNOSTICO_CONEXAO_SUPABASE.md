# Migração Supabase — senha não autentica

**Data:** 29/11/2026 · **Restore executado:** **NÃO** ·
**Resultado:** `BLOQUEADO — credencial rejeitada pelo Supabase`

---

## 1. O que testei

Você enviou a mesma senha. Antes de repetir o teste, investiguei **duas hipóteses
que ainda não havia descartado**:

### Hipótese 1 — o tenant está em outro cluster

O erro do `aws-1` era `password authentication failed for user "postgres"` —
note que diz `postgres`, não `postgres.hikgpluumbqzbhhhjcjb`. Isso sugeria que
o tenant podia estar em outro lugar.

**Varri 26 combinações** (13 regiões × 2 prefixos):

| Região | Resultado |
|---|---|
| `aws-1-us-west-2` | **TENANT EXISTE / senha errada** |
| Todas as outras 25 | tenant não encontrado (ou host inexistente) |

**Conclusão:** o tenant está **apenas** em `aws-1-us-west-2`. **O host que você
indicou está correto.**

### Hipótese 2 — a senha tem caracteres especiais que quebram a URL

Numa connection string, `@`, `/`, `:`, `?`, `#` precisam de percent-encoding. Se
a senha contivesse algum, o parse quebraria e o erro pareceria "senha
incorreta".

**Testei passando a senha por `kwargs`** (`password=...`), sem montar URL:

| Interpretação | Tamanho | Resultado |
|---|---|---|
| Sem reticências | 10 chars | **senha incorreta** |
| Com reticências | 13 chars | **senha incorreta** |
| Com um ponto | 11 chars | **senha incorreta** |

**Nenhuma autenticou.** Não é problema de parse de URL.

---

## 2. O que isso significa

| Item | Estado |
|---|---|
| Host do pooler | **correto** — `aws-1-us-west-2` |
| Porta 5432 (Session) | **aberta** |
| IPv4 | **funciona** |
| Tenant | **existe** |
| SSL | **exigido e ofertado** |
| **Senha** | **incorreta** |

O Supabase chegou a processar cada tentativa e responder
`password authentication failed`. **A camada de rede e o projeto estão certos;
a credencial não.**

### Por que não insisto

Não vou testar mais variações. Isso deixaria de ser diagnóstico e passaria a
força bruta contra um serviço externo — o que você proibiu e eu concordo.

---

## 3. Como destravar

### Opção A — redefinir a senha no painel (mais direto)

1. Painel do Supabase → projeto `hikgpluumbqzbhhhjcjb`
2. **Settings** → **Database**
3. **Reset database password**
4. Copie a senha gerada — **sem reticências**, completa

Senhas geradas pelo Supabase não têm reticências. O `...` na mensagem pode ser
justamente o que estava sendo testado.

Depois:

```bash
cd backend && source .venv/Scripts/activate
python scripts/migrar_para_supabase.py
```

O script pede a senha com `getpass` (não ecoa) e executa as 10 etapas.

### Opção B — copiar a connection string do painel

Settings → Database → **Connection string** → aba **Session pooler**.

A string já vem pronta, com host, porta, usuário e senha. Cole no prompt do
script quando ele pedir a senha — ou execute você mesmo:

```bash
cd backend && source .venv/Scripts/activate
BIN=.venv/Lib/site-packages/pgserver/pginstall/bin

$BIN/pg_restore --no-owner --no-privileges \
  --dbname="postgresql://postgres.hikgpluumbqzbhhhjcjb:SENHA@aws-1-us-west-2.pooler.supabase.com:5432/postgres" \
  ../backups/flexcurtail-origem-para-supabase-20261129-145412.dump
```

### Opção C — confirmar o projeto correto

Vale conferir se `hikgpluumbqzbhhhjcjb` é o ref do projeto certo. O painel
mostra o **Project Reference** em Settings → General. Se for outro, a senha
desse projeto nunca funcionaria aqui.

---

## 4. O executor está pronto

`backend/scripts/migrar_para_supabase.py` — 10 etapas, testado em falha.

| # | Etapa | Aborta se |
|---|---|---|
| 0 | Backup e binários | ausente/corrompido |
| 1 | Senha via `getpass` | vazia |
| 2 | Autenticação SSL | senha errada, tenant ausente |
| 3 | Identidade (db, user, SSL) | divergente |
| 4 | **Destino vazio** | **há tabelas → aborta** |
| 5 | `plpgsql` presente | ausente |
| 6 | `pg_restore --no-owner --no-privileges` | — |
| 7 | 18 contagens | divergência → reporta |
| 8 | hash, sequência, trigger, função | divergência → reporta |
| 9 | FKs órfãs | órfãos → reporta |

**Testado com senha inválida:** abortou antes de qualquer restore, com mensagem
clara e sem tocar no destino.

---

## 5. Preservação

| Item | Valor | Estado |
|---|---|---|
| Banco local | **7.546 / 37.730 / 32** | **intacto** |
| Hash | `0f59ea1888091452` | inalterado |
| `.env` | 29/11 07:25 | **não alterado** |
| Backup | 13,25 MB | **intacto** |
| Scripts auxiliares da sonda | — | **removidos** |
| Senha em arquivo | — | **zero ocorrências** |

### Sobre a credencial

Usei a senha **apenas em memória**, no processo. Removi os scripts de sondagem.
Varredura final em todo o projeto (`.py`, `.ts`, `.json`, `.yaml`, `.md`,
`.txt`): **zero ocorrências**.

Inclusive removi o prefixo que eu havia citado em um relatório anterior — não
deveria estar ali.

---

## 6. Status

| Fase | Estado |
|---|---|
| 1 — Auditoria | ✅ |
| 2 — Backup validado | ✅ |
| 3 — Supabase | 🟡 rede OK, tenant localizado, **senha pendente** |
| 4 — Migração | ⛔ |
| 5 — Backend | ✅ |
| 6/7 — Deploy artifacts | ✅ |
| 8 — Loop de login | ✅ |

**Dois itens foram descartados nesta rodada:** cluster errado e problema de
encoding na URL. **Resta uma causa única: a senha.**

Tudo o mais está pronto. Assim que a credencial correta chegar, a migração é
uma execução de ~2 minutos.
