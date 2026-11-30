# Banco, transações e concorrência

## O incidente que originou esta seção

Em execução real, uma sessão ficou **`idle in transaction`** segurando lock na
tabela `evidence_association` por aproximadamente 25 minutos. A reconstrução da
cadeia de auditoria travou; foi preciso encerrar a sessão via
`pg_terminate_backend`.

Diagnóstico: `pg_stat_activity` mostrava `state = 'idle in transaction'` com
`wait_event_type = 'Client'` — o cliente parou de mandar comandos sem fechar a
transação, e o servidor mantinha os locks.

## Causa raiz

A dependência do FastAPI fazia `close()` sem `rollback()` explícito:

```python
# ANTES — incorreto
def dependencia_sessao():
    s = get_session_factory()()
    try:
        yield s
    finally:
        s.close()          # devolve a conexão, mas...
```

`Session.close()` devolve a conexão ao pool, mas **não garante o encerramento da
transação** em todos os caminhos. Se uma rota fez `SELECT ... FOR UPDATE` e não
comitou (exceção, retorno antecipado, bug), a transação permanecia aberta.

Combinado com a ausência de timeouts no servidor, o lock ficava indefinidamente.

## Correção — cinco defesas

### 1. Rollback explícito em todos os caminhos

```python
def dependencia_sessao():
    s = get_session_factory()()
    try:
        yield s
    except Exception:
        s.rollback()
        raise
    finally:
        with suppress(Exception):
            s.rollback()   # idempotente; garante ausência de transação aberta
        s.close()
```

O `rollback()` no `finally` não é redundante: cobre o caso de erro durante o
próprio rollback do `except`. Se houve commit, o rollback é no-op.

### 2. `pool_reset_on_return='rollback'`

O pool faz rollback ao devolver a conexão. Rede de segurança para código que
esqueça a regra.

### 3. `statement_timeout`

Consulta que exceda o limite é cancelada pelo PostgreSQL, liberando os locks:

```
-c statement_timeout=120000
```

### 4. `idle_in_transaction_session_timeout`

**A defesa decisiva para o incidente.** Transação aberta e ociosa é encerrada
pelo próprio servidor:

```
-c idle_in_transaction_session_timeout=300000
```

Mesmo que o processo cliente trave, o servidor não fica com lock preso.

### 5. Observabilidade

`medir_transacao()` registra em log operações acima do limiar, **antes** de
virarem incidente:

```python
with medir_transacao("reconciliacao"):
    ...
# log: {"message": "transacao longa", "operacao": "reconciliacao",
#        "duracao_ms": 45210, "limiar_ms": 30000}
```

A comparação é **inclusiva** (`>=`). Com `>`, uma operação de duração 0 nunca
alertava mesmo com limiar 0 — o teste de observabilidade revelou isso.

## Configuração

| Variável | Padrão | Papel |
|---|---|---|
| `FLEXCURTAIL_DB_STATEMENT_TIMEOUT_MS` | `120000` | Cancela consulta longa |
| `FLEXCURTAIL_DB_IDLE_IN_TRANSACTION_TIMEOUT_MS` | `300000` | Encerra transação ociosa |
| `FLEXCURTAIL_DB_TRANSACAO_LENTA_MS` | `30000` | Limiar de log |
| `FLEXCURTAIL_DB_POOL_SIZE` | `10` | Pool |
| `FLEXCURTAIL_DB_MAX_OVERFLOW` | `20` | Excedente |

Valores efetivos confirmados no servidor:

```
statement_timeout                    = 2min     (120000 ms)
idle_in_transaction_session_timeout  = 5min     (300000 ms)
```

> O PostgreSQL exibe esses valores em formato legível (`2min`), não em
> milissegundos. O teste converte a unidade — comparar texto com inteiro daria
> falso negativo.

## Concorrência da cadeia de auditoria

`app/persistence/audit_chain.py` serializa escritores com
`SELECT ... FOR UPDATE` em `audit_chain_state`. O lock vale até o
commit/rollback da transação.

### Verificação de que o lock realmente bloqueia

Duas sessões tentam `SELECT FOR UPDATE` na mesma linha. A segunda **espera** a
primeira liberar — confirmado: `p2` não concluiu antes de `p1` liberar.

### Verificação de que escritas concorrentes não colidem

4 threads com conexões independentes registraram eventos. Resultado:

```
sequencias obtidas: [16, 17, 18, 19]
erros: []
cabeca depois: 19
```

Sequências únicas, sem `UniqueViolation`, cabeça consistente. É concorrência
real de banco — threads com sessões próprias, não simulação.

### Bug de teste encontrado (e corrigido)

A primeira versão do teste usava ids fixos (`AUD-CONC-{i}`). Em reexecução,
colidiam com a PK `pk_audit_event` de execuções anteriores — o teste falhava
alegando problema de concorrência que **não existia**. Corrigido com `uuid4()`.

Lição registrada: um teste que não isola seu próprio estado acusa o código por
um defeito do teste.

## Testes — 11 casos

| Teste | O que prova |
|---|---|
| `test_excecao_faz_rollback_e_libera` | Exceção não deixa conexão presa |
| `test_sucesso_sem_commit_nao_persiste` | Fechar sem commit não deixa transação |
| `test_excecao_na_dependencia_nao_deixa_transacao` | Exceção na rota limpa |
| `test_statement_timeout_aplicado` | Servidor tem o timeout |
| `test_idle_in_transaction_timeout_aplicado` | Servidor tem o timeout |
| `test_consulta_lenta_e_cancelada` | `pg_sleep` é interrompido |
| `test_recuperacao_apos_cancelamento` | Sistema volta a operar |
| `test_eventos_concorrentes_preservam_sequencia` | 8 threads, sequências únicas |
| `test_cadeia_permanece_integra_apos_concorrencia` | Cadeia válida depois |
| `test_reconciliacao_concorrente_nao_duplica` | Sem violação de unicidade |
| `test_transacao_lenta_emite_log` | Log estruturado do alerta |

Nenhum usa `sleep` como prova de concorrência: a sincronização é por
`threading.Event`/`join` e a verificação é por estado do banco.

## Limitação declarada

Concorrência testada com **threads no mesmo processo**, conexões independentes.
Cenário **multi-processo/multi-host** não foi exercitado — exigiria infraestrutura
distribuída. O lock do PostgreSQL é o mesmo, mas a serialização entre processos
não foi empiricamente verificada neste ambiente.

## Verificação manual útil

```sql
-- transações presas
select pid, state, wait_event_type, now() - query_start as idade,
       left(query, 80)
from pg_stat_activity
where datname = current_database() and state = 'idle in transaction';

-- encerrar uma sessão específica
select pg_terminate_backend(<pid>);
```

Com os timeouts configurados, o cenário do incidente se resolve sozinho em no
máximo 5 minutos.
