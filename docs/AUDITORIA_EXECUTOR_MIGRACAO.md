# Auditoria do executor de migração

**Data:** 29/11/2026 · **Restore executado:** **NÃO** ·
**Resultado:** `4 DEFEITOS ENCONTRADOS E CORRIGIDOS`

---

## 1. Respostas diretas

| # | Pergunta | Resposta |
|---|---|---|
| 1 | O usuário PostgreSQL está correto? | **SIM** — `postgres.hikgpluumbqzbhhhjcjb` |
| 2 | Host e porta corretos? | **SIM** — `aws-1-us-west-2.pooler.supabase.com:5432` |
| 3 | O executor preserva a senha integralmente? | **SIM, após correção** — 15/15 casos |
| 4 | Erro na implementação? | **SIM — 4 defeitos** (abaixo) |
| 5 | Pronto para novo teste? | **SIM** |

---

## 2. A tentativa com usuário `postgres`

Você notou isso no relatório anterior. **Não foi o script.**

### De onde veio

Do **meu comando manual de diagnóstico**, que testava se o problema era
percent-encoding na URL. Naquele teste passei `user="postgres.<ref>"`, mas a
mensagem devolvida pelo Supabase diz `for user "postgres"`.

### Por que a mensagem diz `postgres`

O Session Pooler **roteia por tenant** usando o prefixo antes do ponto:

```
postgres.<ref>  →  identifica o tenant  →  autentica como "postgres"
postgres        →  sem tenant          →  "tenant/user ... not found"
```

Depois de resolver o tenant, o pooler repassa ao backend PostgreSQL como o
usuário real do banco, que é `postgres`. **A mensagem é normal.**

### Verificação

| Tentativa | Usuário enviado | Erro |
|---|---|---|
| Script | `postgres.hikgpluumbqzbhhhjcjb` | `password authentication failed` |
| Sem tenant | `postgres` | **`tenant/user not found`** |

**Erros diferentes.** Se o script enviasse `postgres` puro, teria dado
`tenant not found`. Ele envia o usuário correto.

### Correção aplicada

O script agora exibe o alvo antes de conectar:

```
alvo : postgresql://postgres.hikgpluumbqzbhhhjcjb:***@aws-1-us-west-2.pooler.supabase.com:5432/postgres
```

Fica evidente qual usuário está sendo usado.

---

## 3. Os quatro defeitos encontrados

### Defeito 1 — a senha era interpolada na URL *(crítico)*

```python
# ANTES
url = f"postgresql://postgres.{REF}:{senha}@{HOST}:{PORTA}/{DATABASE}"
```

**Por que é um bug:** numa URL, a senha precisa de percent-encoding para
`@ : / ? # % & = + espaço`. Se contiver algum, o driver interpreta como sintaxe
da URL — e o erro resultante é **indistinguível de "senha incorreta"**.

Uma senha com `@` seria cortada em duas: `user:senha@parte2@host`. O driver
tentaria host `parte2@host`.

**Correção:** a senha vai por parâmetro, nunca na URL.

```python
psycopg.connect(
    host=HOST, port=PORTA, dbname=DATABASE,
    user=USUARIO, password=senha,   # valor bruto
    sslmode="require",
)
```

### Defeito 2 — o `pg_restore` recebia a senha em `argv` *(crítico)*

```python
# ANTES
comando = [pg_restore, "--no-owner", "--no-privileges", "--dbname", url, backup]
```

**Por que é um bug:** `argv` é visível via `ps`, WMI e logs de auditoria do
Windows. A senha ficaria exposta durante toda a restauração.

**Verifiquei o mecanismo:**

```powershell
Get-CimInstance Win32_Process -Filter "ProcessId=$id"
  → CommandLine: "C:\WINDOWS\system32\cmd.exe" /c timeout /t 4 ...
```

A linha de comando é legível por qualquer processo do usuário.

**Correção:** a senha vai por `PGPASSWORD` no ambiente do processo filho.

```python
ambiente["PGPASSWORD"] = senha
comando = [pg_restore, "--no-owner", "--no-privileges",
           "--host", HOST, "--port", str(PORTA),
           "--username", USUARIO, "--dbname", DATABASE, backup]
```

### Defeito 3 — configuração de conexão duplicada

Havia **dois** `psycopg.connect(url, ...)` em pontos diferentes do script
(autenticação e validação). Se um fosse alterado e o outro não, as etapas
usariam configurações diferentes.

**Correção:** uma única `_conectar(senha)` usada por todas as etapas.

