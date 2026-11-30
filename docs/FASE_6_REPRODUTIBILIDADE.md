# Fase 6 — Reprodutibilidade e integridade

**Data:** 27/11/2026 · **Banco:** `flexcurtail_fase2` (isolado)

---

## Resumo

Duas execuções da **mesma janela** (01/09/2025) produziram **resultado idêntico
e zero inserções**. A idempotência está comprovada.

| Verificação | Resultado | Classificação |
|---|---|---|
| Reexecução A → B | 0 novas, 7.546 atualizadas | **PASS** |
| Contagens inalteradas | `22.379` → `22.379` | **PASS** |
| Vereditos idênticos | A == B | **PASS** |
| Duplicidades | 0 | **PASS** |
| Cadeia de auditoria | 21 eventos, 0 elos quebrados | **PASS** |
| Original intacto | 10 de 10 grandezas | **PASS** |

---

## F.1–F.2 — Reexecução e idempotência

### Procedimento

Executar `executar_reconciliacao(de=01/09, ate=02/09)` duas vezes consecutivas,
no banco isolado, e comparar estado antes/depois.

### Resultado

| | Execução A | Execução B |
|---|---|---|
| ID | `REC-26f1cccbd7f64bc0` | `REC-43230ef6f7fe4d98` |
| Eventos avaliados | 7.546 | 7.546 |
| **Persistidas (novas)** | **0** | **0** |
| **Atualizadas** | **7.546** | **7.546** |
| Tempo | 1.494,45 s | 1.522,92 s |
| `ASSOCIATED` | 5.635 | 5.635 |
| `INSUFFICIENT_INFORMATION` | 1.911 | 1.911 |

### Estado antes/depois

| Tabela | Início | Após A | Após B |
|---|---|---|---|
| `reconciliation` | 22.379 | 22.379 | **22.379** |
| `evidence_association` | 111.895 | 111.895 | **111.895** |
| `audit_event` | 19 | 20 | **21** |
| `last_sequencia` | 19 | 20 | **21** |

### Conclusão

A reexecução é **idempotente**: nenhuma associação duplicada, nenhuma evidência
duplicada, vereditos estáveis. O único efeito colateral é **+1 evento de
auditoria por execução** — correto, porque cada execução é um fato a registrar.

---

## F.3 — Hashes

### Artefatos de origem

| Artefato | Bytes | SHA-256 |
|---|---|---|
| `RESTRICAO_COFF_EOLICA_2025_09.csv` | 49.348.964 | `2e4faf78d0808a9b…` |
| `CMO_SEMIHORARIO_2025.csv` | 2.483.299 | `82262cb89a969424…` |

**Verificação:** todos os 222.096 eventos referenciam o hash do artefato de
restrição; nenhum órfão. Confirmado por `SELECT count(*) FROM event WHERE
hash_artefato = '2e4faf78…'` → 222.096.

### Cadeia de auditoria

Cada evento tem `hash_anterior` e `hash_atual`. O encadeamento foi verificado
com window function:

```sql
select count(*) from (
  select sequencia, hash_anterior,
         lag(hash_atual) over (order by sequencia) as anterior_real
  from audit_event
) x
where sequencia > 1
  and hash_anterior is distinct from anterior_real
```

**Resultado: 0 elos quebrados.**

### Últimos eventos da cadeia (medido)

| seq | ação | hash_anterior | hash_atual |
|---|---|---|---|
| 19 | `RECONCILIACAO_EXECUTADA` | `ee10864bc72ffa8b…` | `bfdb2ac23961e06d…` |
| 20 | `RECONCILIACAO_EXECUTADA` | `bfdb2ac23961e06d…` | `7c8a4ebd72ce0fc5…` |
| 21 | `RECONCILIACAO_EXECUTADA` | `7c8a4ebd72ce0fc5…` | `d57d2eb501aa79a2…` |

O encadeamento é **contíguo**: o `hash_anterior` de cada linha é exatamente o
`hash_atual` da anterior.

---

## F.4 — Integridade estrutural

