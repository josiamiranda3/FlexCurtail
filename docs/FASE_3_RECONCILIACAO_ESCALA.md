# Fase 3 — Reconciliação em escala

**Data:** 27/11/2026 · **Banco:** `flexcurtail_fase2` (isolado)

---

## Resumo

**Executado em amostra autorizada de 3 dias** (01–03/09/2025), não no mês
completo.

| Medida | Valor |
|---|---|
| Eventos avaliados | **22.379** |
| Tempo total | **937,55 s** (15 min 38 s) |
| Eventos por segundo | **24** |
| ms por evento | **41,894** |
| Associações novas | **14.833** |
| Associações atualizadas | 7.546 |
| Duplicidades | **0** |
| Elos de auditoria quebrados | **0** |

Projeção para o mês completo, **a partir da taxa medida**: 222.096 eventos ÷ 24/s
≈ **9.254 s ≈ 2 h 34 min**.

A reconciliação **funciona em escala**; o que a limita é o parâmetro do script,
não a capacidade do motor.

---

## Fase C.1–C.4 — Inspeção de `preparar_demo.py`

### A chamada

`scripts/preparar_demo.py:51-57`:

```python
print("3/3 reconciliacao ...", flush=True)
with sessao() as s:
    r = executar_reconciliacao(
        s,
        de=datetime(ANO, MES, 1, tzinfo=UTC),   # 2025-09-01 00:00
        ate=datetime(ANO, MES, 2, tzinfo=UTC),  # 2025-09-02 00:00
    )
```

### A causa

`ANO=2025`, `MES=9` (linhas 30-31). Portanto:

- `de` = 2025-09-01 00:00
- `ate` = 2025-09-02 00:00

A janela cobre **1 dia**, enquanto a ingestão dos eventos (linha 47,
`ingerir_eventos(s, ano=ANO, mes=MES)`) cobre **o mês inteiro**.

O descompasso é interno ao script: ingere 30 dias, reconcilia 1.

### Verificação da semântica de `ate`

Medido diretamente no banco:

| Expressão | Eventos |
|---|---|
| `inicio >= 01/09 00:00 AND inicio <= 30/09 23:59` | 222.096 |
| `inicio >= 01/09 00:00 AND inicio <= 01/10 00:00` | 222.096 |
| Total na base | 222.096 |

**Conclusão:** `ate=datetime(2025,10,1)` captura o mês inteiro. Não há evento
exatamente em 01/10 00:00 para criar ambiguidade de borda neste dataset.

### Limite máximo de execução

`app/api/routers/operacao.py:50`:

```python
LIMITE_DIAS_RECONCILIACAO = 31
```

Aplicado **apenas** no endpoint `POST /reconciliations/run` (linha 219), não na
função de aplicação `executar_reconciliacao`. Por isso o script pôde chamar
direto com qualquer janela.

**Consequência para a próxima etapa:** 30 dias ≤ 31, portanto o mês completo
cabe em **uma única chamada** — tanto no script quanto pela API.

---

## Fase C.5–C.6 — Execução autorizada (3 dias)

### Escopo

| Item | Valor |
|---|---|
| `de` | 2025-09-01 00:00 UTC |
| `ate` | 2025-09-04 00:00 UTC |
| Banco | `flexcurtail_fase2` (isolado) |
| Execução | `REC-54f28c20265043fa` |
| Estado | `COMPLETED` |

### Resultado medido

| Medida | Valor |
|---|---|
| `eventosAvaliados` | 22.379 |
| `associacoesPersistidas` | 14.833 |
| `associacoesAtualizadas` | 7.546 |
| `duracaoMs` (registrado) | 937.399 |
| Tempo de parede (medido) | 937,55 s |

### Vereditos

| Veredito | Quantidade |
|---|---|
| `ASSOCIATED` | **17.610** |
| `INSUFFICIENT_INFORMATION` | **4.769** |
| `NO_MATCH` | 0 |
| `INCOMPATIBLE` | 0 |
| `SYNTHETIC` | 0 |

### Distribuição por dia

| Dia | ASSOCIATED | INSUFFICIENT_INFORMATION |
|---|---|---|
| 01/09 | 5.520 | 1.872 |
| 02/09 | 6.024 | 1.368 |
| 03/09 | 5.952 | 1.488 |
| 04/09 (borda, 00:00) | 114 | 41 |

> A linha de 04/09 aparece porque `ate=04/09 00:00` é **inclusivo** na
> comparação `Event.inicio <= ate`: os eventos de 04/09 00:00 exatos entram.
> Comportamento consistente com a semântica verificada em C.4.

### Contagens antes/depois

