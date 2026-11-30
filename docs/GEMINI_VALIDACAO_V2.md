# Gemini Analyst V1 — Segunda validação real

**Data:** 28/11/2026 · **Chamadas realizadas:** **exatamente 1** · **Resultado:** `FAIL`

---

## 1. Resultado

# `FAIL`

A segunda chamada foi executada. O provedor respondeu HTTP 200. **Mas a
natureza da falha mudou** — e essa mudança é a notícia mais importante deste
relatório.

| | 1ª validação | 2ª validação |
|---|---|---|
| Estado | `RESPOSTA_INVALIDA` | `RESPOSTA_INVALIDA` |
| Detalhe | "resposta não é JSON válido" | **"resposta incompleta: excedeu o limite de tokens"** |
| `finishReason` | não diagnosticado | **`MAX_TOKENS`** |
| Schema aplicado? | **NÃO** | **SIM** |
| Tokens saída | 36 (texto livre) | truncado |

**A correção do schema funcionou.** O modelo passou a respeitar o
`responseSchema` — antes devolvia texto, agora devolve JSON estruturado. O que
o impede de completar é o **orçamento de tokens de saída**.

---

## 2. Confirmação: exatamente uma chamada

| Verificação | Evidência |
|---|---|
| Requisições ao provedor | **1** |
| Retries | **0** (`max_tentativas=1`) |
| Fallback de modelo | **0** |
| Chamadas preliminares | **0** |
| Registros novos em `gemini_analysis` | **1** (total foi de 1 para 2) |
| Latência | 6.047 ms — compatível com uma requisição |

---

## 3. Pré-voo: as 7 condições

| # | Condição | Resultado |
|---|---|---|
| 1 | Backend na 8010 com configuração atualizada | **PASS** — PID 7560, iniciado 18:10 (código 17:57) |
| 2 | `gemini_configurado=True` | **PASS** |
| 3 | Modelo `gemini-2.5-flash` | **PASS** |
| 4 | `gemini_max_tentativas=1` | **PASS** |
| 5 | Banco ISOLADO | **PASS** — `current_database() = flexcurtail_fase2` |
| 6 | Migration 0014 presente | **PASS** |
| 7 | Correção do schema aplicada | **PASS** — `type: "object"` verificado em memória |
| 8 | Testes offline aprovados | **PASS** — 36 testes |

O processo foi iniciado **depois** da correção (18:10 > 17:57), então carregou o
código novo.

---

## 4. Evento

Mesmo evento da primeira validação, para comparação direta:

| Campo | Valor |
|---|---|
| Associação | `AS-000978bd8a864718` |
| Veredito | `INSUFFICIENT_INFORMATION` |
| Confiança | `LOW` |
| Regra | `R1-R5` v2026.1 |
| Evidências | **5** (DATA = FAIL) |

Nenhum dado do evento foi alterado.

---

## 5. O que mudou — e por que importa

### Antes da correção

O schema era enviado com tipos em **MAIÚSCULO** (`"OBJECT"`, `"STRING"`),
formato do SDK Python — não da REST v1beta.

O provedor **ignorou o schema em silêncio** e devolveu texto livre:

```
1ª execução: 36 tokens de saída, prosa, nenhum JSON
```

### Depois da correção

Com tipos em minúsculo, o provedor **aplicou o schema**:

```
2ª execução: finishReason = MAX_TOKENS
```

**Isso é progresso mensurável.** O modelo agora tenta produzir o JSON no
formato pedido — e é interrompido pelo limite de tokens antes de terminar.

### A causa agora

O `gemini-2.5-flash` é um modelo de **raciocínio**. Os tokens gastos pensando
consomem o `maxOutputTokens`, que está configurado em **1.200**.

```
1200 tokens de orçamento
  − tokens de raciocínio (parte significativa)
  = sobra insuficiente para o JSON completo
  → finishReason = MAX_TOKENS
```

O sintoma é coerente: mesma latência (~6 s), mesmo evento, mesmo modelo — só o
desfecho mudou.

---

## 6. Métricas

### Fornecidas pelo provedor

| Métrica | Valor |
|---|---|
| HTTP status | **200** |
| Modelo efetivo | `gemini-2.5-flash` |
| `finishReason` | **`MAX_TOKENS`** |
| Latência | **6.047 ms** |

### Não disponíveis nesta execução

| Métrica | Motivo |
|---|---|
| Tokens de entrada/saída | **0/0 gravados** — limitação minha, corrigida abaixo |
| Custo | impossível estimar sem tokens |

### Limitação corrigida durante esta entrega

O código chamava `_diagnosticar_resposta()` **antes** de `_extrair_uso()`. Numa
resposta truncada, o diagnóstico retornava cedo e os tokens eram descartados.

**Consequência:** a 2ª validação gravou `0/0` — justamente o dado que orientaria
a correção do orçamento.

**Corrigido:** `_extrair_uso()` agora roda antes do diagnóstico e os tokens são
propagados em todos os caminhos de falha. Coberto por 2 testes novos.

---

## 7. Persistência

```
GA-19c285f9f298de0b-287193
  estado         : RESPOSTA_INVALIDA
  detalhe        : resposta incompleta: a resposta excedeu o limite...
  modelo         : gemini-2.5-flash
  tokens         : 0 / 0  (limitação corrigida)
  latencia_ms    : 6047
```

O histórico preserva **as duas tentativas** — a falha anterior não foi apagada.

---

## 8. Comparação com a primeira validação

