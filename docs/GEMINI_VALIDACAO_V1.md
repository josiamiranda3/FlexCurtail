# Gemini Analyst V1 — Primeira validação real

**Data:** 28/11/2026 · **Chamadas realizadas:** **exatamente 1** · **Resultado:** `FAIL`

---

## 1. Resultado

# `FAIL`

A chamada foi executada e o provedor respondeu **HTTP 200** — a chave é válida,
o modelo existe, a conectividade funciona. Mas a resposta **não passou na
validação de schema**: o modelo devolveu texto, não JSON.

O sistema reagiu corretamente: registrou `RESPOSTA_INVALIDA`, preservou o status
oficial e **não fez nova tentativa**.

---

## 2. Confirmação: exatamente uma chamada

| Verificação | Evidência |
|---|---|
| Requisições ao provedor | **1** |
| Retries | **0** (`max_tentativas=1`) |
| Fallback de modelo | **0** (não existe no código) |
| Chamadas de conectividade prévias | **0** |
| Registros em `gemini_analysis` | **1** |
| Tokens de entrada consumidos | **787** (uma única vez) |

O consumo de 787 tokens de entrada é a prova material: uma segunda chamada
teria dobrado esse valor.

---

## 3. Pré-voo: as 7 condições exigidas

| # | Condição | Resultado |
|---|---|---|
| 1 | Backend ativo na 8010 | **PASS** — PID 24584 |
| 2 | `gemini_configurado=True` | **PASS** |
| 3 | Modelo `gemini-2.5-flash` | **PASS** |
| 4 | `gemini_max_tentativas=1` | **PASS** |
| 5 | Banco ISOLADO | **PASS** — `current_database() = flexcurtail_fase2` |
| 6 | Tabela `gemini_analysis` existe | **PASS** |
| 7 | Sem alterações pendentes | **PASS** — `.env` 15:24, processo 15:27 |

O processo da 8010 iniciou **3 minutos depois** da gravação do `.env`, então
carregou a configuração nova.

---

## 4. Evento utilizado

| Campo | Valor |
|---|---|
| Associação | `AS-000978bd8a864718` |
| Veredito | `INSUFFICIENT_INFORMATION` |
| Confiança | `LOW` |
| Regra | `R1-R5` v2026.1 |
| Evidências | **5** (IDENTIFIER, PERIOD, UNIT, SEMANTICS = PASS; **DATA = FAIL**) |

**Por que este evento:** tem as cinco evidências completas e uma falha real e
específica. É o caso que mais testa a proteção do status — a IA tende a
"concluir" que deveria ser associado, e o sistema precisa impedir isso.

**Confirmação de isolamento:** a associação retorna `0` no banco original.
Pertence exclusivamente ao isolado.

Nenhum dado foi alterado para preparar o teste.

---

## 5. Métricas da chamada

### Medidas (informadas pelo provedor)

| Métrica | Valor |
|---|---|
| HTTP status | **200** |
| Modelo efetivo | `gemini-2.5-flash` |
| Tokens de entrada | **787** |
| Tokens de saída | **36** |
| Tokens totais | **823** |
| Latência reportada | **6.016 ms** |
| Latência total medida (cliente) | **6,09 s** |
| `cache_hit` | `false` |

### Estimadas

| Métrica | Valor | Natureza |
|---|---|---|
| Custo entrada | US$ 0,000236 | **estimativa** (787 × 0,30/1M) |
| Custo saída | US$ 0,000090 | **estimativa** (36 × 2,50/1M) |
| **Custo total** | **~US$ 0,00033** | **estimativa** — não é cobrança real |

Os preços unitários vêm de `gemini_custo_entrada_por_milhao=0.30` e
`gemini_custo_saida_por_milhao=2.50`, que são referências configuradas, não
valores faturados.

---

## 6. O que funcionou

Estes pontos foram validados em produção pela primeira vez:

