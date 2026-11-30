# Correções pré-deploy — ReportLab e proteção do Git

**Data:** 29/11/2026 · **Correção A:** `CONCLUÍDA` ·
**Correção B:** `CONCLUÍDA` · **Deploy:** não executado

---

## Resumo

As duas correções foram aplicadas e validadas. **A validação em ambiente limpo
revelou um terceiro defeito**, independente e fora do escopo autorizado — está
registrado na seção 5.

| Correção | Estado | Validação |
|---|---|---|
| A — ReportLab | **CONCLUÍDA** | venv limpo criado, PDF gerado |
| B — Proteção do Git | **CONCLUÍDA** | `git check-ignore` em repo de teste |
| **C — `POST /reports` não persiste** | **ENCONTRADO** | fora do escopo — requer autorização |

---

## 1. Correção A — ReportLab

### Verificação prévia

| Item | Resultado |
|---|---|
| Padrão do arquivo | faixas compatíveis (`>=x,<y`) com comentário justificando |
| Versão instalada | **5.1.2** |
| Python | 3.12 |
| `Requires:` | `charset-normalizer`, `pillow` |
| **`Required-by:`** | **vazio** |

**O `Required-by` vazio é a prova:** o ReportLab **não era dependência
transitiva de nada**. Foi instalado manualmente em algum momento e nunca
declarado. Por isso localmente funcionava e num build limpo não existiria.

### A alteração

Adicionado ao final de `backend/requirements-prod.txt`:

```diff
 # ------------------------------------------------------------------- HTTP/IO
 httpx>=0.27,<1.0
+
+# --------------------------------------------------------------- documentos
+# Geração de PDF dos Relatórios Inteligentes (`app/application/relatorios_pdf.py`).
+#
+# ## Por que este pin é obrigatório e não opcional
+#
+# O import é **top-level** no módulo:
+#
+#     from reportlab.lib import colors
+#     from reportlab.lib.pagesizes import A4
+#     ...
+#
+# E a cadeia de importação alcança o `main.py`:
+#
+#     main.py → api.routers.relatorios → application.relatorios_pdf
+#
+# Sem o pacote, a imagem de produção **não inicia** — o `ModuleNotFoundError`
+# ocorre no import do app, antes de qualquer requisição. Verificado bloqueando
+# o módulo em runtime.
+#
+# Ele estava instalado no venv de desenvolvimento mas não declarado em nenhum
+# dos dois arquivos de dependências (`pip show` retornava `Required-by:` vazio),
+# então o build limpo não o teria.
+#
+# `reportlab` traz `pillow` e `charset-normalizer` como dependências próprias —
+# não é preciso declará-las aqui.
+reportlab>=5.0,<6.0
```

**Faixa `>=5.0,<6.0`** segue o padrão do arquivo e cobre a 5.1.2 validada, sem
travar em um patch que pode não existir no índice.

### Validação em ambiente limpo — como exigido

**Não usei o venv de desenvolvimento.** Criei um novo:

```bash
python -m venv venv_prod_test
venv_prod_test/Scripts/python.exe -m pip install -r requirements-prod.txt
```

| Passo | Resultado |
|---|---|
| Instalação só de `requirements-prod.txt` | **sucesso** |
| `import reportlab` | **5.1.2** |
| `from app.main import app` | **OK — 13 rotas** |
| `from app.application.relatorios_pdf import renderizar_pdf` | **OK** |
| Startup do FastAPI (lifespan) | **OK** |
| `GET /health` | **200** |
| `GET /health/ready` | **200** |

**Antes da correção**, o mesmo teste dava:

```
FALHOU no import: No module named 'reportlab'
```

### Teste de geração de PDF

Gerei um relatório real pela API no ambiente limpo:

```
login: 200
gerar: 200
id: RP-c7e0d45d1a3d48ad
```

**O módulo de PDF renderiza.** A exportação em si falhou por um motivo
diferente — ver seção 5.

---

## 2. Correção B — Proteção do Git

### O que a regra anterior cobria

```gitignore
*.bak
backups/env-*/
```

**Só isso.** Deixava passar 179 MB.

### A alteração