| Tabela | Antes | Depois | Delta |
|---|---|---|---|
| `reconciliation` | 7.546 | 22.379 | **+14.833** |
| `evidence_association` | 37.730 | 111.895 | **+74.165** |
| `audit_event` | 18 | 19 | +1 |
| `audit_chain_state.last_sequencia` | 18 | 19 | +1 |

`74.165 = 14.833 × 5` — exatamente 5 evidências por nova associação. Nenhuma
evidência órfã.

---

## Fase C.7 — Integridade

| Verificação | Medida | Resultado |
|---|---|---|
| Pares (evento, preço) duplicados | **0** | PASS |
| Eventos com mais de uma associação | **0** | PASS |
| Associações com exatamente 5 evidências | **22.379 de 22.379** | PASS |
| `ASSOCIATED` com evidência obrigatória em `FAIL` | **0** | PASS |
| `INSUFFICIENT_INFORMATION` sem `FAIL`/`WARN` | **0** | PASS |
| Elos de auditoria quebrados | **0** | PASS |
| `audit_event` == `last_sequencia` | 19 == 19 | PASS |

### Verificação de coerência lógica

Duas invariantes testadas diretamente:

1. **`ASSOCIATED` exige todas as obrigatórias satisfeitas.** Nenhuma associação
   `ASSOCIATED` tem evidência obrigatória em `FAIL`. Confirmado: 0 violações.

2. **`INSUFFICIENT_INFORMATION` exige causa.** Nenhuma associação desse veredito
   está sem `FAIL` ou `WARN`. Confirmado: 0 violações.

### Distribuição de evidências

| Tipo | Resultado | Quantidade |
|---|---|---|
| IDENTIFIER | PASS | 22.379 |
| PERIOD | PASS | 22.379 |
| UNIT | PASS | 22.379 |
| SEMANTICS | PASS | 22.379 |
| DATA | PASS | 17.496 |
| DATA | WARN | 114 |
| DATA | **FAIL** | **4.769** |

**Nota sobre os 114 `WARN`:** são preços **negativos** (`-1,01 R$/MWh`). A regra
C1 do domínio determina que preço negativo é válido — o `WARN` sinaliza atenção,
não bloqueio. A confiança cai para `MEDIUM`, como projetado em
`reconciliation.py:319-320`.

Isso **não viola** a regra de "5 evidências PASS": a documentação diz que
`ASSOCIATED` exige que nenhuma obrigatória esteja em `FAIL`. `WARN` não bloqueia
por definição. Verificado no código:

```python
# reconciliation.py:18
- Nunca produzir ASSOCIATED com qualquer evidencia obrigatoria em FAIL.
```

---

## Desempenho medido

| Métrica | Valor |
|---|---|
| Tempo total (3 dias) | 937,55 s |
| Eventos | 22.379 |
| **ms por evento** | **41,894** |
| **Eventos por segundo** | **24** |

### Projeção para o mês completo

Cálculo a partir da taxa medida, **sem extrapolar por suposição**:

```
222.096 eventos ÷ 24 eventos/s = 9.254 s = 2 h 34 min
```

### Observação sobre o desempenho

41,9 ms por evento é lento para uma operação em lote. O gargalo provável é uma
consulta por evento (N+1), não processamento. **Não investigado nesta fase** —
é observação, não diagnóstico.

Para o volume atual (222 mil) isso é aceitável em execução noturna. Para
crescimento, seria o primeiro ponto a otimizar.

---

## Limitações

1. **Não executado o mês completo.** Amostra de 3 dias, conforme autorização.
2. **Projeção é aritmética**, a partir de taxa medida — não é medição do mês.
3. **Banco isolado.** O original permanece com as 7.546 associações originais.
4. **Script não corrigido**, conforme instrução.

---

## Proposta para o mês completo (não executada)

| Item | Valor |
|---|---|
| Mudança | `ate=datetime(ANO, MES + 1, 1, tzinfo=UTC)` em `preparar_demo.py:56` |
| Alternativa | manter o script e chamar `POST /reconciliations/run` com o intervalo |
| Eventos | 222.096 |
| Tempo estimado | ~2 h 34 min (taxa medida) |
| Registros escritos | ~222.096 associações + ~1.110.480 evidências |
| Cabe no limite de 31 dias? | **Sim** — 30 dias |
| Reversão | banco isolado descartável; original protegido por backup |

**Aguardo autorização.**

---

## Classificação

| Item | Estado |
|---|---|
| Causa identificada e provada | **PASS** |
| Limite de 31 dias verificado | **PASS** |
| Execução em amostra | **PASS** |
| Integridade (0 duplicidades, 0 elos quebrados) | **PASS** |
| Coerência veredito × evidências | **PASS** |
| Execução do mês completo | **NOT TESTED** (aguarda autorização) |
| Desempenho em escala real | **PREPARED** — projeção medida |

**Fase 3: `PASS NA AMOSTRA; MÊS COMPLETO PREPARED`**
