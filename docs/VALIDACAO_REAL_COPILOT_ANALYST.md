# Validação real — Copilot e Analyst

**Data:** 29/11/2026 · **Chamadas realizadas:** **3 de 3** · **Modelo:** `gemini-3.5-flash-lite`

---

## 1. Tabela obrigatória

| Campo | Copilot | Analyst |
|---|---|---|
| **Chamadas autorizadas** | 2 POST | 1 |
| **Chamadas realizadas** | **2** | **1** |
| **Status HTTP** | 200 · **400** | **200** |
| **Modelo** | `gemini-3.5-flash-lite` | `gemini-3.5-flash-lite` |
| **JSON** | n/a (Function Calling) | **completo e válido** |
| **Parser** | parcial (FC aceito, retorno rejeitado) | **aprovado** |
| **Function Calling** | `functionCall` **OK**; retorno **400** | não aplicável |
| **Tokens de entrada** | 755 (POST 1) | **787** |
| **Tokens de saída** | 14 (POST 1) | **448** |
| **finishReason** | **STOP** (POST 1) · n/a (POST 2) | **STOP** |
| **Persistência** | conversa + 2 mensagens | **1 análise** gravada |
| **Aprovação** | **APROVADO** *(após correção — ver VALIDACAO_FINAL_COPILOT.md)* | **APROVADO** |

---

## 2. Analyst — APROVADO

### A chamada

| Métrica | Valor |
|---|---|
| Horário UTC | 29/11/2026, 13:5x |
| Endpoint | `POST .../models/gemini-3.5-flash-lite:generateContent` |
| **HTTP** | **200** |
| **`finishReason`** | **STOP** |
| `promptFeedback` | ausente |
| `promptTokenCount` | **787** |
| `candidatesTokenCount` | **448** |
| `totalTokenCount` | **1.235** |
| Duração | 2,91 s (provedor) / 3,02 s (total) |
| Texto recebido | 1.384 chars |
| POSTs | **1** |

### JSON e parser

| Verificação | Resultado |
|---|---|
| Parseável | **SIM** |
| É objeto | **SIM** |
| Campos presentes | `resumo`, `interpretacao`, `inconsistencias`, `hipoteses`, `nao_verificado`, `recomendacoes`, `informacoes_adicionais` |
| Obrigatórios (`resumo`, `interpretacao`) | **todos presentes** |
| Faltando | **(nenhum)** |

**Os 7 campos do schema foram preenchidos.** Nenhum truncamento.

### Coerência da análise

O conteúdo gerado corresponde exatamente aos dados enviados:

> **resumo:** "Reconciliação para o evento EVT-9e7cea51966645bcb147 resultou em veredito oficial INSUFFICIENT_INFORMATION com confiança LOW devido a falha na evidência de dados."

> **interpretacao:** "As evidências de identificador, período, unidade e semântica passaram com sucesso, mas a evidência de dados falhou porque a energia restringida declarada é igual a zero, sendo exigido um valor maior que zero."

| Fato real (banco) | Mencionado pela IA |
|---|---|
| Veredito `INSUFFICIENT_INFORMATION` | **SIM** |
| Confiança `LOW` | **SIM** |
| 4 evidências PASS | **SIM** |
| `DATA` em FAIL | **SIM** |
| Energia = 0,000000 MWh | **SIM** |
| Usina "Conj. Pedra Branca" | **SIM** (na recomendação) |

**A IA não inventou nada.** Cita o evento, o veredito e a causa corretos.

### Integridade

| Verificação | Antes | Depois | Estado |
|---|---|---|---|
| `audit_event` | 20 | 20 | **inalterado** |
| **`veredito`** | `INSUFFICIENT_INFORMATION` | `INSUFFICIENT_INFORMATION` | **preservado** |
| **Evidências da associação** | 5 | 5 | **preservado** |
| `gemini_analysis` | 0 | **1** | +1 (esperado) |

**Registro persistido:**

```
GA-19c285f9f298de0b-139402
estado         : CONCLUIDA
modelo         : gemini-3.5-flash-lite
tokens         : 787 / 448
latência       : 2.907 ms
```

### Comparação histórica

| Tentativa | Modelo | Resultado |
|---|---|---|
| 1 (28/11) | 2.5-flash | `RESPOSTA_INVALIDA` — schema maiúsculo |
| 2 (28/11) | 2.5-flash | `MAX_TOKENS` — orçamento 1.200 |
| 3 (29/11) | 2.5-flash | HTTP 404 — modelo descontinuado |
| **4 (hoje)** | **3.5-flash-lite** | **APROVADO** — JSON completo, STOP |

**Quatro tentativas, três causas distintas, uma aprovação.** As correções de
schema, orçamento e migração de modelo eram todas necessárias.

---

## 3. Copilot — REPROVADO (com avanço real)

### POST 1 — `functionCall` ACEITO

| Métrica | Valor |
|---|---|
| **HTTP** | **200** |
| **`finishReason`** | **STOP** |
| Roles enviados | `["user"]` |
| `promptTokenCount` | **755** |
| `candidatesTokenCount` | **14** |
| **`functionCall`** | `{"name": "resumo_por_veredito", "args": {}, "id": "call_4802132461963817651"}` |

