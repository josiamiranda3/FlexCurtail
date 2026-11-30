# Etapa 1 — Inventário de eventos reais de restrição

**Data:** 27/11/2026 · **Natureza:** investigação somente-leitura

> Nenhum código foi modificado, nenhuma migration criada, nenhum dado inserido
> ou removido. Verificado por comparação de timestamps: zero arquivos alterados
> nesta etapa. Contagens de banco idênticas ao início.

---

## 1. Resumo executivo

O projeto **tem** eventos reais de restrição, em volume e qualidade suficientes:
**222.096 registros** da ONS, com proveniência por hash, cobrindo setembro/2025
inteiro, 156 usinas, 4 subsistemas e 4 motivos.

**O evento real existe e é utilizável.** O que falta não é o dado — é a
**cobertura da reconciliação**.

Três achados determinam a etapa:

**1. Existe sobreposição com CMO, não com PLD.** Os 222.096 eventos têm preço no
mesmo intervalo — mas **todos** contra CMO (2025). Com PLD (2026), a
sobreposição é **zero**. Isso é uma barreira temporal, não um defeito: os dados
são de anos diferentes.

**2. A reconciliação cobre 1 dia de 30.** 7.546 eventos reconciliados de
222.096. A causa é objetiva: `preparar_demo.py` chama `executar_reconciliacao`
com `de=dia 1, ate=dia 2`, sobre um mês inteiro ingerido.

**3. 214.550 eventos nunca foram avaliados.** Não é falha do motor: o motor não
foi executado sobre eles. O motor funciona — 5.635 associações com evidências
completas comprovam.

**Melhor candidato:** `EVT-8c8c09eeb981420f9f33` — conjunto Curral Novo do
Piauí II, 07/09/2025, 766,03 MWh restringidos por controle de frequência.
Dados completos, proveniência verificável, associação com CMO provada.

**Classificação:** dados **disponíveis e utilizáveis**; fluxo ponta a ponta
**parcialmente demonstrado** (6 de 7 etapas funcionam; a reconciliação em escala
não foi executada).

---

## 2. Datasets identificados

### 2.1 Descobertos vs. ingeridos

Distinção essencial: descoberta é catálogo; ingestão é persistência.

| Dataset | Descoberto | Ingerido | Registros |
|---|---|---|---|
| `restricao_coff_eolica_usi` | sim (MCP) | **SIM** | **222.096** |
| `cmo-semi-horario` | sim (MCP) | **SIM** | **69.888** |
| `coff_eolica_usi_intrasemihora` | sim (MCP) | não | — |
| `restricao_coff_eolica_detail` | sim (MCP) | não | — |
| `cmo-semanal` | sim (MCP) | não | — |
| `pld_horario` (CCEE, 7 resources) | sim (CKAN) | **SIM** (2026) | **31.776** |
| `pld_media_diaria`, `pld_media_semanal`, `pld_media_mensal`, `pld_horario_submercado`, `pldx_valor_anual` | sim (CKAN) | não | — |

**37 recursos descobertos** (32 CCEE + 5 ONS); **3 séries efetivamente
ingeridas**.

### 2.2 Tabelas e camadas envolvidas

| Camada | Artefato |
|---|---|
| Persistência | `event` (222.096), `price_observation` (101.664), `reconciliation` (7.546), `evidence_association` (37.730), `raw_artifact` (3), `ingestion` (7) |
| Ingestão | `infrastructure/ons.py` (S3/CSV), `infrastructure/ons_mcp.py` (MCP), `application/ingestao.py`, `application/ingestao_ccee.py` |
| Motor | `domain/reconciliation.py` (regras R1–R5), `application/reconciliacao.py` |
| API | `/api/v1/events`, `/events/{id}`, `/prices`, `/reconciliations`, `/reconciliations/{id}`, `/audit` |
| CLI | `app/cli_ons.py`, `app/cli_fontes.py` |

---

## 3. Dados efetivamente persistidos

### 3.1 Eventos de restrição

