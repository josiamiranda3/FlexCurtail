# Auditoria de dashboard, navegação e indicadores

**Data:** 29/11/2026 · **Resultado:** `DIVERGÊNCIA RESOLVIDA · AJUSTES APLICADOS`

---

## 1. A divergência 7.546 × 22.224 — resolvida com prova

**Não é bug. São dois bancos diferentes.**

### A prova

| Banco | Reconciliações | Eventos |
|---|---:|---:|
| `postgres` (**ORIGINAL**) | **7.546** | 222.096 |
| `flexcurtail_fase2` (**ISOLADO**) | **22.224** | 222.096 |

E as distribuições:

| Banco | ASSOCIATED | INSUFFICIENT_INFORMATION | Soma |
|---|---:|---:|---:|
| `postgres` | **5.635** | **1.911** | **7.546** ✅ |
| `flexcurtail_fase2` | **17.496** | **4.728** | **22.224** ✅ |

**Os dois conjuntos fecham perfeitamente.** Não há erro de contagem em nenhum.

### Por que 22.224

A Fase 5 reprocessou as reconciliações **no banco isolado**, gerando 22.224 a
partir dos mesmos 222.096 eventos. O banco original nunca foi reprocessado.

O resultado do Copilot (17.496 / 4.728 / 22.224) foi produzido **contra o banco
isolado**, durante a validação real de 29/11 — quando o backend apontava para
`flexcurtail_fase2`.

### Conclusão

| Pergunta | Resposta |
|---|---|
| 7.546 e 22.224 vêm da mesma consulta no mesmo banco? | **Não** |
| Algum dos dois está errado? | **Não** |
| Qual é o correto para produção? | **7.546** — é o banco original, que foi migrado para o Supabase |

**Verificado no Supabase:** `reconciliation` = **7.546**. O banco remoto tem o
conjunto original.

---

## 2. Tabela de auditoria dos indicadores

| Indicador | Tabela | Consulta | Critério | Filtros | Encontrado | Interface |
|---|---|---|---|---|---|---|
| Eventos no período | `event` | `count(*) from event where inicio >= :de and inicio < :fim` | linhas | período, subsistema | **222.096** | 222.096 ✅ |
| Eventos validados | `event` | `count(*) ... and energia_restringida_mwh is not null` | linhas | + energia não nula | 222.096 | — |
| Associados | `reconciliation` | `count(*) group by veredito` | linhas | período via join com `event` | **5.635** | 5.635 ✅ |
| Informação insuficiente | `reconciliation` | idem | linhas | idem | **1.911** | 1.911 ✅ |
| Sem correspondência | `reconciliation` | idem | linhas | idem | **0** | 0 ✅ |
| Incompatível | `reconciliation` | idem | linhas | idem | **0** | 0 ✅ |
| Sintético | `reconciliation` | idem | linhas | idem | **0** | 0 ✅ |
| **Total de reconciliações** | `reconciliation` | soma dos 5 vereditos | linhas | idem | **7.546** | **7.546** (novo) |

### O que verifiquei e descartei

| Hipótese | Verificação | Resultado |
|---|---|---|
| Consultas contam coisas diferentes | li as duas queries | eventos de `event`, vereditos de `reconciliation` — **correto** |
| `count(distinct)` vs `count(*)` | grep no arquivo | só `func.count()` — sem distinct |
| Filtros implícitos | li o `where` | período e subsistema, explícitos |
| Paginação | endpoint não pagina | retorna agregado completo |
| Exclusão lógica | schema | não há coluna `deleted_at` |
| Ambientes diferentes | executei nos 3 bancos | **é isto** — bancos distintos |

### A consulta do dashboard (real)

```python
# eventos
select(func.count()).select_from(Event).where(*cond_eventos)

# distribuição
select(ReconciliationAlias.veredito, func.count())
    .join(Event, Event.id == ReconciliationAlias.event_id)
    .where(*cond_eventos)
    .group_by(ReconciliationAlias.veredito)
```

**Uma linha por reconciliação, agrupada por veredito. Sem duplicação.**

---

## 3. Funcionalidades confirmadas

### Copilot — exatamente 6 ferramentas

Verificado em runtime (`len(REGISTRO)`):

```
consultar_reconciliacoes
resumo_por_veredito
concentracao_por_subsistema
detalhar_evento
resumo_geral
evidencias_com_falha
```

**6 de 6, nomes exatos, sem duplicatas.** Todas somente leitura (verificado por
teste anterior que inspeciona o código de cada `executar`).

