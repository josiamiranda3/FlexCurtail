# Fase 2 (Testes) — Eventos individuais

**Data:** 27/11/2026 · **Banco:** `flexcurtail_fase2` (isolado)

---

## Resumo

Três eventos testados. **Dois funcionam integralmente; um não é recuperável
devido a um defeito real descoberto no caminho de leitura por ID.**

O defeito é grave e não estava documentado: **93,4% das associações são
inacessíveis por `GET /reconciliations/{id}`**, embora existam no banco.

| Evento | Recuperação | Evidências | Veredito | Auditoria | Classificação |
|---|---|---|---|---|---|
| `EVT-8c8c09eeb981420f9f33` | **PASS** | 0 (sem associação) | n/a | 0 | **PASS** com ressalva |
| `EVT-7ef0f617de9d452b83b5` | **PASS** | 0 (sem associação) | n/a | 0 | **PASS** com ressalva |
| `AS-30141fc038564d46` | **FAIL** — 404 | 5 no banco | ASSOCIATED | 0 | **FAIL** |

---

## Procedimento

Para cada evento, via API (mesmo caminho do usuário), com o banco isolado:

1. `GET /api/v1/events/{id}` — recuperação
2. Origem, `versao_registro` — procedência
3. `hash_artefato` conferido contra `raw_artifact`
4. Período, subsistema, energia, motivo
5. CMO no mesmo instante e subsistema
6. Evidências via `GET /api/v1/reconciliations/{id}`
7. Veredito e confiança
8. Auditoria por `entidade_id`

---

## Evento 1 — `EVT-8c8c09eeb981420f9f33`

### Resultado

| Etapa | Resultado |
|---|---|
| 1. Recuperação | **PASS** — 200 em 32 ms |
| 2. Origem | `ONS` / `REAL` / versão 1 |
| 3. Hash | `2e4faf78d0808a9b…` |
| 4. Período | 07/09/2025 10:30 → 11:00 UTC (0,5 h) |
| 5. CMO | **1 encontrado**, `PRC-05360ce49ecb4151acc5`, valor **0,00** R$/MWh |
| 6. Evidências | **0** |
| 7. Veredito | **nenhum** |
| 8. Auditoria | **0 eventos** |

### Análise

O evento é íntegro: origem real, hash conferido contra o artefato de
49.348.964 bytes, ingestão rastreável (`ING-28bcd3b11cc3464a`).

**Não tem associação porque está fora do escopo reconciliado.** A execução
existente cobriu 01–02/09/2025; este evento é de 07/09. Não é defeito — é
cobertura.

O CMO é **0,00 R$/MWh**. É dado real da ONS (excesso de geração pode zerar o
custo marginal), não ausência.

### Classificação: **PASS** (dados íntegros) com ressalva (não reconciliado)

---

## Evento 2 — `EVT-7ef0f617de9d452b83b5`

| Etapa | Resultado |
|---|---|
| 1. Recuperação | **PASS** — 200 |
| 2. Origem | `ONS` / `REAL` / versão 1 |
| 3. Hash | `2e4faf78…` (mesmo artefato) |
| 4. Período | 27/09/2025 11:00 → 11:30 UTC |
| 5. CMO | **1 encontrado**, valor **0,00** |
| 6. Evidências | **0** |
| 7. Veredito | **nenhum** |
| 8. Auditoria | **0 eventos** |

Mesmo perfil do evento 1. `motivo=ENE`, energia 758,179 MWh.

### Classificação: **PASS** com ressalva

---

## Evento 3 — `AS-30141fc038564d46` — **o defeito**

### Correção de identificação

O inventário da Etapa 1 apresentou `EVT-30141fc038564d46` como evento. **Estava
errado:** esse identificador não existe na tabela `event`.

O que existe é a **associação** `AS-30141fc038564d46`, cujo evento é
`EVT-636f24040f8649ea9ca1`. Erro de nomenclatura no relatório anterior,
corrigido aqui.

### Resultado

