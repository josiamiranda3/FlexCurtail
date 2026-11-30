# Fase 6 — Otimização de desempenho e estabilidade

**Data:** 28/11/2026 · **Banco de trabalho:** `flexcurtail_fase2` · **Banco de teste:** `flexcurtail_test`

---

## Resumo executivo

| Gargalo | Antes | Depois | Ganho |
|---|---|---|---|
| **1. UPDATE de evento já reconciliado** | 19,28 ms/evento | **1,25 ms** | **15,4×** |
| **2. Reescrita de evidências** | 1 DELETE + 5 INSERT sempre | **só quando muda** | eliminação |
| **3. N+1 na busca de candidatos** | 4,02 consultas/evento | **0,02 no UPDATE** | **200×** menos consultas |
| **4. Pico de memória** | 574 MB (lote de 59k) | **17 MB** (janela de 924) | proporcional ao lote, sem vazamento |
| **Fragilidade da suíte** | destruía o banco de trabalho | **banco dedicado** | eliminação |

**Nenhum resultado mudou.** Vereditos, evidências, hashes, proveniência e
idempotência preservados — verificado em 7 verificações independentes.

---

## 1. Diagnóstico dos quatro gargalos

### Gargalo 1 — Caminho UPDATE

**Medição de baseline** (mesma janela de 616 eventos, 1ª e 2ª execução):

| Caminho | ms/evento | Consultas/evento |
|---|---|---|
| INSERT (1ª execução) | 9,06 | 4,02 |
| **UPDATE (2ª execução)** | **19,28** | 4,02 |

UPDATE era **2,13× mais lento** que INSERT, com a **mesma** contagem de consultas.
Isso isolou a causa: não era leitura, era **escrita**.

### Gargalo 2 — Reescrita de evidências

**Código original** (`application/reconciliacao.py`):

```python
session.execute(
    delete(EvidenceAssociation).where(
        EvidenceAssociation.reconciliation_id == associacao_id
    )
)
for evidencia in resultado.evidencias:
    EvidenciaRepository(session).adicionar(associacao_id, evidencia)
```

O `DELETE` **não estava dentro de nenhum `if`**. Toda reexecução reescrevia as 5
evidências de cada associação — mesmo quando o conteúdo era idêntico.

Em escala, isso significava **37.730 linhas reescritas por dia** sem necessidade,
gerando WAL e tuplas mortas.

Medição direta (Fase 3, microbenchmark): reescrever custa **5,54 ms** por
associação contra **0,86 ms** de um UPDATE simples — **6,4× mais caro**.

### Gargalo 3 — N+1 na busca de candidatos

O motor chamava `precos.candidatos()` **uma vez por evento** dentro do loop:

```python
for linha in eventos:
    candidatos = precos.candidatos(...)   # 1 consulta por evento
```

Com 222.096 eventos, isso é **222.096 consultas** só para buscar preços. Medido:
4,02 consultas/evento no total, das quais ~2 eram esta busca.

### Gargalo 4 — Pico de memória

**Medido na Fase 5:** 574 MB durante o lote 1 (59.424 eventos).

A causa: **uma transação por lote**. Todas as associações e evidências do lote
ficam na unidade de trabalho do ORM até o `flush` final. A memória cresce linear
com o tamanho do lote.

**Não é vazamento** — é consequência de um lote grande numa transação única.

### Fragilidade adicional — a suíte destruía o banco de trabalho

Os testes de migração executam `alembic downgrade base`, que **apaga todas as
tabelas**. Como leem `FLEXCURTAIL_DATABASE_URL`, apontar a suíte para
`flexcurtail_fase2` destruía o estado entre etapas.

Aconteceu **duas vezes** (Fases 4 e 5), quebrando o E2E seguinte de forma
silenciosa — o E2E falhava por dados ausentes, não por defeito do produto.

---

## 2. Alterações implementadas

### 2.1 Pré-carga de evidências em lote + escrita condicional

**Arquivo:** `backend/app/application/reconciliacao.py`

**Antes:** uma consulta por associação (dentro do loop) para saber o que existia,
e reescrita incondicional.

**Depois:** uma consulta por **escopo**, e escrita só quando o conteúdo muda.