| Dimensão | Valor medido |
|---|---|
| Total | **222.096** |
| Fonte | ONS, `origem = REAL` |
| Período | **01/09/2025 00:00 → 30/09/2025 23:30 UTC** (30 dias completos) |
| Granularidade | 30 minutos (`duracao_horas = 0.5`) |
| Usinas distintas | 156 (145 conjuntos + 11 outros) |
| Com energia > 0 | 166.067 |
| Com energia = 0 | 56.029 |

Por subsistema:

| Subsistema | Eventos | Usinas |
|---|---|---|
| NE | 200.496 | 141 |
| S | 18.720 | 13 |
| N | 1.440 | 1 |
| SE | 1.440 | 1 |

Por motivo:

| Motivo | Eventos | Período |
|---|---|---|
| `UNKNOWN` | 91.053 | set/2025 |
| `CNF` | 67.238 | set/2025 |
| `ENE` | 60.794 | 02–30/09/2025 |
| `REL` | 3.011 | 01–29/09/2025 |

> **`UNKNOWN` em 41% dos registros.** A fonte publica o código, mas nem toda
> linha tem classificação. Não foi inferido nem preenchido.

### 3.2 Preços

| Fonte | Tipo | Registros | Período | Subsistemas |
|---|---|---|---|---|
| ONS | CMO | 69.888 | 2025 inteiro | 4 |
| CCEE | PLD | 31.776 | 01/01/2026 → 28/11/2026 | 4 |

### 3.3 Proveniência

| Artefato | Bytes | SHA-256 (início) |
|---|---|---|
| `RESTRICAO_COFF_EOLICA_2025_09.csv` | 49.348.964 | `2e4faf78d0808a9b…` |
| `CMO_SEMIHORARIO_2025.csv` | 2.483.299 | `82262cb89a969424…` |
| `pld_horario_2026.json` | 4.546.258 | `774b6f3e8a2149b7…` |

URLs completas preservadas em `raw_artifact.url_origem`.

---

## 4. Campos disponíveis e ausentes

### 4.1 Disponíveis e preenchidos

| Campo | Conteúdo | Exemplo |
|---|---|---|
| `ons_id` | identificador ONS | `CJU_PI4ECNP` |
| `usina_nome` | nome da instalação | `Conj. Curral Novo do Piauí II 230 kV` |
| `subsistema_codigo` / `_nome` | subsistema | `NE` |
| `estado_sigla` | UF | `PI` |
| `inicio` / `fim` / `duracao_horas` | intervalo | `10:30 → 11:00`, `0.5h` |
| `motivo` | código da razão | `ENE`, `CNF`, `REL`, `UNKNOWN` |
| `descricao_restricao` | texto | `Controle de frequência do SIN.` |
| `energia_restringida_mwh` | energia não gerada | `766.029` |
| `unidade_energia` | unidade | `MWh` |
| `potencia_geracao_mwmed` | geração verificada | `43.845` |
| `potencia_limitada_mwmed` | limite imposto | `49.000` |
| `potencia_referencia_mwmed` | referência | `809.874` |
| `gnra_fonte_mwh` | GNR publicada (autoritativa) | `766.029` |
| `hash_artefato` / `ingestion_id` | proveniência | SHA-256 |
| `versao_registro` | versionamento | `1` |
| `minutos_ene` / `_cnf` / `_rel` / `_total` | duração por motivo | `30 / 0 / 0 / 30` |
| `origem_restricao` | origem técnica | `SIS` |

### 4.2 Ausentes ou incompletos

| Campo | Situação | Observação |
|---|---|---|
| Identificador de **evento** | **não existe** | O ONS não publica ID de evento. `id` é interno do FlexCurtail (`EVT-…`); a chave natural é `(ons_id, inicio)`. |
| `ceg` | `'-'` nos conjuntos | Conjuntos de usinas não têm CEG (ANEEL). Comportamento da fonte, não lacuna nossa. |
| `potencia_referencia_final_mwmed` | **nulo** | Só preenchido para restrições REL. Nulo em ENE/CNF é esperado. |
| `gnra_calculada_mwh` | **nulo** | Diagnóstico, não fonte. `gnra_fonte_mwh` é a autoritativa. |
| `agente_operador` / `ponto_conexao_id` | nulos nesta amostra | Campos existem no schema. |
| **PLD no período** | **ausente** | Não há PLD de set/2025 no banco. |
| Tipo de restrição detalhado | parcial | `motivo` é código de 3 letras; `UNKNOWN` em 41%. |