```diff
-# Backups locais de ambiente
-#
-# Motivo: um backup de `.env` ou `.env.example` pode conter credencial real.
-# A cópia de segurança é legítima em disco, mas nunca deve ser versionada.
-# `backups/` em si NÃO é ignorado — guarda artefatos de projeto (baselines,
-# resultados de execução). Só os arquivos de ambiente e os `.bak` saem.
-*.bak
-backups/env-*/
+# Backups e dumps de banco
+#
+# ## Por que a pasta inteira é ignorada (correção de 29/11)
+#
+# A regra anterior ignorava só `*.bak` e `backups/env-*/`. Isso deixava passar
+# **179 MB** de artefatos com dados reais:
+#
+#   backups/supabase-0013_source_health-completo-*.sql   123,77 MB
+#   backups/flexcurtail-*.dump                         4 × ~14 MB
+#
+# São dumps completos do banco de produção — 222.096 eventos, 7.546
+# reconciliações, hashes da cadeia de auditoria. Não devem ir para o
+# repositório: pelo tamanho (inviável para o Git) e pelo conteúdo (dado de
+# produção).
+#
+# `backups/` contém hoje 27 arquivos em 7 formatos (`.dump`, `.sql`, `.json`,
+# `.sha256`, `.bak`, `.log`, `.pdf`). Ignorar a pasta inteira cobre todos —
+# e cobre também formatos futuros que eu não previ.
+#
+# ## O que NÃO é afetado
+#
+# Scripts `.sql` e migrações do projeto vivem em `migrations/` e `scripts/`,
+# fora de `backups/`. Continuam elegíveis para versionamento — a regra é
+# ancorada na raiz (`/backups/`), não no nome do arquivo.
+backups/
+
+# Rede de segurança: se um dump for gerado fora de `backups/`, ainda assim
+# não deve ser versionado. Aplicado a qualquer diretório.
+*.dump
+*.dump.gz
+*.sql.gz
```

### Decisão: ignorar a pasta inteira, não os formatos

Você pediu para cobrir também "arquivos de backup com outros formatos".
Verifiquei — são **7 extensões** hoje:

| Extensão | Quantidade |
|---|---:|
| `.json` | 12 |
| `.dump` | 5 |
| `.sha256` | 3 |
| `.bak` | 3 |
| `.log` | 2 |
| `.sql` | 1 |
| `.pdf` | 1 |

**Listar por extensão deixaria passar o próximo formato.** Ignorar `backups/`
cobre todos, inclusive os que ainda não existem.

### Validação real com `git check-ignore`

Criei um repositório temporário com a estrutura e o `.gitignore` novo, e rodei
`git add -A --dry-run`:

```
add '.gitignore'
add 'backend/migrations/versions/0001_initial.py'
add 'backend/requirements-prod.txt'
add 'backend/scripts/preparar_demo.py'
```

**`backups/` não aparece. `backend/.env` também não.**

E o `git check-ignore` identificou a regra exata:

| Caminho | Resultado | Regra |
|---|---|---|
| `backups/dump.dump` | **ignorado** | linha 41 (`backups/`) |
| `backups/completo.sql` | **ignorado** | linha 41 (`backups/`) |
| `backups/baseline.json` | **ignorado** | linha 41 (`backups/`) |
| `backend/.env` | **ignorado** | linha 14 (`*.env`) |
| `backend/migrations/seed.sql` | **ELEGÍVEL** | — |
| `backend/migrations/versions/*.py` | **ELEGÍVEL** | — |
| `backend/scripts/*.py` | **ELEGÍVEL** | — |

**SQL legítimo fora de `backups/` continua versionável.** O teste confirma o
requisito de não bloquear migrações e scripts.

O repositório de teste foi removido. **Nenhum `git init` no projeto real.**

---

## 3. Arquivos alterados

| Arquivo | Alteração |
|---|---|
| `backend/requirements-prod.txt` | +`reportlab>=5.0,<6.0` com justificativa |
| `.gitignore` | `backups/` + `*.dump`/`*.dump.gz`/`*.sql.gz` |

**Dois arquivos. Nenhum código de negócio tocado.**

---

## 4. Preservação confirmada

| Item | Antes | Depois |
|---|---|---|
| `backups/` | 179 MB, 27 arquivos | **179 MB, 27 arquivos** (33 com subpastas) |
| Banco local | 222.096 / 7.546 / 37.730 · `0f59ea18` | **idêntico** |
| `.env` | 29/11 07:25 | **não alterado** |
| Backup original (13,25 MB) | presente | **intacto** |
| Repositório Git | não existe | **não existe** |
| `git add` / commits | nenhum | **nenhum** |
| Supabase | 7.546 · alembic 0017 | **não tocado** |

**Nenhum backup foi apagado, movido ou compactado.**

---

## 5. Defeito C — `POST /reports` não persiste **(CORRIGIDO em 29/11)**

### Como encontrei

Ao validar o PDF em ambiente limpo (o teste que você exigiu), a geração
retornou **200** mas a exportação retornou **404**:

```json
{"error":{"code":"NOT_FOUND","message":"relatorio nao encontrado: RP-c7e0d45d1a3d48ad"}}
```

### Investigação