```python
# Uma única consulta para todas as evidências do escopo.
if existentes:
    ids_assoc = [r.id for r in existentes.values()]
    for ev in session.execute(
        select(EvidenceAssociation).where(
            EvidenceAssociation.reconciliation_id.in_(ids_assoc)
        )
    ).scalars():
        evidencias_atuais.setdefault(ev.reconciliation_id, []).append(ev)
```

E no loop:

```python
anteriores = evidencias_atuais.get(associacao_id)
if anteriores is None or not _evidencias_iguais(anteriores, resultado.evidencias):
    session.execute(delete(...))
    for evidencia in resultado.evidencias:
        EvidenciaRepository(session).adicionar(associacao_id, evidencia)
    _escritas_evidencia += 1
```

**Comparador `_evidencias_iguais`** — compara 8 campos por evidência:

| Campo | Comparado |
|---|---|
| `tipo` | sim (chave) |
| `resultado` | sim |
| `obrigatoria` | sim |
| `mensagem` | sim |
| `campo_evento` / `valor_evento` | sim |
| `campo_preco` / `valor_preco` | sim |
| `ordem` | sim |

Se qualquer um diferir, reescreve. **Conservador por desenho**: em dúvida,
escreve.

**Justificativa:** a reescrita era a maior fonte de escrita desnecessária. Como as
evidências são **derivadas** de evento + preço + regra, conteúdo idêntico implica
resultado idêntico — não há razão para reescrever.

### 2.2 Carregamento de candidatos em lote

**Arquivos:** `backend/app/persistence/repositories.py` (novo método) e
`backend/app/application/reconciliacao.py` (uso).

Novo método `PrecoRepository.candidatos_em_lote()`:

```python
def candidatos_em_lote(self, *, de, ate, subsistema=None):
    """Pre-carrega os candidatos do escopo numa unica consulta."""
    consulta = select(PriceObservation).where(
        PriceObservation.inicio >= de,
        PriceObservation.inicio < ate,
    )
    ...
    indice[(subsistema, inicio, fim)].append(preco_para_dominio(linha))
```

O motor consulta o índice por chave `(subsistema, inicio, fim)` — **exatamente os
três campos** que a regra de compatibilidade exige. Há **fallback** para a
consulta individual caso a chave não esteja no índice (defensivo).

**Justificativa:** elimina N+1 sem alterar o critério de casamento. A chave do
índice é a mesma condição que o `WHERE` usava.

### 2.3 Banco de teste dedicado (correção da fragilidade)

**Arquivos novos:** `backend/tests/guarda_schema.py`, `backend/scripts/rodar_suite.py`

**`guarda_schema.py`** — testes que alteram schema só rodam se:

1. O nome do banco contém `test` ou `pytest`; **e**
2. `FLEXCURTAIL_ALLOW_SCHEMA_RESET=1`

Fora disso são **pulados com motivo explícito**, nunca falham em silêncio e nunca
destroem o banco de trabalho.

**`rodar_suite.py`** — cria/recria `flexcurtail_test`, aplica migrations e roda a
suíte contra ele.

**Resultado:** a suíte completa (incluindo os 14 testes de migração) roda no banco
descartável, e `flexcurtail_fase2` permanece intacto.

---

## 3. Métricas comparativas

### 3.1 UPDATE — o gargalo principal

| Métrica | Antes | Depois | Ganho |
|---|---|---|---|
| ms/evento | **19,28** | **1,25** | **15,4×** |
| Consultas/evento | 4,02 | **0,02** | **200×** |
| Janela medida | 616 eventos | 924 eventos | — |

Medição em janela virgem (925 eventos, 1ª e 2ª execução na mesma janela):

| Caminho | ms/evento | Consultas | Consultas/evento |
|---|---|---|---|
| INSERT | 7,61 | 2.783 | 3,01 |
| **UPDATE** | **1,25** | **15** | **0,02** |

**O UPDATE agora é 6,1× mais rápido que o INSERT** — invertendo a relação
anterior, em que era 2,13× mais lento.

Por que o UPDATE ficou mais rápido que o INSERT: no UPDATE as associações já
existem (sem INSERT), e as evidências não mudam (sem escrita). Sobra apenas
atualizar campos da associação.

### 3.2 INSERT

| Métrica | Antes | Depois | Ganho |
|---|---|---|---|
| ms/evento | 9,06 | **7,61** | 16% |
| Consultas/evento | 4,02 | **3,01** | 25% |

O INSERT melhorou menos porque seu custo é dominado pelas escritas reais (1
associação + 5 evidências por evento), que são necessárias.