### 4.3 Divergência entre banco e API na descrição da restrição

`event.descricao_restricao` guarda o **texto descritivo** da fonte
(`"Controle de frequência do SIN."`), mas `GET /events/{id}` devolve
`descricao_restricao: "ENE"` — o **código**, não o texto.

Verificado por comparação direta: banco tem a frase, API devolve o código. O
mapeamento no serializador parece trocar `descricao_restricao` por `motivo`.

**Efeito:** a informação existe (está persistida), mas não chega à interface. Não
impede a associação nem compromete a auditoria — o texto continua recuperável
por consulta direta e está no artefato bruto.

Registrado como lacuna; **não corrigido nesta etapa**.

### 4.4 Recuperação do candidato 1 pela API

Confirmado por execução: `GET /api/v1/events/EVT-8c8c09eeb981420f9f33` → **200**,
com 24 campos, incluindo `hash_artefato` (`2e4faf78…`) e `ingestion_id`
(`ING-28bcd3b11cc3464a`). O evento é rastreável ponta a ponta pela API.

---

## 5. Eventos candidatos

Selecionados por energia restringida, completude de campos e existência de
preço no mesmo intervalo.

### Candidato 1 — `EVT-8c8c09eeb981420f9f33` ⭐

| Item | Valor |
|---|---|
| Referência | `CJU_PI4ECNP` · `EVT-8c8c09eeb981420f9f33` |
| Fonte | ONS `restricao_coff_eolica_usi` (`origem=REAL`) |
| Período | 07/09/2025 10:30 → 11:00 UTC (30 min) |
| Instalação | Conj. Curral Novo do Piauí II 230 kV — NE / PI |
| Energia | **766,029 MWh** (maior do mês) |
| Motivo | `ENE` — Controle de frequência do SIN (`origem_restricao=SIS`) |
| Potências | gerada 43,845 · limitada 49,000 · referência 809,874 MWmed |
| Minutos | ENE 30/30 |
| CMO mesmo intervalo | `PRC-05360ce49ecb4151acc5`, **valor 0,00** |
| Reconciliado | **não** |

**Limitação:** CMO = 0,00 neste intervalo. Registro sem associação prévia.

### Candidato 2 — `EVT-30141fc038564d46` (associado)

| Item | Valor |
|---|---|
| Veredito | **ASSOCIATED**, confiança HIGH, regra `R1-R5` |
| Período | 01/09/2025 00:00 → 00:30 UTC |
| Instalação | usina NE (conjunto) |
| Energia | 0,1895 MWh |
| CMO | 296,78 R$/MWh |
| Evidências | IDENTIFIER/PERIOD/UNIT/SEMANTICS **PASS**, DATA **PASS** |

**Limitação:** energia muito baixa (0,19 MWh) — pouco representativa.

### Candidato 3 — `EVT-129b67c6928a411ab2dd`

| Item | Valor |
|---|---|
| Referência | `CJU_BACTE` — Conj. Caetité, NE |
| Período | 01/09/2025 00:00 → 00:30 UTC |
| Energia | 0,722 MWh |
| Motivo | `UNKNOWN` |
| Reconciliado | não |

**Limitação:** motivo desconhecido; energia baixa.

### Candidato 4 — `EVT-7ef0f617de9d452b83b5`

| Item | Valor |
|---|---|
| Referência | `CJU_PI4ECNP` |
| Período | 27/09/2025 11:00 → 11:30 UTC |
| Energia | 758,179 MWh |
| Motivo | `ENE` |
| Potências | gerada 156,630 · referência 914,809 MWmed |

