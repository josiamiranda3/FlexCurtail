# Diagnóstico — conexão local com o Supabase

**Data:** 29/11/2026 · **Alterações:** **nenhuma** ·
**Resultado:** `CAUSA COMPROVADA`

---

## 1. Causa — uma frase

**O backend não está tentando conectar ao Supabase.** Está tentando um
PostgreSQL local em `127.0.0.1:5432` que não existe.

O `.env` contém um **placeholder**, e o backend foi iniciado sem a variável de
ambiente que o sobrescreveria.

---

## 2. Configuração efetivamente carregada

Obtida em runtime pelo próprio `Settings`, sem imprimir senha:

| Campo | Valor |
|---|---|
| Driver | `postgresql+psycopg` |
| Host | **`127.0.0.1`** |
| Porta | **`5432`** |
| Banco | **`flexcurtail`** |
| Usuário | `postgres` (do placeholder) |
| SSL | **vazio** — o driver decide |
| `connect_timeout` | **10 s** |
| Origem | **`.env`** (nenhuma env var definida no shell) |

### A que isso corresponde

| Destino | É este? |
|---|---|
| Host direto do Supabase (`db.*.supabase.co`) | **não** |
| **Session Pooler** (`aws-1-us-west-2:5432`) | **não** |
| Transaction Pooler (6543) | **não** |
| **PostgreSQL local** | **sim** — `127.0.0.1` |

**Não há qualquer referência ao Supabase na configuração carregada.**

---

## 3. De onde vem a URL

| Fonte | Estado |
|---|---|
| Shell (`FLEXCURTAIL_DATABASE_URL`) | **ausente** |
| `backend/.env` | **`postgresql+psycopg://***:***@127.0.0.1:5432/flexcurtail`** |
| `Settings` (default do código) | `127.0.0.1:5432/flexcurtail` |

**Nenhuma variável `FLEXCURTAIL_*` está definida no shell.** O processo carregou
o `.env` literalmente.

### A precedência está correta

Testei: com `FLEXCURTAIL_DATABASE_URL` definida, ela **vence** o `.env`.

```
sem env var → ***@127.0.0.1:5432/flexcurtail
com env var → ***@aws-1-us-west-2.pooler.supabase.com:5432/postgres
env var vence: True
```

**O código está certo.** O problema é operacional: a variável não foi exportada.

---

## 4. DNS e TCP

### O host configurado

```
127.0.0.1:5432
  TCP: False — nada escutando
```

**Confirmado.** O PostgreSQL local **não** está na 5432.

### Onde o PostgreSQL local realmente está

| Porta | Estado |
|---|---|
| **55059** | **LISTEN** — PID 9504 (cluster embarcado do `pgserver`) |
| 5432 | **livre** |
| 59239 | livre |

O `pgserver` escolhe porta livre a cada inicialização. Hoje: **55059**.

**O banco `flexcurtail` (nome pedido pelo `.env`) não existe** — o database do
cluster local chama-se `postgres`.

### Os hosts do Supabase

| Host | A (IPv4) | AAAA (IPv6) |
|---|---|---|
| `db.hikgpluumbqzbhhhjcjb.supabase.co` | **nenhum** | `2600:1f14:1aae:...` |
| `aws-1-us-west-2.pooler.supabase.com` | **34.215.156.231, 44.252.246.120, 44.225.139.66** | nenhum |

**A máquina não tem IPv6 global.** O host direto `db.*` resolveria apenas para
AAAA — **inutilizável aqui**, como já havia sido diagnosticado.

O **Session Pooler tem IPv4** e é alcançável.

---

## 5. Reprodução do erro

Executei a URL exata que o backend carrega, com o mesmo driver e timeout:

```
driver : postgresql+psycopg
destino: 127.0.0.1:5432/flexcurtail
ssl    : (vazio)

FALHOU em 10.3s
  psycopg.errors.ConnectionTimeout: connection timeout expired
```

**Idêntico ao erro relatado, na mesma linha (513) e com o mesmo tipo.**

### Por que `ConnectionTimeout` e não "connection refused"

O Windows, ao conectar em loopback sem listener, pode ficar em retry de SYN até
o `connect_timeout` expirar em vez de receber RST imediato. O sintoma aparece
como timeout.

---

## 6. A conexão que funciona

Testei o **Session Pooler** com a credencial já validada:

```
SELECT 1        → 1
TLS             → True
contexto        → ('postgres', 'postgres')
usuarios        → 4 (leitura)
tempo           → 2.53s
```

