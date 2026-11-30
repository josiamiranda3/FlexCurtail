# Validação real final — Copilot

**Data:** 29/11/2026 · **POST realizados:** **exatamente 2** · **Resultado:** `APROVADO EM PRODUÇÃO`

---

## 1. Tabela obrigatória

| Critério | Resultado |
|---|---|
| **Primeiro POST** | **HTTP 200** · `finishReason=STOP` · 574/14 tokens · 0,92 s |
| **FunctionCall** | **`resumo_por_veredito`** com `args={}` |
| **thoughtSignature recebida** | **SIM** — 204 chars, prefixo `EpYBCpMBAVjVB3vC/nlqc1wl...` |
| **Preservação integral** | **SIM** — reenviada idêntica, byte a byte |
| **Segundo POST** | **HTTP 200** · `finishReason=STOP` · 739/78 tokens · 0,75 s |
| **FunctionResponse** | **SIM** — em `role: "user"` |
| **Resposta final** | **SIM** — 200 chars, coerente com os dados |
| **finishReason** | **STOP** nos dois |
| **Tokens de entrada** | 574 + 739 = **1.313** |
| **Tokens de saída** | 14 + 78 = **92** |
| **Ferramenta executada** | `resumo_por_veredito` · **sucesso** · read-only |
| **Escritas indevidas** | **ZERO** |
| **Retries** | **ZERO** |
| **Total de POST** | **2 de 2** |
| **Banco original** | **intacto** — hash `0f59ea18` |
| **Banco isolado** | **intacto** — hash `ab45bc2f` |

---

## 2. POST 1 — Function Calling

| Métrica | Valor |
|---|---|
| Horário UTC | 2026-11-29T14:12:20 |
| **HTTP** | **200** |
| **`finishReason`** | **STOP** |
| Roles enviados | `["user"]` |
| `promptTokenCount` | **574** |
| `candidatesTokenCount` | **14** |
| Duração | 0,92 s |
| `promptFeedback` | ausente |

### `functionCall` recebido

```json
{
  "name": "resumo_por_veredito",
  "args": {},
  "id": "call_16043068014953467705"
}
```

### `thoughtSignature`

| Item | Valor |
|---|---|
| Presente | **SIM** |
| Tamanho | **204 caracteres** |
| Prefixo | `EpYBCpMBAVjVB3vC/nlqc1wl...` |
| Localização | **na part**, irmã de `functionCall` |

**A assinatura veio no lugar previsto pela documentação** — no nível da part, não
dentro de `functionCall`. A correção a captura no lugar certo.

### Ferramenta

| Item | Valor |
|---|---|
| Nome | `resumo_por_veredito` |
| Autorizada | **SIM** — no registro fechado de 6 |
| Execução | **somente leitura** (`SELECT`) |
| Resultado | `total: 22.224` · `ASSOCIATED: 17.496 (78,73%)` · `INSUFFICIENT_INFORMATION: 4.728 (21,27%)` |

---

## 3. POST 2 — Function Response

| Métrica | Valor |
|---|---|
| **HTTP** | **200** |
| **`finishReason`** | **STOP** |
| Roles enviados | `["user", "model", "user"]` |
| `promptTokenCount` | **739** |
| `candidatesTokenCount` | **78** |
| Duração | 0,75 s |
| Erro de assinatura | **AUSENTE** |

### Verificação do reenvio

| Item | Resultado |
|---|---|
| Part do `model` enviada tem `thoughtSignature` | **SIM** |
| **Assinatura idêntica à recebida** | **SIM** |
| `id` preservado | `call_16043068014953467705` |
| `functionResponse` presente | **SIM** |
| `role` do retorno | **`user`** |

**A assinatura foi reenviada verbatim e a API a aceitou.**

### Resposta final gerada

```
Com base na base de reconciliações, a distribuição por veredito é a seguinte:

* ASSOCIATED: 17.496 (78,73%)
* INSUFFICIENT_INFORMATION: 4.728 (21,27%)

Total geral: 22.224 reconciliações.
```

### Coerência com o resultado da ferramenta

| Dado da ferramenta | Valor | Resposta da IA |
|---|---|---|
| `total` | 22.224 | "Total geral: 22.224" ✅ |
| `ASSOCIATED` | 17.496 (78,73%) | "17.496 (78,73%)" ✅ |
| `INSUFFICIENT_INFORMATION` | 4.728 (21,27%) | "4.728 (21,27%)" ✅ |

**Todos os números batem exatamente.** A IA não inventou nem arredondou.

---

## 4. O que esta validação provou

| # | Prova | Estado |
|---|---|---|
| 1 | O modelo escolhe a ferramenta correta | **SIM** |
| 2 | `thoughtSignature` é retornada pelo Gemini 3 | **SIM** — 204 chars |
| 3 | O código a captura no lugar certo | **SIM** |
| 4 | O reenvio verbatim é aceito pela API | **SIM** — HTTP 200 |
| 5 | `functionResponse` em `role: "user"` é aceito | **SIM** |
| 6 | O `id` da chamada é preservado | **SIM** |
| 7 | A resposta final é fundamentada nos dados | **SIM** |

### As duas correções, ambas confirmadas