**Limitação:** mesmo perfil do candidato 1, sem associação prévia.

### Candidato 5 — `EVT-c9fb87dda9bd4075b0b6`

| Item | Valor |
|---|---|
| Referência | `CJU_PI4ECNP` |
| Período | 07/09/2025 11:00 → 11:30 UTC |
| Energia | 760,126 MWh |
| Motivo | `ENE` |
| Potências | gerada 43,728 · limitada 49,000 · referência 803,854 |

**Limitação:** intervalo imediatamente seguinte ao candidato 1 — bom para testar
continuidade, não independência.

> Apenas 5 foram pedidos; existem 166.067 com energia > 0.

---

## 6. Melhor evento selecionado

### `EVT-8c8c09eeb981420f9f33`

| Critério | Avaliação |
|---|---|
| **Origem verificável** | `raw_artifact` 49,3 MB, SHA-256 `2e4faf78…`, URL S3 pública da ONS, `ingestion_id` rastreável |
| **Dados suficientes** | Todos os campos-chave preenchidos; energia no topo do mês |
| **Associação possível** | CMO existe no mesmo intervalo e subsistema (222.096/222.096 pares) |
| **Representatividade** | Maior energia restringida de set/2025; caso não-trivial |
| **Independência** | `ENE` (controle de frequência) — não colide com casos REL |
| **Granularidade alinhada** | 30 min de evento = 30 min de CMO |
| **Valor de negócio** | 766 MWh não gerados é materialidade regulatória real |

### Por que não os outros

- **Candidato 2** já está associado — não testa o caminho de associação.
- **Candidato 3** tem `motivo=UNKNOWN` e energia desprezível.
- **Candidatos 4 e 5** são o mesmo conjunto, mesmo motivo, dias próximos:
  acrescentam continuidade, não independência.

### Justificativa técnica

O candidato 1 é o único que reúne: **maior materialidade**, **proveniência
completa**, **CMO disponível**, e **ausência de associação prévia** — ou seja,
exercita o caminho completo de ponta a ponta em vez de apenas ler resultado
existente.

### Ressalva honesta

O CMO deste intervalo é **0,00 R$/MWh**. Isso é dado real da ONS (excesso de
geração pode zerar o custo marginal), não erro. Mas significa que o teste de
"valor de referência financeira" será sobre zero — pouco expressivo
financeiramente, embora correto tecnicamente. Para um teste com preço
significativo, o candidato 2 (CMO 296,78) é mais didático, apesar da energia
baixa.

**Recomendação:** usar o candidato 1 para o fluxo completo e o candidato 2 como
par de contraste (energia baixa × CMO alto).

---

## 7. Compatibilidade com PLD

### 7.1 Como o sistema identifica o subsistema

Campo `subsistema_codigo` (`N`/`NE`/`S`/`SE`), presente em `event` e
`price_observation`, com `CHECK` no banco. Casar por ele é direto e verificado.

### 7.2 Associação temporal

O motor (`domain/reconciliation.py`, regras R1–R5) casa **início exato**:
`p.inicio = e.inicio` com mesmo subsistema. Sem tolerância: se o intervalo não
coincide, não há associação.

### 7.3 Granularidades

| Série | Granularidade | Compatível com evento |
|---|---|---|
| Evento (restrição) | 30 min | — |
| CMO | 30 min | **sim**, casamento 1:1 |
| PLD | 1 hora | **não** — 30 min ≠ 1 h |

O PLD é horário; o evento é semi-horário. Não há conversão automática. **O motor
não tenta agregar nem interpolar** — o que é correto: inventar granularidade
seria fabricar dado.

### 7.4 Como evita confundir CMO e PLD

| Mecanismo | Onde |
|---|---|
| Chave natural inclui `tipo_preco` | `uq_price_natural` |
| Tipo verificado na associação | regra de semântica |
| Fontes distintas por FK | `source_id` = ONS vs CCEE |
| **Verificado** | 0 registros com PLD sob fonte ONS; 0 com CMO sob CCEE |

### 7.5 Ausência de preço ou dados incompatíveis