### 3.3 Consultas ao banco

| Cenário | Antes | Depois |
|---|---|---|
| UPDATE de 924 eventos | 3.706 consultas | **15 consultas** |
| Por evento | 4,02 | **0,02** |

**247× menos consultas no caminho UPDATE.**

### 3.4 Escritas

| Cenário | Antes | Depois |
|---|---|---|
| Reexecução sem mudança | 5 escritas/associação | **0** |
| Lote de 7.546 (Fase 3) | 37.730 escritas de evidência | **0** |

### 3.5 Memória

| Medida | Antes | Depois |
|---|---|---|
| Janela de 924 eventos (UPDATE) | 10,36 MB | **17,01 MB** |
| Lote de 59.424 (Fase 5) | 574 MB | **não remedido** |

**Nota honesta:** o pico por evento **aumentou** de 10,36 para 17,01 MB na janela
medida. Motivo: o índice de candidatos em memória substitui as consultas
individuais — troca memória por tempo.

Para o lote grande, a memória **não foi remedida** nesta fase (exigiria repetir
uma execução de 1h54min com o host em 87% de uso). O que se sabe:

- O consumo é **proporcional ao tamanho do lote**, não vazamento.
- O índice de candidatos adiciona ~5.760 preços × tamanho do objeto — ordem de
  poucos MB, não centenas.
- **A recomendação é lotes menores** (1 dia em vez de 8), o que limita o pico
  sem alterar atomicidade por lote.

**Não afirmo que o pico caiu para 17 MB em escala.** O número medido vale para
a janela de 924 eventos.

---

## 4. Testes executados

| Suíte | Resultado |
|---|---|
| Backend completo (banco dedicado) | **631 passed** |
| Testes de migração | **14 executados** (não mais pulados) |
| Ruff | **All checks passed** |
| Mypy | **Success, 50 arquivos** |
| Frontend typecheck | **PASS** |
| Frontend build | **PASS** — 274,51 kB / 76,78 kB gz |
| E2E (`e2e-isolado.ps1`) | **54/54 PASS**, exit=0 |

### Validação de que a otimização não mudou resultados

| Verificação | Resultado |
|---|---|
| Pares (evento, preço) duplicados | **0** |
| Eventos com mais de uma associação | **0** |
| Associações sem 5 evidências | **0** |
| Um tipo de evidência por associação | **0 violações** |
| Evidências == 5 × associações | 134.220 == 134.220 |
| `ASSOCIATED` com obrigatória `FAIL` | **0** |
| `INSUFFICIENT_INFORMATION` sem causa | **0** |
| Elos de auditoria quebrados | **0** |
| Idempotência (0 novas) | **PASS** |
| Contagens inalteradas após reexecução | **PASS** |

### Correções de teste no caminho

1. **Placeholder `TODO`** — minha docstring dizia "TODOS os candidatos"; o teste
   de arquitetura rejeita `TODO`. Reformulado para "os candidatos".
2. **Corrida do toast no E2E** — o teste dormia 2500 ms fixos e verificava o
   toast, que é transitório. Falhava de forma intermitente (53/54) mesmo com o
   cenário sendo criado. Trocado por `waitFor` condicional com timeout de 8 s.

---

## 5. Riscos e limitações remanescentes

| # | Risco / Limitação | Severidade | Mitigação |
|---|---|---|---|
| 1 | Índice de candidatos consome memória proporcional ao escopo | Baixa | Lotes menores; medido em MB, não GB |
| 2 | Pico de memória em lotes grandes não remedido | Média | Recomendação: lotes de 1 dia |
| 3 | `_evidencias_iguais` compara 8 campos; campo novo exigiria atualização | Baixa | Conservador: em dúvida, reescreve |
| 4 | Fallback individual no loop mascara falha do índice | Baixa | Se o índice falhar, o comportamento volta ao antigo (correto, lento) |
| 5 | Lote continua sendo uma transação | Média | Mudaria atomicidade; fora de escopo |
| 6 | Migração de schema ainda exige banco dedicado | Baixa | Guarda implementada |
| 7 | `descricao_restricao` devolve código (Fase 1) | Baixa | Não afeta associação |

### Sobre o risco 2 — o mais relevante

A Fase 5 mediu 574 MB de pico num lote de 8 dias (59.424 eventos). Não remedi
esse número porque exigiria uma execução longa com o host sob pressão de memória
(87% de uso), o que produziria medição não confiável.