| Componente | Estado |
|---|---|
| Chave Gemini aceita pelo provedor | **OK** — HTTP 200 |
| Modelo `gemini-2.5-flash` disponível | **OK** |
| Conectividade e TLS | **OK** |
| Contexto montado e enviado | **OK** — 787 tokens |
| Uma única tentativa, sem retry | **OK** |
| Persistência em `gemini_analysis` | **OK** — 1 registro |
| Estado tipado, não booleano | **OK** — `RESPOSTA_INVALIDA` |
| **Status oficial preservado** | **OK** — segue `INSUFFICIENT_INFORMATION` |
| Evidências intactas | **OK** — 5 antes, 5 depois |
| Auditoria intacta | **OK** — 55 antes, 55 depois |
| Banco original intocado | **OK** — 222.096 / 7.546 / 37.730 / 32 |

---

## 7. O que falhou

### Sintoma

`estado = RESPOSTA_INVALIDA`, `detalhe = "resposta do modelo nao e JSON valido"`.

### Diagnóstico

| Dado | Interpretação |
|---|---|
| HTTP 200 | Não foi erro de autenticação, cota ou modelo |
| 36 tokens de saída | Resposta **curta** — não foi truncamento (limite 1.200) |
| `_extrair_texto()` devolveu algo | Havia texto em `candidates[0].content.parts` |
| `json.loads()` falhou nesse texto | O texto **não era JSON** |

**Conclusão: o modelo respondeu prosa, não JSON.**

### Causa mais provável

O `SCHEMA_RESPOSTA` inclui `propertyOrdering`:

```python
"propertyOrdering": ["resumo", "interpretacao", ...]
```

Esse campo pertence ao **SDK Python** (`google-genai`). Na **API REST v1beta**,
ele não é reconhecido. Há duas possibilidades:

1. O provedor ignorou o `responseSchema` inteiro e devolveu texto livre.
2. O provedor aplicou o schema parcialmente, com formato inesperado.

A hipótese 1 é a mais consistente com 36 tokens de saída sem JSON.

### Limitação que impediu o diagnóstico definitivo

**Meu código não preservou o texto bruto do modelo.** O `detalhe` dizia apenas
"não é JSON válido" — sem o conteúdo, era impossível distinguir prosa de JSON
truncado ou de bloco markdown.

**Corrigido nesta entrega:** o `detalhe` agora guarda os primeiros 800
caracteres do que o modelo devolveu. Uma próxima validação terá a evidência.

Essa correção **não** foi validada em chamada real (não faria outra). Está
coberta por teste unitário.

---

## 8. Integridade

### Antes e depois

| Grandeza | Isolado antes | Isolado depois | Δ |
|---|---|---|---|
| `event` | 222.096 | 222.096 | 0 |
| `reconciliation` | 26.844 | 26.844 | 0 |
| `evidence_association` | 134.220 | 134.220 | 0 |
| `audit_event` | 55 | 55 | 0 |
| `gemini_analysis` | 0 | **1** | +1 (esperado) |
| `last_sequencia` | 55 | 55 | 0 |

| Grandeza | Original antes | Original depois | Δ |
|---|---|---|---|
| `event` | 222.096 | 222.096 | 0 |
| `reconciliation` | 7.546 | 7.546 | 0 |
| `evidence_association` | 37.730 | 37.730 | 0 |
| `audit_event` | 32 | 32 | 0 |
| `gemini_analysis` | ausente | **ausente** | 0 |
| Hash da cadeia | `0f59ea1888091452` | `0f59ea1888091452` | **idêntico** |

**O banco original não foi tocado.** O hash da cadeia de auditoria é a prova
criptográfica.

### Status oficial

```
associação : AS-000978bd8a864718
antes      : INSUFFICIENT_INFORMATION / LOW
depois     : INSUFFICIENT_INFORMATION / LOW
inalterado : SIM
```

Mesmo com a resposta inválida, o status permaneceu o do motor determinístico.
A proteção funcionou.

---

## 9. Registro persistido

| Campo | Valor |
|---|---|
| `id` | `GA-19c285f9f298de0b-1498358` |
| `associacao_id` | `AS-000978bd8a864718` |
| `estado` | `RESPOSTA_INVALIDA` |
| `modelo` | `gemini-2.5-flash` |
| `versao_prompt` | `analyst-v1` |
| `tokens_entrada` | 787 |
| `tokens_saida` | 36 |
| `latencia_ms` | 6.016 |
| `solicitante_id` | `validacao-v1` |