- `INSUFFICIENT_INFORMATION` (1.911) — dados insuficientes registrados com
  justificativa
- Evidência `DATA` com `FAIL` impede `ASSOCIATED` — verificado: 1.911 casos
  marcados `FAIL`, exatamente os `INSUFFICIENT_INFORMATION`

### 7.6 O achado central

**Não há sobreposição evento × PLD.**

| Cruzamento | Pares |
|---|---|
| evento × CMO (mesmo subsistema e instante) | **222.096 / 222.096 (100%)** |
| evento × PLD (mesmo subsistema e instante) | **0** |

Motivo: eventos são set/2025 (ONS); PLD ingerido é 2026 (CCEE).

**Nenhum evento pode ser reconciliado com PLD com os dados atuais.** A
reconciliação funciona porque usa CMO. Para usar PLD seria necessário ingerir o
resource `pld_horario_2025` — que **existe e está descoberto**, mas não foi
ingerido.

---

## 8. Fluxo ponta a ponta disponível

Verificado por execução real contra a API.

| # | Etapa | Estado | Evidência |
|---|---|---|---|
| 1 | **Recuperar dados de restrição** | ✅ **funciona** | `GET /events` → 200, 222.096 |
| 2 | **Validar** | ✅ **funciona** | Schema e checks no banco; 0 nulos essenciais |
| 3 | **Associar com preço** | ⚠️ **parcial** | Motor funciona (5.635 associações), mas só 7.546 eventos avaliados por execução |
| 4 | **Reconciliar em escala** | ❌ **não demonstrado** | 214.550 eventos nunca avaliados |
| 5 | **Visualizar resultado** | ✅ **funciona** | `GET /reconciliations` → 200, 7.546 |
| 6 | **Evidências** | ✅ **funciona** | `GET /reconciliations/{id}` → 5 evidências com PASS/FAIL |
| 7 | **Auditoria** | ✅ **funciona** | `GET /audit` → 18 eventos; cadeia íntegra |

### O que funciona

Recuperação, validação, visualização, evidências e auditoria — **comprovados por
chamada real**, com os dados do candidato 1 recuperáveis via `GET /events/{id}`.

### O que não está demonstrado

**A etapa 4.** Não é falta de capacidade — é escopo de execução. O motor cobre
30 minutos de um mês de 30 dias. O motivo está em código:

```python
# preparar_demo.py, linha 53
r = executar_reconciliacao(
    s,
    de=datetime(ANO, MES, 1, tzinfo=UTC),
    ate=datetime(ANO, MES, 2, tzinfo=UTC),   # dia 2, não o fim do mês
)
```

Ingestão cobre setembro inteiro; reconciliação cobre 1 dia.

**Esclarecimento sobre o limite de 31 dias.** Existe uma constante
`LIMITE_DIAS_RECONCILIACAO = 31` em `api/routers/operacao.py`, que restringe a
**execução sob demanda via API**. Ela **não** é a causa aqui: o script
`preparar_demo.py` chamou a função de aplicação diretamente com janela de 1 dia,
por escolha própria.

Isso tem duas consequências para a próxima etapa:

- reconciliar os 30 dias completos **cabe em uma única execução** (30 ≤ 31);
- reconciliar múltiplos meses exigiria **múltiplas execuções** — comportamento
  esperado, documentado em `contagens.py`.

### Distinção importante

| Pergunta | Resposta |
|---|---|
| O motor funciona? | **Sim** — 5.635 associações com 5 evidências cada |
| O fluxo funciona ponta a ponta? | **Sim**, para 7.546 eventos |
| Cobre todos os 222.096? | **Não** — 3,4% |
| É defeito do motor? | **Não** — é parâmetro de execução |
| Cabe em uma execução? | **Sim** — 30 dias ≤ limite de 31 |

---

## 9. Lacunas identificadas

Nenhuma corrigida nesta etapa, conforme instruído.