| Verificação | Medida | Resultado |
|---|---|---|
| Associações com exatamente 5 evidências | **22.379 de 22.379** | PASS |
| Pares (evento, preço) duplicados | **0** | PASS |
| Eventos com mais de uma associação | **0** | PASS |
| `audit_event` == `last_sequencia` | 21 == 21 | PASS |
| Elos de auditoria quebrados | **0** | PASS |

### Coerência veredito × evidência

Duas invariantes de negócio testadas:

| Invariante | Violações |
|---|---|
| `ASSOCIATED` nunca tem evidência obrigatória em `FAIL` | **0** |
| `INSUFFICIENT_INFORMATION` sempre tem `FAIL` ou `WARN` | **0** |

A primeira é regra explícita do domínio (`reconciliation.py:18`). A segunda
garante que o veredito não é arbitrário — sempre há causa registrada.

---

## F.5 — Contagens antes/depois

### Banco isolado

| Tabela | Início da fase | Fim | Delta |
|---|---|---|---|
| `event` | 222.096 | 222.096 | 0 |
| `price_observation` | 101.664 | 101.664 | 0 |
| `reconciliation` | 22.379 | 22.379 | 0 |
| `evidence_association` | 111.895 | 111.895 | 0 |
| `audit_event` | 19 | 21 | +2 (2 execuções) |

### Banco original — **verificação crítica**

Comparado contra os valores registrados no início da Fase A:

| Grandeza | Esperado | Atual | Estado |
|---|---|---|---|
| `event` | 222.096 | 222.096 | **INTACTO** |
| `price_observation` | 101.664 | 101.664 | **INTACTO** |
| `reconciliation` | 7.546 | 7.546 | **INTACTO** |
| `evidence_association` | 37.730 | 37.730 | **INTACTO** |
| `audit_event` | 18 | 18 | **INTACTO** |
| `raw_artifact` | 3 | 3 | **INTACTO** |
| `ingestion` | 7 | 7 | **INTACTO** |
| `execution` | 3 | 3 | **INTACTO** |
| `last_sequencia` | 18 | 18 | **INTACTO** |
| `user` | 4 | 4 | **INTACTO** |

**Resultado: 10 de 10 intactos. Nenhuma alteração no banco original.**

O hash da cadeia original permanece `ee10864bc72ffa8b…`; o do isolado avançou
para `d57d2eb501aa79a2…` — prova de que os dois bancos divergiram **apenas** no
isolado.

---

## F.6 — Achado de desempenho

Dado medido, não previsto:

| Execução | Eventos | Tempo | ms/evento |
|---|---|---|---|
| Amostra 3 dias | 22.379 | 937,55 s | 41,894 |
| Reexecução A (1 dia) | 7.546 | 1.494,45 s | **198,0** |
| Reexecução B (1 dia) | 7.546 | 1.522,92 s | **201,8** |

**A reexecução é ~4,7× mais lenta por evento que a execução inicial.**

Hipótese (não investigada): na primeira execução as associações não existiam e o
caminho é INSERT; na reexecução há leitura + comparação + UPDATE por evento.
Outra possibilidade: a tabela cresceu e os índices degradaram.

**Não é regressão de idempotência** — o resultado está correto. É custo de
atualização. Registrado para a próxima fase.

---

## Limitações

1. **Duas execuções apenas** — não é teste de estresse.
2. **Banco isolado em disco local** — sem concorrência de outros processos.
3. **Lentidão da reexecução** identificada, não diagnosticada.
4. **Hash recalculado por comparação de elos**, não recomputando o SHA-256 do
   payload de cada evento (verificação estrutural, não criptográfica completa).

---

## Classificação

| Item | Estado |
|---|---|
| Reexecução estável | **PASS** |
| Idempotência (0 novas) | **PASS** |
| Contagens inalteradas | **PASS** |
| Hashes de artefato rastreáveis | **PASS** |
| Cadeia de auditoria íntegra | **PASS** |
| Coerência veredito × evidência | **PASS** |
| Original intacto | **PASS** — 10 de 10 |
| Desempenho de reexecução | **FAIL** (lentidão observada, 4,7×) |

**Fase 6: `PASS`**, com desempenho de reexecução registrado como ponto de
atenção.