**Conexão de leitura aprovada.** O banco remoto está acessível; falta apenas o
backend apontar para ele.

### Comparação: configurada vs. que funciona

| Campo | Carregada (falha) | Session Pooler (funciona) |
|---|---|---|
| Host | `127.0.0.1` | `aws-1-us-west-2.pooler.supabase.com` |
| Porta | 5432 | **5432** (mesma) |
| Banco | `flexcurtail` | `postgres` |
| Usuário | `postgres` | `postgres.hikgpluumbqzbhhhjcjb` |
| SSL | vazio | **`require`** |
| IPv4 | — | ✅ |
| Resultado | **timeout** | **SELECT 1 = 1** |

**A porta 5432 está certa.** O que difere é host, banco, usuário e SSL.

---

## 7. Correção recomendada

**Uma única ação: exportar `FLEXCURTAIL_DATABASE_URL` antes de iniciar.**

**Não altere o `.env`** — ele é o placeholder de desenvolvimento e mantê-lo
assim permite que o `pgserver` funcione quando for o caso.

### Comando correto

```bash
cd /c/Users/Josia\ Mirande/Desktop/Flexcurtail/backend
source .venv/Scripts/activate

export FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres.hikgpluumbqzbhhhjcjb:<SENHA>@aws-1-us-west-2.pooler.supabase.com:5432/postgres"
export FLEXCURTAIL_DB_SSLMODE="require"

uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Substitua `<SENHA>` pela senha do banco. **Não a coloque em arquivo.**

### Por que `DB_SSLMODE=require`

O Session Pooler exige TLS. Sem `sslmode`, o psycopg negocia o padrão
(`prefer`) — funciona, mas `require` **falha explicitamente** se o TLS não for
estabelecido, em vez de cair em texto claro silenciosamente.

### Verificação após iniciar

```bash
curl -s http://127.0.0.1:8000/health/ready
# {"status":"ready","banco":true}
```

Se retornar `banco:false`, a URL não pegou — confira se o `export` foi na
**mesma sessão** do `uvicorn`.

### Alternativa: usar o banco local

Se a intenção era trabalhar com os dados locais:

```bash
export FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres:@127.0.0.1:55059/postgres"
```

Note: **porta 55059** (a atual do `pgserver`) e **banco `postgres`** (não
`flexcurtail`). O script `scripts/iniciar_backend.py` faz isso automaticamente,
descobrindo a porta.

---

## 8. Duas notas sobre o comando original

### `--reload` e variáveis de ambiente

`uvicorn --reload` cria um subprocesso. No Windows, ele **herda** o ambiente do
pai — o `export` funciona. Mas se você abrir um terminal novo, a variável se
perde.

**Reinicie o `uvicorn` depois de exportar**, não antes.

### A porta 8000

O comando usa `127.0.0.1:8000`. Se houver socket órfão nessa porta (problema já
registrado em sessões anteriores), o bind falha. O script
`scripts/iniciar_backend.py` detecta e usa `0.0.0.0` como alternativa.

---

## 9. O que NÃO foi feito

| Restrição | Estado |
|---|---|
| Modificar o `.env` | **não** |
| Imprimir senha ou URL completa | **não** — mascaradas |
| Alterar credenciais | **não** |
| Criar usuários | **não** |
| Executar migrations | **não** |
| Alterar o banco local | **não** |
| Modificar o schema do Supabase | **não** |
| Operações de escrita | **não** — só `SELECT 1` e `count(*)` |
| Alterar código | **não** |
| Substituir 5432 por 6543 | **não** |

---

## 10. Resumo

| Item | Resultado |
|---|---|
| Host carregado | `127.0.0.1` |
| Porta | 5432 |
| Banco | `flexcurtail` |
| Driver | `postgresql+psycopg` |
| SSL | vazio |
| DNS 127.0.0.1 | loopback (sem DNS) |
| TCP 127.0.0.1:5432 | **falha** — sem listener |
| Local real | **55059**, database `postgres` |
| Supabase `db.*` | **só IPv6** — inalcançável |
| Session Pooler | **IPv4 OK** |
| `SELECT 1` no pooler | **1** · TLS True · 2,53 s |
| **Causa** | `.env` com placeholder; env var não exportada |
| **Correção** | exportar `FLEXCURTAIL_DATABASE_URL` + `DB_SSLMODE=require` |

**Nenhuma configuração foi alterada.** Aguardo autorização para qualquer
mudança — embora a correção seja apenas exportar a variável no shell, sem tocar
em arquivo.