### Inteligência

| Item | Estado |
|---|---|
| Data inicial / final | ✅ dois `input type="date"` |
| Filtro por subsistema | ✅ `select` com N/NE/S/SE |
| Análise determinística | ✅ agregado vem do SQL |
| Interpretação por IA | ✅ seção separada, degrada com aviso |

### Relatórios — 4 modalidades

Backend (`schemas_relatorios.py`):

```python
TipoRelatorio = Literal["EXECUTIVO", "PERIODO", "SUBSISTEMA", "ANOMALIAS"]
```

Frontend: `'EXECUTIVO' | 'PERIODO' | 'SUBSISTEMA' | 'ANOMALIAS'` — **idênticos**.

---

## 4. Mapa de rotas e navegação

**15 rotas, 15 itens de menu — alinhamento perfeito.**

| # | Rota | Rótulo no menu |
|---|---|---|
| 1 | `/app/overview` | Visão geral |
| 2 | `/app/eventos` | Eventos |
| 3 | `/app/fontes` | Fontes de dados |
| 4 | `/app/ingestoes` | Ingestões |
| 5 | `/app/precos` | Preços |
| 6 | `/app/reconciliacao` | Reconciliação |
| 7 | `/app/cenarios` | Cenários |
| 8 | `/app/calculos` | Cálculos |
| 9 | `/app/execucoes` | Execuções |
| 10 | `/app/auditoria` | Auditoria |
| 11 | `/app/configuracoes` | Configurações |
| 12 | `/app/copilot` | Assistente IA |
| 13 | `/app/inteligencia` | Inteligência |
| 14 | `/app/relatorios` | Relatórios |
| 15 | `/app/perfil` | Perfil e permissões |

**Nenhuma entrada "Analyst".** O Analyst é um painel dentro de
`/app/reconciliacao` (`<fc-analise-gemini>`), não uma área independente — como
você determinou.

**As 6 ferramentas do Copilot não viraram menus.** Continuam internas ao
Assistente.

---

## 5. O que foi alterado

### 5.1 Backend — campo `total` no overview

**Por que:** o dashboard mostrava 5 vereditos somando 7.546, mas não dizia que
7.546 é o total de reconciliações. Quem lia comparava com os 222.096 eventos e
não entendia.

```python
reconciliacao={
    # Total de reconciliações no mesmo escopo da distribuição.
    # É a soma dos cinco vereditos, não uma segunda consulta — assim o
    # número exibido e as parcelas nunca divergem entre si.
    "total": sum(int(v) for v in por_veredito.values()),
    "associados": ...
```

**Decisão:** derivar da soma em vez de fazer `SELECT count(*)`. Uma segunda
consulta poderia divergir se houvesse veredito não mapeado. A soma **garante**
que total = parcelas.

**Contrato não quebrou:** `reconciliacao` é `dict[str, int]` — adicionar chave é
aditivo.

### 5.2 Frontend — título e total

```html
<fc-card
  title="Distribuicao das reconciliacoes"
  subtitle="Classificacao das reconciliacoes processadas, distribuidas
            entre cinco vereditos possiveis.">
  <p class="vereditos__total">
    <span class="vereditos__total-rotulo">Total de reconciliacoes</span>
    <span class="vereditos__total-valor fc-mono">
      {{ formatarInteiro(d.reconciliacao.total) }}
    </span>
  </p>
```

**Sem número fixo.** Vem de `d.reconciliacao.total`.

### 5.3 Removido o rótulo "Demonstracao"

Removido o `<span class="shell__env">` inteiro, **com a bolinha**
(`shell__env-dot`). Não substituí por outro selo.

**Preservado:** nome do usuário, papel, botão de sair. Autenticação intocada.

CSS órfão também removido (`.shell__env` e `.shell__env-dot` + a regra no media
query).

### 5.4 Removidas as bolinhas dos indicadores

`<span class="fc-badge__dot">` removido do template do badge, e seu CSS.

**A diferenciação semântica foi preservada:**

| Estado | Como ainda se distingue |
|---|---|
| `warning` (informação insuficiente, pendente) | fundo âmbar + **borda tracejada** |
| `success` | fundo esmeralda |
| `danger` | fundo rosa |
| `synthetic` | ardo sia + **borda tracejada** |

**A cor âmbar continua** em informação insuficiente e pendente — só a bolinha
saiu.

### 5.5 NG8113 — `DecimalPipe` não usado

```diff
- import { DecimalPipe } from '@angular/common';
  ...
- imports: [DecimalPipe],
+ imports: [],
```

