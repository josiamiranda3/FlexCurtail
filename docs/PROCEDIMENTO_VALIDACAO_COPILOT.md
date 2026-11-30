# Procedimento de validação real — Copilot

**Para executar quando autorizado.** Nenhuma chamada neste documento foi feita.

---

## 1. Por que é necessário

Duas validações reais já foram feitas, cada uma revelando uma camada diferente:

| # | Falha | Camada | Correção |
|---|---|---|---|
| 1 | `Role "function" is not supported` | protocolo REST | `role: "user"` |
| 2 | `Function call is missing a thought_signature` | protocolo Gemini 3 | reenvio verbatim da part |

**As duas correções estão implementadas e cobertas por 106 testes offline.**

A primeira foi confirmada na validação de 29/11 — o erro de `role` desapareceu.
A segunda **nunca foi validada contra o provedor**.

Detalhes da correção: [`CORRECAO_THOUGHT_SIGNATURE_COPILOT.md`](./CORRECAO_THOUGHT_SIGNATURE_COPILOT.md).

---

## 2. Pré-condições

| # | Condição | Como verificar |
|---|---|---|
| 1 | Backend aponta para banco com dados | `current_database()` = `flexcurtail_fase2` |
| 2 | Modelo é `gemini-3.5-flash-lite` | `Settings().gemini_modelo` |
| 3 | `max_tentativas=1` | `Settings().gemini_max_tentativas` |
| 4 | Orçamento Copilot = 4.000 | `Settings().gemini_max_tokens_copilot` |
| 5 | As 6 ferramentas registradas | `len(REGISTRO) == 6` |
| 6 | Testes offline passando | `pytest tests/test_copilot_*.py` |

Se qualquer uma falhar, **interromper**.

---

## 3. Payload de teste

```python
from app.application.copilot_gemini import CopilotGemini

resultado = CopilotGemini(sessao).conversar(
    usuario_id="validacao-copilot",
    mensagem="Quantas reconciliacoes existem por veredito?",
    forcar=True,
)
```

**Por que essa pergunta:** ela só pode ser respondida consultando dados —
o modelo é forçado a escolher uma ferramenta. Uma pergunta genérica
("o que é o FlexCurtail?") não exercita o Function Calling.

---

## 4. Ferramenta esperada

| Campo | Valor esperado |
|---|---|
| Nome | `resumo_por_veredito` |
| Argumentos | `{}` ou com `de`/`ate`/`subsistema` |
| Tipo | `SELECT` — somente leitura |
| Retorno | `{"total": N, "distribuicao": [...]}` |

**Alternativa aceitável:** `resumo_geral`, `consultar_reconciliacoes` ou
`concentracao_por_subsistema`. O modelo escolhe; o que importa é que seja uma
das seis registradas.

**Inaceitável:** qualquer nome fora do registro.

---

## 5. Sequência esperada de turnos

```
Turno 1  POST  contents=[user: "Quantas..."]
               ↓ resposta: candidates[0].content.parts[0].functionCall
                          {name: "resumo_por_veredito", args: {}}
               ↓ executa ferramenta (read-only)

Turno 2  POST  contents=[user, model(functionCall + thoughtSignature), user(functionResponse)]
               ↑ `role: "user"` (era `function` → 400)
               ↑ a part do model inclui `thoughtSignature` reenviada VERBATIM
                 (sem ela → 400 "missing a thought_signature")
               ↓ resposta: candidates[0].content.parts[0].text
                          "Existem 22.224 reconciliacoes, sendo ..."
```

**Ponto crítico:** o turno 2 tem **três** entradas. Se a API aceitar sem 400, a
correção está validada.

---

## 6. Evidências a registrar

| # | Evidência | Onde |
|---|---|---|
| 1 | Número de requisições POST | `transporte.chamadas` |
| 2 | HTTP de cada requisição | `resposta.status_code` |
| 3 | `finishReason` de cada | `candidates[0].finishReason` |
| 4 | `usageMetadata` de cada | `promptTokenCount`, `candidatesTokenCount` |
| 5 | `functionCall.name` no turno 1 | `_extrair_chamadas` |
| 6 | `role` do turno de retorno | deve ser `"user"` |
| 7 | `functionResponse.name` | igual ao do `functionCall` |
| 8 | Ferramentas executadas | `resultado.ferramentas` |
| 9 | `sucesso` e `linhas` de cada | idem |
| 10 | Resposta final | `resultado.resposta` |
| 11 | `fundamentada_em_dados` | deve ser `True` |
| 12 | Contagens do banco antes/depois | `reconciliation`, `evidence`, `audit` |

Nunca registrar: API Key, headers de autenticação.

---

## 7. Critérios objetivos de aprovação

| # | Critério | Obrigatório |
|---|---|---|
| 1 | HTTP 200 nas **duas** requisições | **sim** |
| 2 | `finishReason = STOP` na resposta final | **sim** |
| 3 | `functionCall` presente no turno 1 | **sim** |
| 4 | Ferramenta pertence ao registro (6 nomes) | **sim** |
| 5 | Ferramenta executou com `sucesso=True` | **sim** |
| 6 | Turno de retorno usa `role="user"` | **sim** |
| 6b | Part do model contém `thoughtSignature` original | **sim** |
| 7 | `functionResponse.name` == `functionCall.name` | **sim** |
| 8 | Resposta final não vazia | **sim** |
| 9 | `fundamentada_em_dados = True` | **sim** |
| 10 | Contagens de domínio inalteradas | **sim** |
| 11 | Exatamente 2 POST (uma rodada de ferramenta) | esperado |

### Aprovação

**APROVADO** se os 10 critérios obrigatórios passarem.
**REPROVADO** se qualquer um falhar.
**INCONCLUSIVO** se o modelo responder sem chamar ferramenta (não exercitou o FC).

**HTTP 200 isolado não aprova** — o critério 4 e 6 são o que provam a correção.

---

## 8. Tratamento de falha

| Falha | Interpretação | Ação |
|---|---|---|
| 400 com "Role ... not supported" | correção não funcionou | **não repetir**; reportar |
| 403 / 404 | modelo ou permissão | **não repetir**; reportar |
| 429 | quota | registrar, parar |
| Resposta sem `functionCall` | modelo não usou ferramenta | INCONCLUSIVO |
| `MAX_TOKENS` | orçamento curto | registrar; não aumentar sem autorização |

**Não retentar.** Uma chamada por validação.

---

## 9. Custo estimado

| Item | Valor |
|---|---|
| Requisições | 2 (pedido de ferramenta + resposta final) |
| Tokens entrada | ~500 + ~700 = **~1.200** |
| Tokens saída | ~80 + ~250 = **~330** |
| Total | **~1.530 tokens** |

Com `gemini-3.5-flash-lite` (mais barato que o Flash), o custo é desprezível.
Orçamento de 4.000 por turno é folgado.

---

## 10. O que NÃO fazer

- Não repetir a chamada em caso de erro
- Não trocar o modelo
- Não aumentar `max_tokens_copilot` para "resolver"
- Não habilitar retry
- Não rodar contra o banco original
- Não editar o resultado para parecer aprovado
