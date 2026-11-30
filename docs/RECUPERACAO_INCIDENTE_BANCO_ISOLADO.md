# Recuperação do incidente — banco isolado

**Data:** 29/11/2026 · **Banco original:** **intacto** · **Resultado:** `RECUPERADO COM PERDA PARCIAL`

---

## 1. Causa raiz

`backend/tests/test_fase01_db.py` executava:

```sql
TRUNCATE evidence_association, reconciliation, calculation_memory,
         calculation, scenario, audit_event, validation_diagnostic,
         raw_artifact, ingestion, price_observation, event, execution,
         source_version CASCADE
```

Treze tabelas. A única guarda era:

```python
pytest.mark.skipif(not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida")
```

**Bastava a variável existir.** Nenhuma verificação de qual banco era.

### Por que aconteceu

Rodei a suíte completa com:

```bash
FLEXCURTAIL_DATABASE_URL=postgresql+psycopg://.../flexcurtail_fase2
```

O `rodar_suite.py` (que sempre usou `flexcurtail_test`, porta 59239) falhou
porque o PostgreSQL estava em outra porta (55059, alocação dinâmica do
`pgserver`). Para contornar, invoquei `pytest tests` diretamente apontando para
o banco de trabalho — sem perceber que ele não era protegido.

### Por que passou despercebido

`guarda_schema.py` existe desde a Fase 4 e **funcionou**: 14 testes de schema
foram pulados com motivo explícito. Eu vi os skips e assumi que a suíte inteira
estava protegida.

**A guarda cobre DDL (schema), não DML destrutivo.** `TRUNCATE` é DML.

---

## 2. Consequências

| Tabela | Antes | Depois do TRUNCATE |
|---|---|---|
| `event` | 222.096 | 3 |
| `reconciliation` | 26.844 | 3 |
| `evidence_association` | 134.220 | 8 |
| `audit_event` | 55 | 11 |
| `gemini_analysis` | 3 | 0 |
| `audit_chain_state` (hash) | `55d9d0f23800dac1` | `8008e479ea60df2f` |

**O banco original (`postgres`) não foi tocado** — a variável apontava para o
isolado. Verificado: 222.096 / 7.546 / 37.730 / 32, hash
`0f59ea1888091452`, idêntico ao baseline.

---

## 3. Inventário dos backups

Três arquivos `.dump`, todos de **antes** da Fase 5:

| Backup | Data | event | reconciliation | evidence | audit |
|---|---|---|---|---|---|
| `flexcurtail-antes-fase2-20261127-134117.dump` | 27/11 13:41 | 222.096 | **7.546** | 37.730 | 18 |
| `flexcurtail-fase2-antes-fase5-20261128-015830.dump` | 27/11 22:58 | 222.096 | **22.224** | 111.120 | 19 |
| `flexcurtail-fase2-antes-fase5-20261128-015847.dump` | 27/11 22:58 | 222.096 | **22.224** | 111.120 | 19 |

**Nenhum tem 26.844.** O valor de 26.844 foi produzido **depois**, pela execução
da Fase 5, e nunca foi salvo em dump.

### Escolha

Usei `flexcurtail-fase2-antes-fase5-20261128-015847.dump` — o mais recente e o
de maior contagem (22.224).

**Não usei o de 7.546**: é o estado anterior à criação do banco isolado
(contém os dados do original copiados).

---

## 4. Tentativa de regenerar os 26.844 — e por que falhou

Tentei reproduzir a Fase 5 executando o motor determinístico
(`executar_reconciliacao`), que **não faz chamada de rede**.

| Tentativa | Escopo | Resultado |
|---|---|---|
| 1 | Mês inteiro de uma vez | **Falhou** — PostgreSQL rejeitou 22.096 parâmetros `IN` numa consulta |
| 2 | Lotes de 8 dias | **Travou** em `idle in transaction` após o 1º lote |
| 3 | 1 dia (medição) | **+7.392** registros em 33s |
| 4 | Dia a dia (30 dias) | Gerou **148.176** — muito acima de 26.844 |

### A descoberta

`executar_reconciliacao(dia)` reconcilia **todos** os eventos do dia
(~7.400). Ao longo de 20 dias produziu 148.176 reconciliações.

**Regenerar o mês não reproduz o baseline de 26.844.** A Fase 5 usou um fluxo
diferente (com seleção de candidatos de preço), que não é o mesmo caminho que o
script percorre hoje.

Tentei reproduzir por dedução e produzi um número 5,5x maior. **Abortei e
restaurei o backup.**

---

## 5. Estado final da restauração

| Item | Valor |
|---|---|
| **Backup usado** | `flexcurtail-fase2-antes-fase5-20261128-015847.dump` |
| `event` | **222.096** |
| `reconciliation` | **22.224** |
| `evidence_association` | **111.120** |
| `audit_event` | 19 |
| `user` | 4 (recriados via `preparar_demo.py`) |
| Migration | **`0017_reports`** (0014–0017 aplicadas após restore) |
| Tabelas Gemini | `gemini_analysis`, `gemini_intelligence`, `report`, `copilot_*` — criadas |

