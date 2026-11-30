# Fase 2 — Relatório consolidado dos testes de impacto

**Data:** 27/11/2026 · **Autorizado:** amostra de 3 dias (Fase C)

---

## Resumo executivo

A validação funcional foi **executada sobre eventos reais**, em **banco
isolado**, com o original preservado e verificado.

**Três resultados principais:**

1. **O motor funciona e é reprodutível.** 22.379 eventos avaliados, 17.610
   `ASSOCIATED`, zero duplicidades, cadeia de auditoria íntegra, idempotência
   comprovada.

2. **Existe um defeito real de leitura:** `GET /reconciliations/{id}` retorna
   **404 em 93,4%** das associações que existem no banco. Causa provada e
   localizada; **não corrigida**, conforme instrução.

3. **PLD não é compatível com os eventos atuais** — não por regra, mas por
   ausência de sobreposição temporal (eventos 2025, PLD 2026) e de
   granularidade (30 min × 60 min).

---

## Comando das fases

| Fase | Escopo | Estado |
|---|---|---|
| A — Preparação | conexão, backup, isolamento | **PASS** |
| B — Eventos individuais | 3 eventos | **PASS com 1 FAIL** |
| C — Escala | 3 dias (amostra) | **PASS na amostra** |
| D — Preços | CMO/PLD | **PASS** |
| E — Manual × automatizado | 1 caso | **PASS com 2 lacunas** |
| F — Reprodutibilidade | reexecução | **PASS com 1 atenção** |

---

## Fase A — Preparação

### Conexão identificada

`postgresql+psycopg://postgres:***@127.0.0.1:59239/postgres`
PostgreSQL 16.2, base `postgres`, usuário `postgres`.

### Dados confirmados

9 de 9 grandezas conferidas contra o inventário da Etapa 1:

| Grandeza | Esperado | Medido |
|---|---|---|
| `event` | 222.096 | **222.096** |
| ONS/REAL | 222.096 | **222.096** |
| CMO | 69.888 | **69.888** |
| PLD | 31.776 | **31.776** |
| `reconciliation` | 7.546 | **7.546** |
| `evidence_association` | 37.730 | **37.730** |
| `raw_artifact` | 3 | **3** |
| `audit_event` | 18 | **18** |
| `user` | 4 | **4** |

### Backup verificado

| Item | Valor |
|---|---|
| Arquivo | `backups/flexcurtail-antes-fase2-20261127-134117.dump` |
| Formato | custom (`pg_dump -Fc`, comprimido) |
| Tamanho | **13.886.449 bytes (13,24 MB)** |
| SHA-256 | `6CD4E7237B9122B83FDEDD31586452B500A7B2A6EAB4FA71E1C5B8D011390658` |
| Integridade | `pg_restore --list` → **137 linhas, 19 tabelas** |
| Hash conferido | **CONFERE** |

### Ambiente isolado

| Item | Valor |
|---|---|
| Banco | `flexcurtail_fase2` (mesmo cluster, isolado) |
| Criação | `CREATE DATABASE` + `pg_restore` do backup |
| Divergências vs original | **0 de 15 tabelas** |
| Hash da cadeia | **idêntico** (`ee10864bc72ffa8b…`) |

### Guarda de segurança

Todos os scripts de teste abortavam se `FLEXCURTAIL_DATABASE_URL` não contivesse
`flexcurtail_fase2`. Verificado em execução:

```python
if "flexcurtail_fase2" not in URL:
    print(f"ABORTADO: banco nao isolado. URL={URL}")
    sys.exit(2)
```

---

## Fase B — Eventos individuais

| Evento | Recuperação | Evidências | Veredito | Estado |
|---|---|---|---|---|
| `EVT-8c8c09eeb981420f9f33` | 200 | 0 (fora do escopo) | n/a | **PASS** |
| `EVT-7ef0f617de9d452b83b5` | 200 | 0 (fora do escopo) | n/a | **PASS** |
| `AS-30141fc038564d46` | **404** | 5 (no banco) | `ASSOCIATED` | **FAIL** |

### Correção de identificação

O inventário da Etapa 1 chamou `EVT-30141fc038564d46` de evento. **Estava
errado** — esse ID não existe em `event`. O correto é a associação
`AS-30141fc038564d46`, cujo evento é `EVT-636f24040f8649ea9ca1`.

### Defeito encontrado

`GET /api/v1/reconciliations/{id}` → **404** para IDs que existem.