**Seguro:** o componente formata manualmente (`formatar()` com separador
brasileiro). O pipe nunca foi usado no template. Remover não altera
comportamento.

**Build confirmou:** NG8113 não aparece mais.

### 5.6 Corrigido: comentário corrompido

Encontrei no `numero-animado.component.ts`:

```typescript
* Valor final. Aceita 
umber ou string porque a API serializa decimais
* 
ull vira 0 — o campo ausente não deve quebrar a tela.
```

**`\n` foi consumido como quebra de linha dentro do comentário** — um editor
interpretou a sequência de escape. Compilava por sorte (estava dentro de
`/** */`), mas o texto estava truncado.

Corrigido para `number` e `null`. Varri o projeto: **nenhum outro caso**.

---

## 6. Testes

| Verificação | Resultado |
|---|---|
| Suíte completa | **1207 passed, 14 skipped, 0 failed** |
| Ruff | **All checks passed** |
| Mypy | **Success em 69 arquivos** |
| Build Angular | **PASS** — 289,39 kB (81,78 kB gzip) |
| Typecheck TS | **PASS** |
| NG8113 | **resolvido** |
| `total` na API real | **7.546** = soma dos vereditos ✅ |

### Verificação do campo novo em runtime

```
eventos.total       : 222096
reconciliacao.total : 7546
vereditos           : [('associados', 5635), ('semCorrespondencia', 0),
                       ('incompativeis', 0), ('insuficientes', 1911),
                       ('sinteticos', 0)]
soma dos vereditos  : 7546
total == soma       : True
```

---

## 7. Warning que permanece

```
[WARNING] src/app/features/landing/landing.component.scss exceeded maximum
budget. Budget 22.00 kB was not met by 335 bytes with a total of 22.34 kB.
```

**Pré-existente**, não relacionado a esta etapa. A landing page tem 22,34 kB de
CSS contra um orçamento de 22 kB.

**Não corrigi** porque: (a) não estava no escopo; (b) a correção natural seria
aumentar o budget ou dividir o SCSS — decisão que merece sua avaliação, não uma
canetada minha num arquivo que não revisei.

---

## 8. Preservação

| Item | Estado |
|---|---|
| Banco local | **222.096 / 7.546 / 37.730** · hash `0f59ea1888091452` |
| Supabase | **não alterado** |
| `.env` | 29/11 07:25 — **não alterado** |
| Migrations | **nenhuma** |
| Regras de reconciliação | **intocadas** |
| Dados sintéticos criados | **nenhum** |
| Valores fixos no frontend | **nenhum** |
| Deploy | **nenhum** |

---

## 9. Arquivos modificados

| Arquivo | Alteração |
|---|---|
| `backend/app/api/routers/operacao.py` | campo `total` na distribuição |
| `frontend/src/app/data-access/api.model.ts` | `total` no tipo |
| `frontend/src/app/features/overview/overview.component.ts` | título, descrição, total |
| `frontend/src/app/features/overview/overview.component.scss` | estilo do total |
| `frontend/src/app/layout/shell/shell.component.ts` | remove "Demonstracao" |
| `frontend/src/app/layout/shell/shell.component.scss` | remove CSS órfão |
| `frontend/src/app/design-system/badge/badge.component.ts` | remove `<span __dot>` |
| `frontend/src/app/design-system/badge/badge.component.scss` | remove `.fc-badge__dot` |
| `frontend/src/app/shared/numero-animado.component.ts` | remove `DecimalPipe`, corrige comentário |

*Nota: `config.py`, `main.py`, `api.service.ts` e `servicos.ts` aparecem como
recentes por causa das correções P0 da etapa anterior — não foram tocados nesta.*

---

## 10. Resumo

| Item | Estado |
|---|---|
| Divergência 7.546 × 22.224 | **RESOLVIDA** — bancos diferentes, ambos corretos |
| 6 ferramentas do Copilot | **confirmadas**, nomes exatos |
| Inteligência | **confirmada** — período, subsistema, determinístico + IA |
| Relatórios | **confirmados** — 4 modalidades idênticas back/front |
| Rotas × menu | **15 × 15**, alinhados |
| Entrada "Analyst" | **não existe** (correto) |
| Total de reconciliações | **exibido** — 7.546, do backend |
| "Demonstracao" | **removido** |
| Bolinhas dos indicadores | **removidas**, cores preservadas |
| NG8113 | **resolvido** |
| Comentário corrompido | **corrigido** |
| Testes | **1207 passed** |