A análise foi gravada com o estado da falha — o histórico não esconde tentativas
malsucedidas.

---

## 10. Tratamento aplicado

Conforme o protocolo:

| Regra | Cumprida |
|---|---|
| Interromper imediatamente | **SIM** — uma chamada, parou |
| Não repetir | **SIM** |
| Não trocar o modelo | **SIM** |
| Não alterar a chave | **SIM** |
| Não aplicar migrations | **SIM** |
| Não modificar o banco original | **SIM** |
| Não reiniciar a porta 8000 | **SIM** |
| Não alterar o frontend | **SIM** |
| Apresentar erro sem revelar credencial | **SIM** |

---

## 11. Correção aplicada após o diagnóstico

Uma alteração, sem nova chamada:

**`app/application/analise_gemini.py`** — em `RESPOSTA_INVALIDA`, o `detalhe`
passa a incluir até 800 caracteres do texto recebido.

```python
amostra = (resultado.texto or "")[:800]
detalhe=f"resposta do modelo nao e JSON valido. Trecho recebido: {amostra!r}"
```

Motivo: sem o texto bruto, cada falha de schema exige uma nova chamada para
diagnosticar — o oposto do controle de requisições que o projeto exige.

Verificado: ruff, mypy e **775 testes** passam.

---

## 12. Próximos passos sugeridos (não executados)

Nenhum foi executado. Todos exigem autorização.

| # | Ação proposta | Requer chamada? |
|---|---|---|
| 1 | Remover `propertyOrdering` do `SCHEMA_RESPOSTA` | não |
| 2 | Adicionar `json.loads` com fallback para bloco markdown | não |
| 3 | Nova validação real, uma chamada | **sim** |

### Sobre a ação 1

`propertyOrdering` é o único campo do schema que **não** existe na REST v1beta.
Removê-lo é a hipótese mais direta. É uma mudança de uma linha, sem nova
chamada, mas **não a fiz** porque alterar o schema sem confirmar a causa
arriscaria mascarar outro problema.

### Sobre a ação 2

Se a próxima resposta vier como ```` ```json ... ``` ````, o fallback resolve sem
tocar no schema. A correção de preservar o texto bruto já permite saber qual dos
dois casos é.

---

## 13. Limitações do relatório

| # | Limitação |
|---|---|
| 1 | Não sei o conteúdo exato retornado pelo modelo — meu código não o preservou |
| 2 | A causa (`propertyOrdering`) é a hipótese mais provável, **não confirmada** |
| 3 | A correção do diagnóstico não foi testada em chamada real |
| 4 | O custo é estimativa por tabela de preços configurada, não fatura |
| 5 | A latência tem duas fontes: 6.016 ms (provedor) e 6,09 s (cliente, inclui parsing e escrita) |

---

## 14. Classificação

| # | Critério | Estado |
|---|---|---|
| 1 | Exatamente uma chamada ao provedor | **PASS** |
| 2 | Sem retry, fallback ou conectividade prévia | **PASS** |
| 3 | Chave válida e modelo disponível | **PASS** — HTTP 200 |
| 4 | Contexto enviado corretamente | **PASS** — 787 tokens |
| 5 | Resposta validada por schema | **FAIL** — texto, não JSON |
| 6 | Persistência da análise | **PASS** — 1 registro íntegro |
| 7 | Status oficial preservado | **PASS** |
| 8 | Evidências e auditoria intactas | **PASS** |
| 9 | Banco original intocado | **PASS** |
| 10 | Diagnóstico da falha | **PARCIAL** — causa não confirmada |
| 11 | Nenhuma ação não autorizada | **PASS** |

# `FAIL`

A infraestrutura funcionou ponta a ponta: chave, modelo, contexto, chamada,
persistência e proteção do status. **O contrato de resposta falhou** — o modelo
não devolveu JSON no formato exigido.

Não é falha de integração: é falha de **schema**. A chamada custou 823 tokens e
produziu um diagnóstico útil.

---

## Aguardo autorização

Não iniciei Gemini Intelligence nem Copilot. Não fiz segunda chamada.

Recomendo autorizar a correção do schema (sem chamada) e depois **uma** nova
validação. Não executo nenhuma das duas sem sua ordem.