Causa (`app/api/routers/operacao.py:180`): o handler busca o resumo numa lista
**paginada em 500**, ordenada por `inicio DESC`. O fallback também pagina 500.

Medido:

| Medida | Valor |
|---|---|
| Associações na execução | 7.546 |
| Retornadas na página | 500 |
| Posição do caso testado | **7.520** |
| Inacessíveis por ID | **7.046 (93,4%)** |

Verificado em 5 IDs aleatórios: **5 de 5 → 404**, embora todos existam.
Repositório e `session.get()` os encontram sem problema.

---

## Fase C — Reconciliação em escala

### Causa do escopo reduzido

`scripts/preparar_demo.py:51-57` reconcilia **1 dia**, mas ingere **30 dias**:

```python
de=datetime(ANO, MES, 1, tzinfo=UTC),   # 01/09
ate=datetime(ANO, MES, 2, tzinfo=UTC),  # 02/09  ← 1 dia
```

O limite `LIMITE_DIAS_RECONCILIACAO = 31` existe, mas só no endpoint HTTP — não
na função de aplicação. Como 30 ≤ 31, o mês completo **cabe em uma chamada**.

### Execução autorizada (3 dias)

| Medida | Valor |
|---|---|
| Escopo | 01/09 a 04/09/2025 |
| Execução | `REC-54f28c20265043fa` |
| Eventos avaliados | **22.379** |
| Tempo | **937,55 s** (15 min 38 s) |
| ms por evento | **41,894** |
| Eventos/segundo | **24** |

| Veredito | Quantidade |
|---|---|
| `ASSOCIATED` | **17.610** |
| `INSUFFICIENT_INFORMATION` | **4.769** |

### Integridade

| Verificação | Resultado |
|---|---|
| Pares duplicados | **0** |
| Eventos com >1 associação | **0** |
| 5 evidências por associação | **22.379/22.379** |
| `ASSOCIATED` com obrigatória `FAIL` | **0** |
| Elos quebrados | **0** |

### Projeção para o mês completo

A partir da taxa medida: 222.096 ÷ 24/s ≈ **2 h 34 min**. **Premissa aritmética
declarada**, não medição.

---

## Fase D — Compatibilidade de preços

| Teste | Resultado |
|---|---|
| Evento 2025 × CMO 2025 | **COMPATÍVEL** — match exato |
| Evento 2025 × PLD 2026 | **INCOMPATÍVEL** — sem sobreposição |
| Evento 2025 × PLD 2025 | **NOT TESTED** — não ingerido |
| Agregação/interpolação | **NÃO EXECUTADA** |

### Dados

| Série | Faixa | Granularidade |
|---|---|---|
| Eventos | set/2025 | 30 min |
| CMO | 2025 inteiro | 30 min |
| PLD | jan–nov/2026 | **60 min** |

Duas incompatibilidades independentes:

1. **Temporal:** eventos 2025, PLD 2026 — distância de ~4 meses.
2. **Granularidade:** 30 min × 60 min — exigiria agregação (decisão de negócio).

### Separação CMO/PLD verificada

| Verificação | Resultado |
|---|---|
| PLD sob fonte ONS | **0** |
| CMO sob fonte CCEE | **0** |
| PLD com duração ≠ 1 h | **0** |
| CMO com duração ≠ 0,5 h | **0** |

Nenhuma agregação ocorreu.

---

## Fase E — Comparação manual × automatizado

Caso: `EVT-566b5a9ef0f3457d8c6f` (378,865 MWh × 0,69 R$/MWh)

| Dimensão | Manual | Automatizado |
|---|---|---|
| Tempo | **5,07 s** | **23,15 ms** |
| Veredito | `ASSOCIATED` | `ASSOCIATED` |
| Confiança | `HIGH` | `HIGH` |
| 5 evidências | PASS | PASS |
| Divergências | — | **0** |

O manual varreu **66.043 linhas** em dois CSV para responder sobre **um** evento.

**Razão: 219×.** O cálculo em si leva 0,02 ms — o custo está em localizar o dado.

**Limitação:** usou o repositório, não o HTTP (bloqueado pelo defeito de 404).

---

## Fase F — Reprodutibilidade

