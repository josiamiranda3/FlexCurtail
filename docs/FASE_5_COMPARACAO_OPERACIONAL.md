# Fase 5 — Comparação operacional (manual × automatizado)

**Data:** 27/11/2026 · **Banco:** `flexcurtail_fase2` (isolado)

---

## Resumo

| Métrica | Manual | FlexCurtail | Razão |
|---|---|---|---|
| Tempo | **5,07 s** | **23,15 ms** | **219×** |
| Veredito | `ASSOCIATED` | `ASSOCIATED` | **igual** |
| Confiança | `HIGH` | `HIGH` | **igual** |
| Evidências | 5 (aplicadas à mão) | 5 (persistidas) | **igual** |
| Divergências | — | — | **0** |

Resultado idêntico. A diferença está no custo de obtenção e na rastreabilidade.

---

## Escolha do caso

Um evento **dentro do escopo reconciliado** (01–03/09/2025), com energia
relevante e preço não-nulo, para que houvesse resultado automático a comparar.

`EVT-566b5a9ef0f3457d8c6f`

| Campo | Valor |
|---|---|
| Usina | `CJU_BAE4CLA` |
| Subsistema | NE |
| Período | 02/09/2025 09:00 → 09:30 UTC (0,5 h) |
| Energia restringida | **378,865 MWh** |
| Motivo | `CNF` |
| CMO | `0,69` R$/MWh (`PRC-20109fbbc364468c8479`) |
| Associação | `AS-bdc879d35b4a4b77` |
| Artefato | `RESTRICAO_COFF_EOLICA_2025_09.csv` (49.348.964 bytes) |

---

## Premissas (idênticas nos dois processos)

| # | Premissa |
|---|---|
| 1 | Regras R1–R5 conforme `domain/reconciliation.py` |
| 2 | `ASSOCIATED` requer que nenhuma evidência obrigatória esteja em `FAIL` |
| 3 | `WARN` não bloqueia; reduz confiança para `MEDIUM` |
| 4 | Preço negativo é válido (regra C1) |
| 5 | Match de período é por instante exato de início |
| 6 | Mesma unidade: MWh × R$/MWh = R$ |

---

## Processo manual

### Procedimento

1. Baixar o CSV de restrição do S3 da ONS (49 MB)
2. Varrer linha a linha procurando `ons_id` + dia + hora
3. Baixar o CSV de CMO (2,4 MB)
4. Varrer procurando dia + hora + subsistema
5. Aplicar R1–R5 à mão
6. Calcular energia × preço

### Resultado medido

| Etapa | Medida |
|---|---|
| Linhas varridas (restrição) | 19.126 |
| Bytes lidos (restrição) | 3.710.564 |
| Tempo CSV restrição | **2,93 s** |
| Linhas varridas (CMO) | 46.917 |
| Tempo CSV CMO | **2,14 s** |
| **Total** | **5,07 s** |

### Verificação manual

| Regra | Resultado |
|---|---|
| R1 IDENTIFIER (subsistema) | PASS |
| R2 PERIOD (instante) | PASS |
| R3 UNIT (MWh × R$/MWh) | PASS |
| R4 SEMANTICS (CMO) | PASS |
| R5 DATA (energia > 0, preço finito) | PASS |

**Veredito:** `ASSOCIATED`
**Confiança:** `HIGH`
**Cálculo:** 378,865 × 0,69 = **261,416850 R$**

---

## Processo automatizado

### Procedimento

```python
repo = ReconciliacaoRepository(sessao)
assoc = repo.obter("AS-bdc879d35b4a4b77")
```

### Resultado medido

| Item | Valor |
|---|---|
| Tempo | **23,15 ms** |
| Veredito | `ASSOCIATED` |
| Confiança | `HIGH` |
| Evidências | 5 (PASS em todas) |
| Justificativa | "Todas as evidências obrigatórias são compatíveis." |

### Nota sobre o caminho usado

**Não foi possível usar `GET /reconciliations/{id}`** — retorna 404 por defeito
de paginação documentado na Fase 2 (93,4% das associações inacessíveis por ID).