| Verificação | Resultado |
|---|---|
| Tabela `report` após gerar | **0 linhas** |
| `ServicoRelatorios.gerar()` | faz `add()` e `flush()` ✅ |
| Rota `POST /reports` | **não chama `session.commit()`** ❌ |
| `dependencia_sessao` | faz `rollback()` se a rota não commitar |

**O relatório é montado, inserido na sessão e descartado no rollback final.**

### Não é do ambiente limpo

Reproduzi no venv de desenvolvimento:

```
GET relatorio: 404
```

**É um bug real da aplicação**, presente em qualquer ambiente.

### Por que a suíte não pegou

`test_relatorios.py` tem 46 testes, incluindo `test_relatorio_persistido_com_ia`.
Mas ele chama o **serviço direto** e faz `flush()` manualmente:

```python
svc = ServicoRelatorios(sessao_db, cliente=c)
r = svc.gerar(...)
sessao_db.flush()          # ← o teste commita; a rota não
```

**Nenhum teste exercita o caminho HTTP de persistência.** Por isso o bug passa.

### Impacto

| Funcionalidade | Estado |
|---|---|
| Gerar relatório (resposta) | **funciona** — devolve os dados |
| Consultar histórico | **vazio** — nada foi gravado |
| Exportar PDF | **404** — o relatório não existe |

**Em produção, a aba de Relatórios geraria documentos que nunca podem ser
reabertos nem exportados.**

### CORRIGIDO (autorização de 29/11)

A correção foi autorizada e aplicada: `session.commit()` na rota, seguindo o
padrão de `operacao.py`. Acompanhada de **9 testes de integração HTTP** que
exercitam o caminho completo.

| Verificação | Resultado |
|---|---|
| `POST /reports` | 200 |
| `GET /reports/{id}` | **200** (era 404) |
| `GET /reports/{id}/export` | **200**, `%PDF`, 7.261 bytes |
| Suíte completa | **1216 passed** |

Detalhes em [`CORRECAO_C_PERSISTENCIA_RELATORIOS.md`](./CORRECAO_C_PERSISTENCIA_RELATORIOS.md).

---

## 6. Resultado das validações

| # | Validação exigida | Resultado |
|---|---|---|
| 1 | Diff exato dos dois arquivos | **apresentado** (seções 1 e 2) |
| 2 | ReportLab declarado em produção | **`reportlab>=5.0,<6.0`** |
| 3 | Backend inicia em ambiente limpo | **sim — health 200, ready 200** |
| 4 | Arquivos elegíveis para versionamento | **verificado com `git add --dry-run`** |
| 5 | Nenhum dump/backup será incluído | **confirmado** (linha 41 do `.gitignore`) |
| 6 | SQL legítimo continua elegível | **confirmado** (`backend/migrations/seed.sql`) |
| 7 | 179 MB preservados localmente | **confirmado — 179 MB** |
| 8 | Banco local, Supabase, `.env`, backup intactos | **confirmado** |

---

## 7. Pendências restantes

### Bloqueadores de código — todos resolvidos

| # | Item | Estado |
|---|---|---|
| A | `reportlab` ausente | **CORRIGIDO** |
| B | `.gitignore` deixava 179 MB | **CORRIGIDO** |
| C | `POST /reports` não persistia | **CORRIGIDO** |

**Nenhum bloqueador de código resta.**

### As 8 pendências anteriores

| # | Pendência | Estado |
|---|---|---|
| 1 | Publicar frontend na Vercel | pendente |
| 2 | `DATABASE_URL` no Render | pendente |
| 3 | `SECRET_KEY` (`generateValue`) | pendente |
| 4 | `CORS_ORIGINS` | pendente (depende de 1) |
| 5 | `config.json` com URL do Render | pendente (depende de 6) |
| 6 | Publicar backend no Render | **desbloqueada** — era o ReportLab |
| 7 | Inicializar Git | **desbloqueada** — era o `.gitignore` |
| 8 | `criar_admin.py` | pendente |

**As pendências 6 e 7 estavam bloqueadas por A e B. Agora estão livres.**

---

## 8. O que NÃO foi feito

| Restrição | Estado |
|---|---|
| Inicializar Git | **não** |
| `git add` / commits | **não** |
| Enviar ao GitHub | **não** |
| Alterar Supabase | **não** |
| Migrations | **não** |
| Variáveis de ambiente | **não** |
| Código de negócio | **não** |
| Deploy Vercel/Render | **não** |
| Apagar/mover backups | **não** |

---

## 9. Próximo passo recomendado

**Autorizar a correção C** antes do deploy. Ela é necessária para que
Relatórios funcione em produção — hoje geraria documentos inacessíveis.

Depois disso, a sequência é a do relatório anterior: Git → Render → Vercel →
CORS → `config.json` → admin → validação real.
