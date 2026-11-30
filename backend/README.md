# FlexCurtail Reconciliation — backend (Fase 0)

Fundação executável: domínio, persistência em memória, migrations e testes.
**Não** contém API, frontend, landing page nem conectores de produção — isso
pertence às fases seguintes.

## Requisitos

- Python 3.12 (o `pyproject.toml` restringe a `>=3.12,<3.13`).

O ambiente já provisionado usa o interpretador em `.venv/` (CPython 3.12.16).

## Instalação

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe sqlalchemy alembic psycopg[binary] pytest pytest-cov ruff mypy
```

## Testes

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Resultado esperado: **312 passed, 58 skipped** — os 58 são os testes de banco, que
exigem `FLEXCURTAIL_DATABASE_URL` e são pulados (nunca falsamente aprovados)
quando a variável não existe.

Com banco:

```powershell
$env:FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres@127.0.0.1:5432/postgres"
.venv\Scripts\python.exe -m pytest -q
```

Resultado esperado: **370 passed**.

## Migrations

A URL vem exclusivamente de `FLEXCURTAIL_DATABASE_URL`. Nenhuma credencial é
versionada e nenhum banco remoto é tocado por padrão.

```powershell
$env:FLEXCURTAIL_DATABASE_URL="postgresql+psycopg://postgres@127.0.0.1:5432/postgres"
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m alembic downgrade base
```

## PostgreSQL efêmero para teste local

Sem Docker, use o PostgreSQL embarcado:

```powershell
# 1. instala uma vez
uv pip install pgserver

# 2. sobe o servidor e mantém vivo (imprime a URL)
.venv\Scripts\python.exe scripts\pg_serve_forever.py "$env:TEMP\flexcurtail_pg"
```

Em outro terminal, use a URL impressa. Para recriar o schema de teste:

```powershell
$env:FLEXCURTAIL_ALLOW_DESTRUCTIVE="1"   # trava de segurança obrigatória
.venv\Scripts\python.exe scripts\reset_db.py
```

## Verificações

```powershell
.venv\Scripts\python.exe -m ruff check app tests migrations scripts
.venv\Scripts\python.exe -m mypy app
.venv\Scripts\python.exe scripts\verify_c1_and_constraints.py   # 6/6 no banco
.venv\Scripts\python.exe scripts\verify_audit_chain.py          # 6/6 no banco
.venv\Scripts\python.exe scripts\run_ci_locally.py              # 15/15 etapas
```

`run_ci_locally.py` reproduz a mesma sequência do job de CI: testes unitários,
Ruff, mypy, `upgrade`, testes de banco sem skip, suíte completa, `downgrade`,
`upgrade` novamente e suíte final.

## CI

`.github/workflows/quality.yml` roda com um serviço PostgreSQL 16 real e **falha
se qualquer teste de banco for pulado**. Dois jobs:

| Job | O que faz |
|---|---|
| `quality` | Python 3.12, dependências, unitários sem banco, Ruff, mypy, PostgreSQL 16 como serviço, `upgrade head`, testes `-m db` com gate anti-skip, suíte completa, verificação de C1/constraints, `downgrade base`, confirmação de schema vazio, `upgrade head` novamente, suíte final |
| `sem-banco` | Prova que a suíte continua utilizável em desenvolvimento local (19 skips explícitos) |

## Estrutura

```
backend/
  app/
    domain/          regras puras: models, calculation, reconciliation,
                     temporal, immutability, audit
    persistence/     repositório em memória, metamodelo SQLAlchemy,
                     serialização de tipos de domínio
  migrations/        Alembic 0001..0012, todas reversíveis
  tests/             unitários, arquiteturais e de banco
  scripts/           utilitários de teste local e verificadores