| Verificação | Resultado |
|---|---|
| Reexecução A | 0 novas, 7.546 atualizadas |
| Reexecução B | 0 novas, 7.546 atualizadas |
| Contagens | `22.379` → `22.379` (inalterado) |
| Vereditos A == B | **sim** |
| Duplicidades | **0** |
| Cadeia | 21 eventos, **0** elos quebrados |
| `audit_event` == `last_sequencia` | 21 == 21 |

### Original intacto

10 de 10 grandezas conferidas: **INTACTO**.

O hash da cadeia original permanece `ee10864bc72ffa8b…`; o isolado avançou para
`d57d2eb501aa79a2…`.

### Ponto de atenção

A reexecução é **4,7× mais lenta por evento** que a execução inicial
(198 ms vs 42 ms). Não é falha de idempotência — o resultado está correto — mas é
custo de atualização. **Não diagnosticado.**

---

## Achados consolidados

| # | Achado | Severidade | Estado |
|---|---|---|---|
| 1 | `GET /reconciliations/{id}` → 404 em 93,4% | **Alta** | Documentado, não corrigido |
| 2 | `preparar_demo.py` reconcilia 1 dia de 30 | Média | Documentado, proposta pronta |
| 3 | PLD sem sobreposição temporal com eventos | Média | Comportamento correto |
| 4 | Granularidade PLD 60 min × evento 30 min | Média | Requer decisão de negócio |
| 5 | Reexecução 4,7× mais lenta | Baixa | Observado |
| 6 | `descricao_restricao` devolve código, não texto | Baixa | Documentado (Etapa 1) |
| 7 | Sem PLD 2025 ingerido | Baixa | Operação proposta |

---

## Classificação consolidada

| Fase | Classificação |
|---|---|
| A — Preparação | **PASS** |
| B — Eventos individuais | **PASS com 1 FAIL** |
| C — Escala (amostra) | **PASS** |
| D — Preços | **PASS** |
| E — Comparação | **PASS com 2 lacunas** |
| F — Reprodutibilidade | **PASS com 1 atenção** |

### O que foi comprovado por execução

- Reconciliação de eventos reais funciona e é determinística.
- Idempotência comprovada (0 duplicidades em reexecução).
- Cadeia de auditoria íntegra sob carga (21 eventos encadeados).
- CMO e PLD permanecem separados.
- Comparação manual e automatizada converge para o mesmo resultado.
- Banco original preservado (10 de 10 grandezas).

### O que NÃO foi executado

- Mês completo de 30 dias (2 h 34 min estimados).
- Ingestão de PLD 2025.
- Agregação de granularidade.
- Cálculo financeiro comparado.
- Caminho HTTP de associação individual.

---

# `PASS COM DEFEITOS REGISTRADOS`

O núcleo funciona. Os defeitos encontrados são de **leitura e cobertura**, não de
lógica de negócio — o motor produziu vereditos corretos em 22.379 avaliações.

---

## Próxima fase — aguardando autorização

Não avanço automaticamente, conforme instrução. Ordem sugerida:

| # | Ação | Requer |
|---|---|---|
| 1 | Corrigir o 404 (1 linha em `operacao.py:180`) | Autorização de código |
| 2 | Executar reconciliação do mês completo | ~2 h 34 min, banco isolado |
| 3 | Ingerir `pld_horario_2025` (35.040 registros) | Autorização de escrita |
| 4 | Decidir granularidade PLD × evento | **Decisão de negócio** |
| 5 | Investigar lentidão de reexecução | Autorização de código |

---

## Anexo — Artefatos da fase

| Item | Caminho |
|---|---|
| Backup verificado | `backups/flexcurtail-antes-fase2-20261127-134117.dump` |
| Hash do backup | `…dump.sha256` |
| Relatório Fase 2 | `docs/FASE_2_TESTES_INDIVIDUAIS.md` |
| Relatório Fase 3 | `docs/FASE_3_RECONCILIACAO_ESCALA.md` |
| Relatório Fase 4 | `docs/FASE_4_COMPATIBILIDADE_PRECOS.md` |
| Relatório Fase 5 | `docs/FASE_5_COMPARACAO_OPERACIONAL.md` |
| Relatório Fase 6 | `docs/FASE_6_REPRODUTIBILIDADE.md` |
| Banco isolado | `flexcurtail_fase2` (cluster 59239) |

O banco isolado **não foi removido** — permite inspeção e serve de base para a
próxima fase. Pode ser descartado a qualquer momento com `DROP DATABASE
flexcurtail_fase2`, já que o original está íntegro e há backup.