### Defeito 4 — o script imprimia o tamanho da senha

```python
print(f"  recebida : {len(senha)} caracteres")   # REMOVIDO
```

Você pediu para não expor o tamanho. Removido.

### Bônus — `.strip()` poderia truncar senhas válidas

```python
if not senha.strip():    # só para validar vazio
```

Isso **não altera** a senha (o valor original é preservado), mas era ambíguo.
Agora é `if not senha:` e o comentário explica que espaços podem ser
significativos.

---

## 4. Testes de preservação

Testei 15 tipos de senha no caminho real do script:

| Caso | Resultado |
|---|---|
| simples, `@`, `:`, `/`, `?`, `#`, `%`, `&`, `=+` | **preservada** |
| espaço interno, no início, no fim | **preservada** |
| acentos, unicode | **preservada** |
| 128 caracteres | **preservada** |
| com reticências | **preservada** |

**15 de 15.** Nenhuma transformação, nenhum truncamento, nenhum `strip`.

### Verificações estáticas no código

| Verificação | |
|---|---|
| usa `password=` (kwargs), não URL | **OK** |
| não faz `senha.strip()` no valor usado | **OK** |
| não faz `senha.replace(` | **OK** |
| não faz `senha.encode(` | **OK** |
| `pg_restore` usa `PGPASSWORD` | **OK** |
| `pg_restore` **não** usa URL com senha | **OK** |
| `pg_restore` usa `--dbname DATABASE` (só o nome) | **OK** |
| senha não aparece em `comando[]` | **OK** |
| não imprime o tamanho | **OK** |
| `sslmode="require"` | **OK** |
| porta 5432 | **OK** |
| usuário com project-ref | **OK** |
| função de conexão única | **OK** |

`6543` aparece só em comentário e mensagem final — nunca em código.

---

## 5. Teste de falha

Executei com senha inválida para confirmar o comportamento:

```
--------------------------------------------------------------------------
  2. CONEXAO E AUTENTICACAO
--------------------------------------------------------------------------
  alvo     : postgresql://postgres.hikgpluumbqzbhhhjcjb:***@aws-1-...:5432/postgres

==========================================================================
  ABORTADO
==========================================================================
  Senha incorreta. Nada foi alterado no destino.
  Se a senha foi copiada do painel, verifique se nao houve
  truncamento ao colar (especialmente caracteres no final).

  O banco local NAO foi tocado e continua como ponto de rollback.
```

**Sem restaurar, sem expor a senha, sem tocar no destino.**

---

## 6. O que isso significa para o diagnóstico

Os quatro defeitos eram reais, mas **nenhum deles explica a falha de
autenticação anterior**:

| Defeito | Poderia causar "senha incorreta"? |
|---|---|
| 1 — senha na URL | **Só se a senha tivesse caractere especial.** Testei também via kwargs, sem URL — falhou igual |
| 2 — senha em argv | Não afeta autenticação |
| 3 — config duplicada | Não afeta autenticação |
| 4 — tamanho exibido | Não afeta autenticação |

**O teste via `kwargs` (sem URL) foi feito antes desta correção e também
falhou.** Isso descarta o defeito 1 como causa.

**Portanto:** a senha realmente não confere. As correções tornam o executor
confiável, mas não mudam o resultado da autenticação.

---

## 7. Preservação

| Item | Estado |
|---|---|
| Banco local | **7.546 / 37.730 / 32** · hash `0f59ea18` |
| `.env` | 29/11 07:25 — **não alterado** |
| Backup | 13,25 MB — **intacto** |
| `pg_restore` executado | **NÃO** |
| Alembic | **NÃO** |
| Deploy | **NÃO** |
| Senha em arquivo | **zero ocorrências** |

---

## 8. Conclusão

**O executor está correto e pronto.** Host, porta, database, usuário e SSL
conferem. A senha é preservada integralmente em 15 cenários. O `pg_restore`
não expõe a credencial.

**A falha de autenticação persiste por um motivo único: a senha.**

### Recomendação

Antes de redefinir, uma verificação de 30 segundos:

1. Painel do Supabase → **Settings → General** → confirme o **Project
   Reference**. Se não for `hikgpluumbqzbhhhjcjb`, a senha desse projeto nunca
   funcionaria.
2. Se for o correto: **Settings → Database → Reset database password** e copie
   integralmente.

Depois:

```bash
cd backend && source .venv/Scripts/activate
python scripts/migrar_para_supabase.py
```

O script mostra o alvo, pede a senha sem ecoar, verifica o destino vazio e só
então restaura.