```

## Invariantes que os testes protegem

| Invariante | Onde |
|---|---|
| Preço negativo é aceito (C1) | `test_models.py`, `test_calculation.py`, `test_migrations_db.py` |
| Energia nunca negativa | `test_models.py`, banco |
| `ASSOCIATED` exige **exatamente as cinco** evidências, cada uma uma vez, **todas `obrigatoria=True`**, todas `PASS` | `test_fase02_invariants.py`, `test_fase03_*` |
| CMO ≠ PLD | `test_reconciliation.py` |
| Subsistema por código, não por nome | `test_models.py`, `test_reconciliation.py` |
| Domínio não importa frameworks | `test_architecture.py` |
| Memória de cálculo determinística | `test_calculation.py` (100 execuções) |
| Auditoria append-only | `test_repository.py`, banco (trigger) |
| Duração sem float (`total_seconds` proibido) | `test_temporal.py` (AST) |
| Hash chain verificável criptograficamente | `test_audit_chain.py`, `test_fase02_db.py` |
| **Imutabilidade sem escape (`_proxy`, `dict.__setitem__`, `__dict__`)** | `test_fase03_immutability.py` |
| **Ordem da cadeia vem de `sequencia`, não de timestamp** | `test_fase02_sequence.py`, `test_fase03_concurrency.py` |
| **Serialização transacional sem bifurcação sob concorrência** | `test_fase03_concurrency.py` |
| **Migração de histórico legado com reautenticação** | `test_fase03_migration_history.py` |
| Associação sem preço persiste com `NULL` | `test_fase01_correcoes.py`, banco |
| Memória e snapshots imutáveis | `test_fase01_correcoes.py`, `test_fase03_immutability.py` |
| Validação `Decimal` uniforme, sem `float` | `test_fase02_invariants.py` |

## Vereditos de reconciliação

São **cinco**, conforme a especificação §18.2 — não existe um sexto:

`ASSOCIATED` · `NO_MATCH` · `INCOMPATIBLE` · `INSUFFICIENT_INFORMATION` · `SYNTHETIC`

---

# Estratégias de integridade (Fase 0.3)

## Imutabilidade — `FrozenMapping`

Quatro tentativas, cada uma fechando um buraco real:

| # | Tentativa | Buraco encontrado |
|---|---|---|
| 1 | Herdar de `dict` e sobrescrever `__setitem__` | `dict.__setitem__(obj, ...)` escrevia, porque o objeto **era** um `dict` |
| 2 | `Mapping` com atributo privado `__dados` | `obj._FrozenMapping__dados["k"] = v` alcançava o `dict` interno |
| 3 | `MappingProxyType` + `__slots__`, sem `__setattr__` | **`f._proxy = {"evil": 2}` trocava o armazenamento inteiro** — `__slots__` impede atributos *novos*, não reatribuir um slot existente |
| 4 | **Atual:** os anteriores **mais** `__setattr__`/`__delattr__` bloqueados e guarda de reinicialização | Nenhum caminho pela interface normal |

A representação atual:

- não herda de `dict`; implementa `Mapping[str, Any]`;
- `__slots__ = ("_proxy",)` e **sem `__dict__`**;
- `__setattr__` e `__delattr__` levantam `TypeError` — protege `f._proxy = ...`,
  `setattr(f, ...)` e `del f._proxy`;
- `__init__` recusa reinicialização depois do primeiro uso —
  `f.__init__({"evil": 2})` levanta `TypeError`;
- o único estado é um `types.MappingProxyType` sobre um dicionário que ninguém mais referencia;
- `dict.__setitem__` no objeto **ou** no proxy falha com `TypeError`;
- `congelar()` recria cada contêiner (dict→`FrozenMapping`, list→`tuple`, set→`frozenset`),
  então mutar o original não afeta o congelado;
- a **inicialização direta** `FrozenMapping({...})` também congela recursivamente.

**Limite declarado:** código privilegiado que chame deliberadamente
`object.__setattr__(f, "_proxy", ...)` consegue trocar o slot — é o mecanismo que o
próprio `__init__` usa. O requisito é proteger a interface normal do objeto e impedir
substituição acidental ou direta, não resistir a código que contorna a linguagem.

**Confirmado** por `test_fase03_immutability.py` (**32 testes**, incluindo os cinco
adicionados na Fase 0.3.1 para o vetor de substituição).

Os testes de substituição são **distintos por caminho de acesso**:

| Teste | Caminho exercitado |
|---|---|
| `test_substituicao_direta_do_armazenamento_bloqueada` | sintaxe `f._proxy = ...` |
| `test_substituicao_via_setattr_bloqueada` | função embutida `setattr(f, ...)` |
| `test_substituicao_via_delattr_bloqueada` | `del f._proxy` |
| `test_reinicializacao_bloqueada` | `f.__init__({"evil": 2})` |
| `test_substituicao_nao_altera_hash` | hash da memória após tentativas |

### Prova de reatividade

`scripts/verify_immutability_tests_bite.py` remove a proteção e exige que os testes
específicos **falhem**. Um `returncode != 0` qualquer não basta — seria falso
positivo de importação ou ambiente. O script exige sete critérios:

1. a transformação alterou de fato o conteúdo;
2. o pytest executou a suíte (há contagem de coletados);
3. `returncode != 0`;
4. `test_substituicao_direta_...` e `test_substituicao_via_setattr_...` aparecem
   explicitamente como `FAILED`;
5. nenhuma falha é de coleta/importação/configuração;
6. restauração em `finally`;
7. o conteúdo restaurado é **idêntico** ao original (SHA-256).

Resultado: 4 testes falham sob sabotagem (os dois exigidos mais `delattr` e hash),
e o arquivo é restaurado com hash idêntico. Os cenários de falso positivo — suíte
quebrada por importação e marcador ausente — são **rejeitados** (verificado).

## Formato da hash chain — legado e atual

| Versão | Chaves do payload canônico |
|---|---|
| **Legado** (antes da Fase 0.2) | `id, ocorrido_em, user_id, acao, entidade_tipo, entidade_id, antes, depois, execution_id, ip, user_agent, hash_anterior` |
| **Atual** (Fase 0.2+) | as mesmas **mais** `sequencia` |

Serialização: JSON com chaves ordenadas, separadores sem espaço, `ensure_ascii=False`,
instante em UTC com microssegundos fixos. `ip` é normalizado **sem máscara de rede**
(`host(inet)`), porque `INET::text` devolve `203.0.113.10/32` e isso faria todo evento
com IP parecer adulterado.

## Reconstrução histórica — migração `0012`

A `0011` original fazia `UPDATE` para o backfill, e o trigger append-only a rejeitava:
impossível migrar um banco com eventos. Além disso, inferia a ordem por
`ROW_NUMBER() OVER (ORDER BY ocorrido_em, id)`.

Procedimento da `0012`:

1. `ALTER TABLE audit_event DISABLE TRIGGER` **dentro da transação da migração**
   (DDL é transacional no PostgreSQL: falha ⇒ rollback ⇒ trigger volta ativo).
2. Lê os eventos e reconstrói a ordem **pela relação `hash_atual` → `hash_anterior`**,
   exigindo: exatamente uma âncora em `GENESIS_HASH`, nenhum predecessor com dois
   sucessores, nenhum ciclo, nenhum órfão, todo hash conferindo no **formato legado**.
3. Atribui `sequencia` na ordem criptográfica e **reautentica** no formato novo.
4. Verifica a cadeia nova **antes** de concluir.
5. Cria `audit_chain_state`, aplica `NOT NULL`/`UNIQUE`/`CHECK`.
6. Reativa o trigger.

Se a cadeia antiga não for reconstruível, a migração **aborta sem escrever nada** —
nunca "conserta" uma cadeia inválida. Coberto por
`test_fase03_migration_history.py` (8 testes, incluindo cadeia adulterada,
múltiplas âncoras, bifurcação e elo quebrado).

## Serialização transacional

`nextval()` **não** é transacional e **não** ordena commits:

```
T1: nextval() -> 10      (sem commit)
T2: nextval() -> 11      (commit)
T1: commit               (10 aparece depois de 11)
```

Duas transações poderiam ler a mesma cabeça e produzir **bifurcação**. Solução: linha
única `audit_chain_state(chain_id PK, last_sequencia, last_hash)`.

Fluxo de registro, em uma transação:

```
SELECT ... FOR UPDATE   -- bloqueia a cabeça; lock até commit/rollback
sequencia = last_sequencia + 1
hash_anterior = last_hash (ou GENESIS_HASH)
hash_atual = recalcular_hash(evento)      -- cálculo no DOMÍNIO
INSERT audit_event
UPDATE audit_chain_state
COMMIT                  -- publica evento e cabeça juntos
```

O `FOR UPDATE` serializa escritores: a segunda transação espera o commit da primeira e
lê a cabeça **já atualizada**. `INSERT` e `UPDATE` da cabeça são atômicos, então a
cabeça nunca aponta para evento inexistente.

## Garantias e limitações da sequência

| Garantia | Como |
|---|---|
| Duas linhas nunca na mesma posição | `UNIQUE (sequencia)` + `FOR UPDATE` |
| Ordem de registro, não de relógio | `sequencia` autenticada no payload |
| Cabeça coerente | `CHECK ((last_sequencia = 0) = (last_hash IS NULL))` |
| **Lacunas** são possíveis | rollback de SEQUENCE queima valores; aceito pela verificação |

**Limitação declarada:** a verificação exige sequência estritamente crescente na ordem
recebida, mas **não reordena**. Um leitor que entregue a cadeia fora de ordem recebe
`SEQUENCIA_INVALIDA` — por design, para não mascarar erro de recuperação.

**`ocorrido_em` regressivo não invalida a cadeia.** Duas transações concorrentes podem
confirmar na ordem inversa à do instante que declararam; a integridade está na
sequência e no encadeamento. Comportamento revisado na Fase 0.3 (antes produzia
`ORDEM_INVALIDA`, um falso positivo sob concorrência real).

## Concorrência — evidência

`scripts/verify_chain_concurrency.py`, contra PostgreSQL real:

| Cenário | Conexões | Resultado |
|---|---|---|
| A | 10 simultâneas | 10 registros, sequências 1..10, sem bifurcação, cadeia íntegra |
| B | 20 simultâneas | 20 registros, sequências 1..20, sem bifurcação, cadeia íntegra |
| C | 1 lenta (rollback) + 1 rápida | rápida esperou 1,52 s pelo lock, ocupou a sequência 1, cabeça == último evento |

## Pendências arquiteturais registradas

| Item | Situação | Etapa |
|---|---|---|
| **Particionamento mensal** de `event` e `price_observation` por `RANGE (inicio)` | **Não implementado.** As tabelas são planas, com índices BRIN (rev. 0008). O volume semi-horário da ONS torna o particionamento necessário, mas exigiria reescrever as tabelas e as FKs | Etapa de dados (Fase 2), com migração dedicada |
| Retenção de 5 anos / 90 dias de log | Regra definida na especificação, sem job de expurgo | Etapa de operação |
| Índices BRIN | Implementados na rev. 0008 como mitigação provisória enquanto o particionamento não existe | — |
| CI em runner do GitHub | Workflow presente e reproduzido localmente (14/14); **nunca executado no GitHub Actions** | Aguardando execução remota |
| Concorrência entre processos | Testada com threads/conexões independentes no mesmo processo; não testada com múltiplos processos/hosts | Necessita validação |