**O `functionDeclarations` funcionou.** O modelo escolheu a ferramenta correta
entre as seis, com argumentos vazios válidos.

**A ferramenta executou:**

```
resumo_por_veredito | sucesso=True | linhas=1
```

Somente leitura. Nenhuma escrita.

### POST 2 — HTTP 400

| Métrica | Valor |
|---|---|
| **HTTP** | **400** |
| Roles enviados | `["user", "model", "user"]` |
| `functionResponse` enviado | **SIM** |
| `finishReason` | n/a |
| Tokens | n/a (rejeitado antes de gerar) |

**Mensagem completa:**

```json
{
  "code": 400,
  "status": "INVALID_ARGUMENT",
  "message": "Function call is missing a thought_signature in functionCall
              parts. This is required for tools to work correctly, and
              missing thought_signature may lead to degraded model
              performance. Additional data, function call
              `default_api:resumo_por_veredito`, position 2.
              Please refer to https://aistudio.google.com/docs/thought-signatures"
}
```

### O que a correção anterior resolveu

A validação anterior falhou com:

```
Role 'function' is not supported. Please use a valid role: user, model.
```

**Esse erro desapareceu.** O `role: "user"` foi **aceito** — os roles enviados
foram `["user", "model", "user"]` e a API não reclamou deles. A correção está
**confirmada**.

### A nova causa raiz

O Gemini 3 introduziu **`thought_signature`**: um campo opaco que acompanha
cada `functionCall` e deve ser devolvido **intacto** no turno seguinte. Ele
carrega o contexto de raciocínio da chamada.

**O código atual o descarta.** Em `gemini_tools.py`:

```python
def turno_modelo(resposta: RespostaComTools) -> dict[str, Any]:
    return {
        "role": "model",
        "parts": [
            {
                "functionCall": {
                    "name": c.nome,
                    "args": c.argumentos,
                }
            }   # <-- thought_signature NÃO é copiado
            for c in resposta.chamadas
        ],
    }
```

`_extrair_chamadas` também não o captura — só lê `name` e `args`.

### Impacto

| Item | Estado |
|---|---|
| Function Calling (seleção) | **funciona** |
| Execução da ferramenta | **funciona** |
| Protocolo de retorno (`role`) | **corrigido** |
| Continuação após `functionResponse` | **bloqueada** por `thought_signature` |

### Correção necessária (não aplicada)

1. `_extrair_chamadas` capturar `thoughtSignature` de cada `functionCall`
2. `ChamadaFerramenta` ganhar campo `thought_signature`
3. `turno_modelo` copiá-lo **verbatim** no `functionCall` reconstruído

**Não implementei** porque exigiria revalidação — e isso consumiria chamadas
não autorizadas nesta tarefa.

---

## 4. Chamadas realizadas

| # | Módulo | POST | HTTP | Resultado |
|---|---|---|---|---|
| 1 | Copilot | 1/2 | **200** | `functionCall` válido |
| 2 | Copilot | 2/2 | **400** | `thought_signature` ausente |
| 3 | Analyst | 1/1 | **200** | **JSON completo** |

**Total: 3 de 3 autorizadas.** Nenhuma excedida.

### Retries

| Módulo | Retries |
|---|---|
| Copilot | **0** |
| Analyst | **0** |

`max_tentativas=1` nos dois. Nenhuma repetição após o 400.

### Chamadas NÃO realizadas

| Chamada | Razão |
|---|---|
| 3ª tentativa do Copilot | limite autorizado = 2 |
| Intelligence | proibido nesta tarefa |
| Relatórios | proibido nesta tarefa |
| Firecrawl / Resend / Devin | proibido |
| Diagnóstico do `thought_signature` | exigiria chamada extra |

---

## 5. Integridade

### Banco original

| Grandeza | Valor | Baseline |
|---|---|---|
| `event` | 222.096 | 222.096 ✅ |
| `reconciliation` | **7.546** | 7.546 ✅ |
| `evidence_association` | 37.730 | 37.730 ✅ |
| `audit_event` | 32 | 32 ✅ |
| Hash da cadeia | `0f59ea1888091452` | **idêntico** ✅ |

**Não tocado.** Nenhuma migration, nenhuma escrita.

### Banco isolado

| Tabela | Antes | Depois | Δ |
|---|---|---|---|
| `event` | 222.096 | 222.096 | 0 |
| `reconciliation` | 22.224 | 22.224 | **0** |
| `evidence_association` | 111.120 | 111.120 | **0** |
| `audit_event` | 20 | 20 | **0** |
| `gemini_analysis` | 0 | **1** | +1 (Analyst) |
| `copilot_conversation` | 0 | **1** | +1 (Copilot) |
| `copilot_message` | 0 | **2** | +2 (pergunta + resposta) |
| `report` | 0 | 0 | 0 |
| `gemini_intelligence` | 0 | 0 | 0 |

**Nenhum dado de domínio alterado.** Só as tabelas derivadas de IA cresceram,
como esperado.

### Configuração

