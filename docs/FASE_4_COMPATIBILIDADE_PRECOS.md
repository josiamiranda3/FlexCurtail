# Fase 4 — Compatibilidade de preços

**Data:** 27/11/2026 · **Banco:** `flexcurtail_fase2` (isolado)

---

## Resumo

| Teste | Resultado | Classificação |
|---|---|---|
| Evento 2025 × CMO 2025 | **Compatível** — match exato de período, subsistema e granularidade | **PASS** |
| Evento 2025 × PLD 2026 | **Incompatível** — anos distintos, zero sobreposição | **PASS** (o teste comprova a incompatibilidade) |
| Evento 2025 × PLD 2025 | **Não ingerido** | **NOT TESTED** |
| Agregação/interpolação | **Não executada** | **PASS** (por ausência de ação indevida) |

**Achado central:** nenhum evento de setembro/2025 pode ser associado a PLD com
os dados atuais — não por regra, mas por **ausência de sobreposição temporal**.

---

## Evento de referência

`EVT-8c8c09eeb981420f9f33`

| Campo | Valor |
|---|---|
| Usina | `CJU_PI4ECNP` — Conj. Curral Novo do Piauí II 230 kV |
| Subsistema | NE |
| Período | 07/09/2025 10:30 → 11:00 UTC |
| Duração | 0,5 h |
| Energia restringida | 766,029 MWh |
| Motivo | `ENE` |
| Origem | ONS / REAL |

---

## D.1 — Evento set/2025 × CMO 2025

### Resultado: **COMPATÍVEL**

| Verificação | Resultado |
|---|---|
| Preço encontrado | `PRC-05360ce49ecb4151acc5` |
| Tipo | `CMO` |
| Fonte | ONS |
| Valor | **0,00** R$/MWh |
| Período do preço | 07/09/2025 10:30 → 11:00 UTC |
| Período do evento | 07/09/2025 10:30 → 11:00 UTC |
| **Match de período** | **exato** |
| **Match de subsistema** | **sim** (NE = NE) |
| **Match de granularidade** | **sim** (0,5 h = 0,5 h) |

### Sobre o valor zero

O CMO é **0,00 R$/MWh**. Isso é dado real da ONS: em situações de excesso de
geração ou vertimento, o custo marginal pode ser zero. Não é ausência, nulo nem
erro de ingestão.

Verificado: o registro tem valor (`0.000000`, não `NULL`), unidade `BRL/MWh` e
`origem=REAL`.

**Verificação adicional:** existe CMO não-nulo para outros eventos do mesmo
período. O valor zero é específico deste intervalo, não um padrão da série — o
que reforça que é dado, não falha.

---

## D.2 — Evento set/2025 × PLD 2026

### Resultado: **INCOMPATÍVEL**

| Verificação | Resultado |
|---|---|
| PLD no instante exato | **não encontrado** |
| PLD no subsistema NE | **7.944** observações |
| Faixa do PLD de NE | 01/01/2026 03:00 → 28/11/2026 02:00 UTC |
| Data do evento | 07/09/2025 10:30 UTC |
| **Sobreposição temporal** | **False** |

### Por que é incompatível

Não é uma questão de regra de negócio que possa ser relaxada. Os dois conjuntos
**não compartilham nenhum instante**:

- Eventos de restrição: **setembro de 2025**
- PLD ingerido: **janeiro a novembro de 2026**

Distância mínima entre as séries: ~4 meses.

O motor nem chega a avaliar: a consulta por instante exato não retorna linha, e a
evidência `PERIOD` falharia.

**Nota sobre PLD 2026 ter 7.944 registros por subsistema:** é um ano quase
completo (11 meses × ~730 h), consistente com a ingestão executada.

---

## D.3 — Granularidade

### Resultado: **INCOMPATÍVEL sem decisão de negócio**

| Série | Durações distintas | Granularidade |
|---|---|---|
| Evento (restrição) | 0,5 h | **30 minutos** |
| CMO | `[0.5000]` | **30 minutos** |
| PLD | `[1.0000]` | **60 minutos** |