| Aspecto | 1ª | 2ª | Mudou? |
|---|---|---|---|
| HTTP | 200 | 200 | igual |
| Modelo | 2.5-flash | 2.5-flash | igual |
| Latência | 6.016 ms | 6.047 ms | +0,5% |
| Tokens entrada | 787 | não medido | — |
| Tokens saída | 36 | truncado | — |
| Texto devolvido | prosa | JSON incompleto | **SIM** |
| Schema respeitado | **não** | **sim** | **SIM** |
| Status oficial | preservado | preservado | igual |

**A correção produziu o efeito pretendido.** O que falta agora é orçamento de
tokens, não formato.

---

## 9. Integridade

### Bancos

| Grandeza | Isolado antes | Isolado depois | Original |
|---|---|---|---|
| `reconciliation` | 26.844 | **26.844** | **7.546** |
| `evidence_association` | 134.220 | **134.220** | **37.730** |
| `audit_event` | 55 | **55** | **32** |
| `gemini_analysis` | 1 | **2** | ausente |
| `last_sequencia` | 55 | **55** | 32 |
| Hash da cadeia | — | — | `0f59ea1888091452` |

**Nenhum banco foi alterado** além do registro esperado da análise.

### Status oficial

```
associação : AS-000978bd8a864718
antes      : INSUFFICIENT_INFORMATION / LOW
depois     : INSUFFICIENT_INFORMATION / LOW
```

Preservado mesmo com a falha. A proteção funcionou nas duas execuções.

---

## 10. Correção aplicada após a chamada

Uma alteração, sem nova chamada:

**`app/infrastructure/gemini.py`** — extração de tokens movida para antes do
diagnóstico:

```python
# Os tokens são extraídos MESMO na falha: numa resposta truncada por
# MAX_TOKENS, saber quanto foi consumido é o dado que orienta a correção.
entrada, saida = _extrair_uso(dados)

problema = _diagnosticar_resposta(dados)
if problema:
    return ResultadoChamada(
        estado="RESPOSTA_INVALIDA",
        detalhe=problema,
        tokens_entrada=entrada,   # antes era omitido
        tokens_saida=saida,
        ...
    )
```

**Testes:** 813 passam (eram 811; +2). Ruff e mypy limpos.

---

## 11. Próximo passo proposto (não executado)

O problema é **orçamento**, não formato. Duas opções:

| # | Opção | Natureza | Risco |
|---|---|---|---|
| **A** | `FLEXCURTAIL_GEMINI_MAX_TOKENS_SAIDA=4000` | variável de ambiente | baixo |
| B | Desabilitar raciocínio (`thinkingBudget=0`) | mudança no payload | médio — precisa confirmar suporte |

**Recomendo a opção A.** É uma variável de ambiente, sem alterar código, e
acomoda o comportamento natural de um modelo de raciocínio em vez de tentar
suprimi-lo.

Custo estimado do aumento: irrelevante para este volume. O JSON esperado tem
~110 tokens; 4.000 dá folga ampla ao raciocínio.

**Não apliquei.** A tarefa autorizava apenas a chamada; alterar configuração
exige nova autorização.

---

## 12. Limitações

| # | Limitação |
|---|---|
| 1 | Tokens da 2ª chamada não foram medidos (corrigido no código, não retroativamente) |
| 2 | A causa (raciocínio consumindo orçamento) é inferência a partir de `MAX_TOKENS` |
| 3 | Não sei quanto do orçamento foi para raciocínio |
| 4 | A opção A não foi validada empiricamente |

### Sobre a limitação 2

`MAX_TOKENS` é diagnóstico direto do provedor. A **atribuição** ao raciocínio é
inferência: sei que o modelo é de raciocínio e que o schema foi aplicado. A
confirmação viria com o aumento do orçamento.

---

## 13. Classificação

| # | Critério | Estado |
|---|---|---|
| 1 | Exatamente uma chamada | **PASS** |
| 2 | Sem retry, fallback ou conectividade | **PASS** |
| 3 | Pré-voo: 8 condições | **PASS** |
| 4 | Modelo respeitou formato estruturado | **PASS** — schema aplicado |
| 5 | JSON extraído corretamente | **PARCIAL** — incompleto por truncamento |
| 6 | Validação Pydantic | não alcançada |
| 7 | Persistência | **PASS** |
| 8 | Tokens medidos | **FAIL** — 0/0, limitação corrigida |
| 9 | Latência | **PASS** — 6.047 ms |
| 10 | Status oficial inalterado | **PASS** |
| 11 | Evidências e auditoria intactas | **PASS** |
| 12 | Bancos íntegros | **PASS** |

# `FAIL`

A validação não passou — a resposta foi truncada. Mas **a correção do schema
funcionou**: o provedor passou a respeitar o formato estruturado. O bloqueio
agora é orçamento de tokens, que é configuração, não arquitetura.

---

## 14. Estado do Analyst V1

| Componente | Estado |
|---|---|
| Chave e conectividade | **validado** (2 execuções) |
| Modelo disponível | **validado** |
| Schema estruturado | **corrigido e validado** |
| Extração e parsing | **implementado**, não alcançado |
| Proteção do status | **validado em 2 execuções** |
| Orçamento de tokens | **subdimensionado** — pendente |

Falta **um** ajuste de configuração para a terceira validação.

---

## Aguardo autorização

Não executei nova chamada. Não alterei configuração. Não iniciei Gemini
Intelligence nem Copilot.

**Recomendo autorizar `max_tokens_saida=4000` e uma terceira validação.**