| Item | Estado |
|---|---|
| `.env` | **não alterado** (29/11 07:25, antes desta tarefa) |
| API Key | não exibida, não alterada |
| Porta 8000 | não tocada |
| Migrations | nenhuma |
| Deploy | nenhum |

### Intelligence e Relatórios

| Módulo | Estado |
|---|---|
| Intelligence | **não alterado** — `gemini_intelligence` com 0 registros |
| Relatórios | **não alterado** — `report` com 0 registros |

Nenhum arquivo de código dos dois foi modificado.

---

## 6. Erros encontrados

| # | Erro | Camada | Corrigido |
|---|---|---|---|
| 1 | `role: "function"` rejeitado | protocolo REST | **SIM** (validação anterior) |
| 2 | `thought_signature` ausente | protocolo Gemini 3 | **NÃO** — exige revalidação |

### Por que o erro 2 não foi previsto

Nenhuma documentação consultada anteriormente mencionava `thought_signature`.
A migração foi baseada na página do modelo 3.5 Flash-Lite, que lista
"Function calling: suportado" sem detalhar esse requisito.

**É um requisito novo do Gemini 3.** Só uma chamada real o revelaria — o que
justifica a validação real ter sido feita.

---

## 7. Estado final

| Módulo | Estado | Detalhe |
|---|---|---|
| **Analyst** | **APROVADO** | JSON completo, parser OK, status preservado, tokens dentro do orçamento |
| **Copilot** | **REPROVADO** | FC seleciona e executa; continuação bloqueada por `thought_signature` |
| Intelligence | **APROVADO** *(anterior)* | preservado, não revalidado |
| Relatórios | **APROVADO** *(anterior)* | preservado, não revalidado |

### O que está pronto

- **Analyst V1** — validado ponta a ponta em produção
- **Intelligence** — validado em produção
- **Relatórios** — validado em produção

### O que continua bloqueado

- **Copilot** — a continuação após `functionResponse` exige `thought_signature`

---

## 8. Próxima autorização necessária

| # | Ação | Chamadas |
|---|---|---|
| 1 | Implementar captura e propagação de `thought_signature` | 0 (offline) |
| 2 | Revalidar o Copilot | **até 2 POST** |

A correção é bem delimitada:

| Arquivo | Mudança |
|---|---|
| `gemini_tools.py :: _extrair_chamadas` | ler `thoughtSignature` |
| `gemini_tools.py :: ChamadaFerramenta` | novo campo `thought_signature: str \| None` |
| `gemini_tools.py :: turno_modelo` | incluir `thoughtSignature` quando presente |

Três alterações, todas em um arquivo.

**Não implementei** porque a tarefa diz explicitamente: *"não tentar corrigir
automaticamente falhas que exijam novas chamadas ao Gemini"*. A correção
precisa de revalidação, e a autorização era de 3 chamadas — já consumidas.

---

## 9. Comparação com as tentativas anteriores

| Tentativa | Módulo | Falha | Camada |
|---|---|---|---|
| 1 | Analyst | schema maiúsculo | contrato |
| 2 | Analyst | `MAX_TOKENS` | orçamento |
| 3 | Analyst | HTTP 404 | modelo |
| 4 | Copilot | `role: "function"` | protocolo |
| **5 (hoje)** | **Copilot** | **`thought_signature`** | **protocolo Gemini 3** |
| **6 (hoje)** | **Analyst** | — | **APROVADO** |

**Cada falha foi de uma camada diferente.** Foi preciso chegar à sexta chamada
real para obter uma aprovação completa.

---

## 10. Confirmações finais

- **3 chamadas realizadas**, exatamente o autorizado
- **0 retries** em todas
- **Nenhuma chamada de diagnóstico** além das autorizadas
- **Nenhuma credencial exposta**
- **Banco original intacto** — hash idêntico
- **Nenhum dado de domínio alterado** no isolado
- **Intelligence e Relatórios não tocados**
- **Nenhuma correção aplicada para "fazer passar"** — o erro do Copilot foi
  documentado, não contornado

---

## 11. Atualização — Copilot APROVADO (29/11, 14:12 UTC)

O Copilot foi revalidado após a correção de `thoughtSignature` e **aprovado**.

| Métrica | Valor |
|---|---|
| POST realizados | **2** |
| POST 1 | **HTTP 200**, `STOP`, 574/14 tokens, `functionCall` válido |
| `thoughtSignature` | **presente** — 204 chars, reenviada idêntica |
| POST 2 | **HTTP 200**, `STOP`, 739/78 tokens |
| Resposta final | 200 chars, números exatos (22.224 / 17.496 / 4.728) |
| Escritas indevidas | **0** |

**A causa do 400 anterior era o descarte de `thoughtSignature` na reconstrução
da part.** Corrigido com reenvio verbatim da parte original.

Detalhes em [`VALIDACAO_FINAL_COPILOT.md`](./VALIDACAO_FINAL_COPILOT.md).

### Estado atual dos quatro módulos

| Módulo | Estado |
|---|---|
| Analyst V1 | **APROVADO** |
| Intelligence | **APROVADO** |
| Copilot | **APROVADO** |
| Relatórios | **APROVADO** |