| Etapa | Resultado |
|---|---|
| 1. Recuperação | **FAIL** — `GET /reconciliations/AS-30141fc038564d46` → **404** |
| 2. Origem | evento `ONS`/`REAL`, associação `origem=REAL` |
| 3. Hash | `2e4faf78…` (conferido) |
| 4. Período | 01/09/2025 00:00 → 00:30 UTC |
| 5. CMO | 296,78 R$/MWh |
| 6. Evidências | **5 no banco** (todas PASS) |
| 7. Veredito | **ASSOCIATED**, confiança HIGH, regra `R1-R5` |
| 8. Auditoria | 0 eventos para este ID |

### Investigação do 404

O dado **existe e está íntegro**. Verificado por três caminhos:

1. `SELECT` direto → linha presente
2. `session.get(Reconciliation, id)` → objeto carregado
3. `ReconciliacaoRepository.obter(id)` → retorna a associação completa com 5 evidências

O 404 vem do **handler**, não do dado.

### Causa raiz — provada com número

`app/api/routers/operacao.py:180`:

```python
evidencias = repo.evidencias(associacao_id)
itens, _total = repo.listar(execution_id=associacao.execution_id, limite=500)
resumo = next((i for i in itens if i["associacao_id"] == associacao_id), None)
if resumo is None:
    itens, _total = repo.listar(limite=500)          # fallback TAMBÉM pagina
    resumo = next((i for i in itens if i["associacao_id"] == associacao_id), None)
if resumo is None:
    raise NaoEncontrado("associacao", associacao_id)  # linha 190
```

O handler já tem a associação em mãos (`repo.obter` na linha 175). Mas busca o
**resumo** numa lista paginada de 500, ordenada por `inicio DESC`.

A execução tem **7.546 associações**. Medido:

| Medida | Valor |
|---|---|
| Associações na execução | 7.546 |
| Retornadas pela página | 500 |
| Posição de `AS-30141fc038564d46` | **7.520** de 7.546 |
| Dentro da página? | **Não** |
| Fallback ajuda? | **Não** — também pagina 500 |

### Alcance

| Medida | Valor |
|---|---|
| Associações totais | 7.546 |
| Acessíveis por ID | 500 |
| **Inacessíveis** | **7.046 (93,4%)** |

Verificado em 5 IDs aleatórios: **5 de 5 retornaram 404**, embora todos
existam.

### Impacto

- A **lista** funciona (paginação normal, `total=7.546`).
- O **detalhe** funciona apenas para as 500 associações mais recentes.
- O resultado é **determinístico por ordenação**, não por dado ausente.

### Classificação: **FAIL**

O evento em si é válido e o veredito é correto. O **defeito é de leitura**, e
está documentado sem correção (conforme instruído).

---

## Recomendação de negócio (não executada)

O defeito é de uma linha: o handler já tem `associacao` em mãos e deveria montar
o resumo a partir dela, em vez de procurá-la numa página.

**Não corrigido nesta fase**, conforme a regra de não alterar código sem
autorização. Apresento a causa e aguardo decisão.

---

## Observações sobre o processo

**Eventos 1 e 2 não foram reconciliados.** Isso não significa falha: eles estão
fora da janela executada (01–02/09). O relatório distingue "sem associação por
cobertura" de "sem associação por regra".

**`ASSOCIATED` não foi exigido.** O evento 3 é `ASSOCIATED` por mérito das 5
evidências PASS. Se alguma falhasse, o veredito correto seria outro — e o teste
não forçaria `ASSOCIATED`.

---

## Classificação consolidada da Fase 2

| Item | Estado |
|---|---|
| Recuperação de eventos por ID | **PASS** |
| Integridade de origem e hash | **PASS** |
| Evidências persistidas | **PASS** (5 por associação) |
| Veredito correto | **PASS** (HIGH para ASSOCIATED) |
| Recuperação de associação por ID | **FAIL** — 404 em 93,4% |
| Auditoria por entidade | **NOT TESTED** — 0 eventos ligados a estas entidades |

**Fase 2: `PASS COM UM DEFEITO REGISTRADO`**