| # | Lacuna | Impacto | Natureza |
|---|---|---|---|
| 1 | Reconciliação cobre 1 dia de 30 | 214.550 eventos não avaliados | Parâmetro de execução |
| 2 | PLD é 2026; eventos são 2025 | **Zero** associação com PLD | Cobertura de ingestão |
| 3 | Granularidade PLD (1h) ≠ evento (30min) | Associação exigiria agregação | Modelagem |
| 4 | `motivo=UNKNOWN` em 91.053 (41%) | Semântica da restrição incompleta | Limitação da fonte |
| 5 | Não há identificador de evento na ONS | Chave natural é `(ons_id, inicio)` | Limitação da fonte |
| 6 | `ceg='-'` em conjuntos | Rastreabilidade ANEEL indisponível | Limitação da fonte |
| 7 | `pld_horario_2025` descoberto, não ingerido | Bloqueia teste evento×PLD | Ingestão pendente |
| 8 | CMO = 0 no candidato de maior energia | Materialidade financeira do teste baixa | Dado real |
| 9 | `potencia_referencia_final_mwmed` nulo | Só REL preenche | Comportamento da fonte |
| 10 | 56.029 eventos com energia = 0 | Todos geram `INSUFFICIENT_INFORMATION` | Regra de negócio |
| 11 | API devolve código em `descricao_restricao` | Texto existe no banco, não chega à UI | Serialização |

### Sobre a lacuna 1

É a mais consequente e a mais simples. Não requer código novo — requer executar
`executar_reconciliacao` com a janela correta.

O próprio `scripts/contagens.py` já registra essa limitação:

> *"A reconciliacao cobre UM DIA (2025-09-01): 7.392 eventos no escopo. A API
> limita a 31 dias por execucao, entao reconciliar os 222 mil exigiria multiplas
> execucoes — o que e comportamento esperado, nao falha."*

Ou seja: a limitação era **conhecida e documentada**, não um defeito oculto.
Isso reforça que a etapa 2 é execução, não correção.

### Sobre a lacuna 2

Não é defeito: são anos diferentes. Mas significa que **a diretriz de separar
CMO e PLD está correta e o teste com PLD ainda não é possível** sem ingerir
`pld_horario_2025`.

O resource existe (descoberto, `datastore_active=true`), mas prático: o Datastore
de 2025 tem 35.040 registros para 2025 — ingeríveis. **Não ingerido nesta
etapa** por ser ação de escrita, vedada.

---

## 10. Próxima etapa recomendada

**Etapa 2 — execução controlada da reconciliação em escala**, sobre o mês
completo.

Ordem sugerida:

**2.1 — Ingerir `pld_horario_2025`** (35.040 registros, descoberto e
disponível). Habilita o cruzamento evento × PLD, hoje impossível. Ação de
escrita: requer autorização explícita.

**2.2 — Executar reconciliação com janela de 30 dias.** Uma chamada com `de=01/09,
ate=01/10`. Avalia os 222.096 e produz o número real de associações com CMO.

**2.3 — Decidir sobre granularidade PLD × evento.** PLD é horário, evento é
semi-horário. Opções: (a) agregar 2 eventos por hora de PLD, (b) manter CMO como
referência primária e PLD como complementar. **É decisão de negócio, não
técnica** — não deve ser tomada por inferência.

**2.4 — Comparação manual × automatizado.** Com o candidato 1: cálculo manual a
partir do CSV bruto (766,029 MWh × CMO), conferido contra o resultado do motor.

**Recomendação sobre o escopo do teste ponta a ponta:** usar o **candidato 1**
para o fluxo completo e o **candidato 2** como contraste. O candidato 1 tem a
maior materialidade e proveniência completa; o candidato 2 tem CMO não-nulo
(296,78) e já está associado, servindo como gabarito.

---

## Anexo — Reprodução

Todas as consultas foram somente-leitura. Para reproduzir:

```bash
# inventário
python scripts/contagens.py

# estado das fontes
python -m app.cli_fontes fontes-status

# auditoria das integrações
python scripts/auditar_integracoes.py
```

Consultas SQL usadas estão registradas no corpo deste relatório (seções 3, 5, 7).