| Correção | Confirmada em |
|---|---|
| `role: "function"` → `role: "user"` | validação anterior (o erro de role desapareceu) |
| **`thoughtSignature` preservada** | **esta validação** (o erro de assinatura desapareceu) |

---

## 5. Histórico do Copilot

| # | Data | Falha | Camada | Correção |
|---|---|---|---|---|
| 1 | 29/11 manhã | `Role 'function' is not supported` | protocolo REST | `role: "user"` |
| 2 | 29/11 tarde | `missing a thought_signature` | protocolo Gemini 3 | reenvio verbatim da part |
| **3** | **29/11 14:12** | **—** | **—** | **APROVADO** |

**Três validações reais, duas camadas de falha, uma aprovação.**

Cada falha foi de uma camada diferente. A primeira foi corrigida por leitura da
documentação REST; a segunda só apareceu porque houve chamada real.

---

## 6. Integridade

### Banco original

| Grandeza | Antes | Depois | Δ |
|---|---|---|---|
| `event` | 222.096 | 222.096 | **0** |
| `reconciliation` | **7.546** | **7.546** | **0** |
| `evidence_association` | 37.730 | 37.730 | **0** |
| `audit_event` | 32 | 32 | **0** |
| Hash da cadeia | `0f59ea1888091452` | `0f59ea1888091452` | **idêntico** |

### Banco isolado

| Grandeza | Antes | Depois | Δ |
|---|---|---|---|
| `event` | 222.096 | 222.096 | **0** |
| `reconciliation` | **22.224** | **22.224** | **0** |
| `evidence_association` | **111.120** | **111.120** | **0** |
| `audit_event` | 20 | 20 | **0** |
| Hash da cadeia | `ab45bc2f240d7aae` | `ab45bc2f240d7aae` | **idêntico** |
| `copilot_conversation` | 1 | 1 | **0** |
| `copilot_message` | 2 | 2 | **0** |

**Nenhum dado alterado em nenhum dos dois bancos.**

### Sobre a ausência de persistência nova

A validação chamou `gerar_com_tools` **diretamente**, controlando os POSTs
manualmente — não pelo `CopilotGemini.conversar`. Isso foi **deliberado**: o
orquestrador dispararia o POST 2 automaticamente, e eu precisava poder parar
entre eles se a assinatura estivesse ausente.

**Consequência:** nenhuma conversa nova foi gravada. A camada de persistência já
havia sido validada na execução anterior (`copilot_conversation` +1,
`copilot_message` +2).

### Outros componentes

| Item | Estado |
|---|---|
| `.env` | **não alterado** (29/11 07:25) |
| Migrations | **nenhuma** |
| Porta 8000 | **não tocada** |
| Intelligence | **não alterado** |
| Relatórios | **não alterado** |
| Analyst | **não alterado** |
| Deploy | **nenhum** |
| Firecrawl / Resend / Devin | **0 chamadas** |

---

## 7. Critérios de aprovação

| # | Critério | Estado |
|---|---|---|
| 1 | Primeiro POST retorna `FunctionCall` válido | **PASS** |
| 2 | Assinatura original preservada | **PASS** |
| 3 | Segundo POST aceita assinatura e `functionResponse` | **PASS** — HTTP 200 |
| 4 | Gemini retorna resposta final coerente | **PASS** — números exatos |
| 5 | Nenhuma escrita indevida | **PASS** — Δ 0 em todas as tabelas de domínio |
| 6 | Nenhuma violação de segurança | **PASS** — ferramenta autorizada, read-only |

# `APROVADO EM PRODUÇÃO`

---

## 8. Estado dos quatro módulos Gemini

| Módulo | Estado | Evidência |
|---|---|---|
| **Analyst V1** | **APROVADO** | JSON completo, 787/448 tokens, STOP, status preservado |
| **Intelligence** | **APROVADO** | HTTP 200, JSON, 861 tokens, STOP |
| **Copilot** | **APROVADO** | **2 POST, functionCall + thoughtSignature + resposta** |
| **Relatórios** | **APROVADO** | HTTP 200, JSON + PDF, 1.111 tokens, STOP |

**Os quatro módulos Gemini estão validados em produção real.**

---

## 9. Limitações

| # | Limitação | Impacto |
|---|---|---|
| 1 | Validação usou 1 ferramenta de 6 | baixo — as outras usam o mesmo protocolo |
| 2 | Não exercitou chamadas paralelas em produção | baixo — coberto por teste offline |
| 3 | Não exercitou múltiplos turnos (>2 POST) | baixo — limite é 4, protocolo idêntico |
| 4 | Não persistiu conversa nesta execução | nenhum — validado antes |

### Sobre a limitação 1

`resumo_por_veredito` foi escolhida pelo modelo entre as 6 disponíveis. As demais
usam o mesmo `functionDeclarations` e o mesmo retorno — o protocolo é idêntico.
Testar cada uma consumiria 12 POST sem revelar nada novo.

---

## 10. Confirmações finais

- **Exatamente 2 POST** — nem um a mais
- **Zero retries**
- **Zero chamadas exploratórias**
- **Assinatura nunca exposta completa** — apenas prefixo de 24 chars no log
- **Bancos intactos** — hashes idênticos nos dois
- **Nenhuma ferramenta fora do registro executada**
- **Nenhuma escrita no banco**
- **Nenhuma alteração de código antes da validação**