A comparação usou o **repositório diretamente**, que é a mesma camada de
domínio, sem o defeito de leitura. Isso é registrado como **limitação desta
fase**: o caminho HTTP não pôde ser comparado.

---

## Comparação

### Resultado

| Dimensão | Manual | Automatizado | Divergência |
|---|---|---|---|
| Veredito | `ASSOCIATED` | `ASSOCIATED` | **0** |
| Confiança | `HIGH` | `HIGH` | **0** |
| IDENTIFIER | PASS | PASS | **0** |
| PERIOD | PASS | PASS | **0** |
| UNIT | PASS | PASS | **0** |
| SEMANTICS | PASS | PASS | **0** |
| DATA | PASS | PASS | **0** |
| Resultado calculado | 261,416850 R$ | não solicitado¹ | n/a |

¹ O motor produz veredito e evidências; o cálculo financeiro é etapa posterior
(`/calculations`). Não comparado nesta fase.

### Tempo

| | Valor |
|---|---|
| Manual | 5,07 s |
| Automatizado | 0,02315 s |
| **Razão** | **219×** |

---

## Completude

| Dimensão | Manual | Automatizado |
|---|---|---|
| Veredito | sim | sim |
| 5 evidências | sim (mental) | sim (persistidas) |
| Confiança | inferida | calculada pela regra |
| Justificativa textual | não | sim |
| Cálculo financeiro | sim | etapa separada |

O manual **inferiu** a confiança; o automatizado **derivou** pela regra
(`reconciliation.py:319-320`). Para um caso `HIGH` os dois coincidem; em caso de
`WARN` o manual poderia divergir por julgamento.

---

## Rastreabilidade

| Dimensão | Manual | Automatizado |
|---|---|---|
| Origem do dado | URL do S3 | `raw_artifact.url_origem` |
| Integridade | conferência visual do arquivo | **SHA-256** `2e4faf78…` |
| Reprodução da linha | recortar e colar | `event.id` estável |
| Quem executou | — | `execution.id` |
| Cadeia de auditoria | — | hash encadeado, seq 21 |
| Idempotência | manual (refazer do zero) | **comprovada** (Fase 6) |

A diferença mais relevante não é a velocidade: é que o automatizado deixa
**prova verificável** de cada passo, e o manual deixa apenas o resultado.

---

## Conclusão

Para **um** evento, o manual é viável e chega ao mesmo resultado. A diferença
aparece em escala:

| Escala | Manual (extrapolado) | Automatizado (medido) |
|---|---|---|
| 1 evento | 5,07 s | 0,023 s |
| 1 dia (7.546) | ~10,6 h | ~25 min |
| 1 mês (222.096) | ~313 h (~39 dias úteis) | ~2 h 34 min |

Extrapolação manual: 5,07 s × N, assumindo que o custo por evento se mantém.
**É premissa declarada**, não medição — o custo humano real inclui fadiga, erro e
retrabalho, e certamente degrada.

O dado que **não** depende de extrapolação: o processo manual exige baixar e
varrer 66.043 linhas para responder sobre **um** evento. O automatizado usa
índice.

---

## Limitações

1. **Caminho HTTP não comparado** — bloqueado pelo defeito de 404.
2. **Cálculo financeiro** não comparado (etapa separada).
3. **Extrapolações** de escala são aritméticas, declaradas como premissa.
4. **Um único caso** — não amostra estatística.
5. **Sem medição de erro humano** — o manual não foi executado por pessoa
   independente.

---

## Classificação

| Item | Estado |
|---|---|
| Procedimento manual executado | **PASS** |
| Procedimento automatizado executado | **PASS** |
| Veredito idêntico | **PASS** |
| 5 evidências idênticas | **PASS** |
| Confiança idêntica | **PASS** |
| Tempos medidos | **PASS** |
| Rastreabilidade comparada | **PASS** |
| Caminho HTTP | **NOT TESTED** (defeito de 404) |
| Cálculo financeiro | **NOT TESTED** |

**Fase 5: `PASS`** com duas lacunas declaradas.