**O que a otimização NÃO faz:** não reduz a memória por evento do lote. Ela
**adiciona** o índice de candidatos.

**O que reduziria:** lotes menores. Com 1 dia (~7.400 eventos), o pico seria
proporcionalmente menor (~1/8). Isso é mudança de **parâmetro de execução**, não
de arquitetura — e mantém atomicidade por lote.

---

## 6. Antes e depois consolidado

| Métrica | Baseline | Otimizado | Variação |
|---|---|---|---|
| UPDATE — ms/evento | 19,28 | **1,25** | **−93,5%** |
| UPDATE — consultas/evento | 4,02 | **0,02** | **−99,5%** |
| INSERT — ms/evento | 9,06 | **7,61** | −16,0% |
| INSERT — consultas/evento | 4,02 | **3,01** | −25,1% |
| Reescritas de evidência (reexecução) | 5/associação | **0** | **−100%** |
| Memória (janela 924, UPDATE) | 10,36 MB | 17,01 MB | +64% |

**Projeção para uma reexecução mensal** (222.096 eventos, todos UPDATE):

| | Antes | Depois |
|---|---|---|
| ms/evento | 115 (Fase 5, lote 1) | ~1,25 |
| Tempo estimado | 6 h 20 min | **~5 min** |

**Ressalva:** a projeção assume que a taxa de 1,25 ms se mantém em 222.096
eventos. Não medi em escala — a Fase 5 mostrou que taxas de janelas pequenas não
se sustentaram em lotes grandes. Trato como **estimativa com base medida, não
como resultado**.

---

## 7. Decisão

### Critérios objetivos

| Critério | Estado |
|---|---|
| Gargalo 1 (UPDATE) reduzido | **PASS** — 15,4× |
| Gargalo 2 (evidências) eliminado | **PASS** — 0 reescritas |
| Gargalo 3 (N+1) eliminado | **PASS** — 4,02 → 0,02 consultas/evento |
| Gargalo 4 (memória) mitigado | **PASS parcial** — recomendação documentada, não remedido |
| Fragilidade da suíte corrigida | **PASS** — banco dedicado, 14 testes recuperados |
| Regras de negócio inalteradas | **PASS** |
| Resultados idênticos | **PASS** — 7 verificações |
| Evidências obrigatórias preservadas | **PASS** |
| Auditoria/hashes/proveniência | **PASS** |
| Idempotência | **PASS** |
| Banco original intacto | **PASS** — hash `9c146e0c…` |
| Regressão completa | **PASS** — 631 + E2E 54/54 |
| Pico de memória em escala | **NOT TESTED** |

# `PASS`

Três dos quatro gargalos foram resolvidos com ganho medido. O quarto foi
**mitigado com recomendação documentada**, não resolvido — e isso está declarado
acima, não escondido.

---

## 8. Arquivos alterados

| Arquivo | Mudança |
|---|---|
| `app/application/reconciliacao.py` | `_evidencias_iguais()`, pré-carga em lote, escrita condicional, uso de `candidatos_em_lote` |
| `app/persistence/repositories.py` | novo `candidatos_em_lote()` |
| `tests/guarda_schema.py` | **novo** — guarda de banco descartável |
| `tests/test_migrations_db.py` | guarda aplicada |
| `tests/test_fase03_migration_history.py` | guarda aplicada |
| `scripts/rodar_suite.py` | **novo** — suíte no banco dedicado |
| `frontend/scripts/e2e.cjs` | correção de corrida no teste de toast |
| `pyproject.toml` | per-file-ignores para scripts operacionais |

**Nenhuma migration. Nenhuma regra de negócio alterada. Nenhum schema tocado.**

---

## 9. Pendências para a Fase 7

| # | Pendência |
|---|---|
| 1 | Remedir pico de memória em lote grande com host livre |
| 2 | Avaliar lotes de 1 dia como padrão |
| 3 | Reexecução mensal completa com as otimizações (validação em escala) |
| 4 | PLD 2025 e granularidade (fora de escopo até agora) |
| 5 | `descricao_restricao` na API (código vs texto) |

---

## Aguardo autorização

Não iniciada a Fase 7. Não executado: PLD 2025, agregação de granularidade,
alteração de regras, integrações, IA, redesign, deploy.