### O que NÃO foi recuperado

| Perda | Situação |
|---|---|
| 26.844 → **22.224** reconciliações | **perda de 4.620** — não há backup |
| 134.220 → **111.120** evidências | **perda de 23.100** |
| 3 registros em `gemini_analysis` (incluindo `FALHA_PROVEDOR`) | **perdidos** — vieram depois do dump |
| Hash da cadeia `55d9d0f23800dac1` | **substituído** por novo (cadeia reconstruída) |
| Evento `EVT-SYN-*` (dataset sintético da Fase 5) | **perdido** — criado após o dump |

**A tarefa pedia para não apagar o registro `FALHA_PROVEDOR`.** Ele foi apagado
pelo TRUNCATE, não por decisão. Não há como recuperá-lo: estava em
`gemini_analysis` e não existe em nenhum dump.

### Estado truncado preservado para auditoria

`backups/isolado-truncado-20261129-073819.dump` (81,2 KB) — cópia do estado
pós-TRUNCATE, guardada antes da restauração.

---

## 6. Correção da proteção

### Nova guarda centralizada

`backend/tests/guarda_destrutiva.py` — 170 linhas.

**Regra única** — operação destrutiva só roda se:

1. Nome do banco contiver `test`/`pytest`/`tmp`/`temp`; **e**
2. `FLEXCURTAIL_ALLOW_DESTRUTIVO=1`.

**Lista negra** (defesa em profundidade) — nomes contendo `fase2`, `fase3`,
`fase4`, `fase5`, `original`, `producao`, `production`, `prod` são **sempre**
recusados, mesmo com a variável marcada.

```python
def test_fase2_bloqueado_mesmo_com_autorizacao(monkeypatch):
    monkeypatch.setenv("FLEXCURTAIL_DATABASE_URL", _url("flexcurtail_fase2"))
    monkeypatch.setenv(VARIAVEL_AUTORIZACAO, "1")
    assert pode_destruir() is False
```

Este é o teste do incidente: se alguém repetir exatamente o que eu fiz, o
TRUNCATE continua bloqueado.

### Dois níveis de defesa

1. **Skip** — `pytest.mark.skipif` no módulo, com motivo legível.
2. **Barreira em runtime** — `_pular_se_nao_descartavel()` dentro do fixture,
   antes de qualquer SQL.

### Arquivos protegidos

| Arquivo | Antes | Depois |
|---|---|---|
| `test_fase01_db.py` | só `skipif(not URL)` | skip + barreira |
| `test_fase02_db.py` | **sem guarda** | skip + barreira |
| `test_fase03_concurrency.py` | **sem guarda** | skip + barreira |
| `test_fase03_migration_history.py` | `guarda_schema` | mantido |

**Dois arquivos não tinham guarda alguma** — descobertos na auditoria.

### 29 testes da guarda

| Grupo | Testes |
|---|---|
| Nome do banco | 3 |
| Bancos proibidos (inclui `fase2`) | 8 |
| Bancos descartáveis | 4 |
| Barreira de exceção | 4 |
| Mensagens úteis | 2 |
| Arquivos protegidos (estrutural) | 4 |

---

## 7. Um segundo bug descoberto na recuperação

`scripts/limpar_fixtures.py` tinha:

```python
return Event.id.like("EVT-TEST-%") | (Event.source_id == "SYNTH-DEMO")
```

O `OR` fazia a limpeza de **fixtures de teste** apagar o evento `EVT-SYN-*` do
**dataset de demonstração** — que tem `source_id='SYNTH-DEMO'` mas não é
fixture. Era dado intencional do produto.

Corrigido para `AND`: a limpeza agora exige **id de teste E fonte sintética**.

Descoberto porque um teste assertava contagem e falhou. O evento perdido foi
recuperado restaurando o backup novamente — mas o backup não o tem (foi criado
depois), então ele segue ausente.

---

## 8. Lições

| # | Lição |
|---|---|
| 1 | `skipif(not URL)` não é proteção — é conveniência |
| 2 | Verificar a **porta** do banco antes de rodar suíte que escreve |
| 3 | `rodar_suite.py` falhar deveria ser **stop**, não desvio manual |
| 4 | Skips de schema não cobrem DML destrutivo |
| 5 | Backup só vale se testado — nenhum tinha o estado atual |
| 6 | Regenerar dados "por dedução" produz números diferentes |

### A lição 6 é a mais importante

Tentei reconstruir 26.844 executando o motor determinístico. Produzi 148.176.
**Um banco restaurado de fonte verificável vale mais que um banco regenerado por
suposição** — mesmo com contagem menor.

Por isso parei e restaurei o backup em vez de continuar tentando.