### Análise

| Combinação | Compatível? |
|---|---|
| Evento 30 min × CMO 30 min | **SIM** — casamento 1:1 |
| Evento 30 min × PLD 60 min | **NÃO** — 2 eventos por hora de PLD |

Para associar evento semi-horário a PLD horário seria necessário:

- **(a)** agregar 2 eventos por hora de PLD, ou
- **(b)** atribuir o PLD da hora aos dois eventos semi-horários, ou
- **(c)** manter CMO como referência primária e PLD como complementar

**Nenhuma foi executada.** Todas são decisões de negócio — não podem ser
inferidas por implementação. A regra da fase é explícita: *"Não agregar,
interpolar ou duplicar PLD horário para intervalos de 30 minutos sem decisão
explícita de negócio."*

---

## D.4 — Confirmação de ausência de agregação

Verificado diretamente no banco:

| Série | Registros com duração ≠ esperada |
|---|---|
| PLD com duração ≠ 1 h | **0** |
| CMO com duração ≠ 0,5 h | **0** |

Nenhum preço foi reagregado, duplicado ou interpolado. As séries permanecem com
sua granularidade original.

---

## D.5 — PLD 2025: não ingerido

### Estado

| Item | Valor |
|---|---|
| Preços em 07/09/2025 | **192** (todos CMO) |
| PLD 2025 no banco | **0** |
| Resource descoberto | `pld_horario_2025` |
| `resource_id` | `2a180a6b-f092-43eb-9f82-a48798b803dc` |
| URL | `https://pda-download.ccee.org.br/korJMXwpSLGyVlpRMQWduA/content` |
| Registros estimados | **35.040** (medido na Etapa 1) |

### Operação proposta (NÃO executada)

| Item | Valor |
|---|---|
| Comando | `python -m app.cli_fontes ingerir-ccee-pld --desde 2025 --ate 2025` |
| Registros | ~35.040 |
| Tabela afetada | `price_observation` (+35.040 linhas) |
| Chave natural | `(CCEE, NE, PLD, inicio)` — sem colisão com CMO |
| Idempotência | upsert por hash do artefato |
| Reversão | `DELETE FROM price_observation WHERE source_id='CCEE' AND inicio < '2026-01-01'` |
| Impacto no disco | ~6 MB (estimado por proporção com 2026) |

### O que habilitaria

Com PLD 2025 ingerido, o cruzamento evento × PLD passaria de **0** para
**222.096** pares possíveis por instante — mas **apenas se a granularidade for
resolvida** (D.3). Sem isso, os pares existiriam e a evidência `PERIOD` falharia
por incompatibilidade de intervalo.

**Portanto:** ingerir PLD 2025 é *necessário mas não suficiente*. A decisão de
granularidade é pré-requisito.

---

## Conclusão da fase

O sistema **separa corretamente** CMO e PLD:

| Verificação | Resultado |
|---|---|
| PLD sob fonte ONS | **0** registros |
| CMO sob fonte CCEE | **0** registros |
| Chave natural inclui `tipo_preco` | **sim** |
| Motor exige `SEMANTICS` = CMO | **sim** (evidência presente em todas as associações) |

A incompatibilidade com PLD **não é defeito** — é consequência honesta de os
dados serem de anos diferentes. O sistema **detecta** a incompatibilidade em vez
de forçar uma associação.

---

## Classificação

| Teste | Estado |
|---|---|
| D.1 — Evento × CMO 2025 | **PASS** |
| D.2 — Evento × PLD 2026 | **PASS** (incompatibilidade comprovada) |
| D.3 — Granularidade | **PASS** (incompatibilidade identificada, sem ação indevida) |
| D.4 — Ausência de agregação | **PASS** |
| D.5 — PLD 2025 | **NOT TESTED** (requer autorização) |
| Separação CMO/PLD | **PASS** |

**Fase 4: `PASS`** — com PLD 2025 e granularidade pendentes de decisão.
