# Correção do `thought_signature` no Copilot

**Data:** 29/11/2026 · **Chamadas reais:** **0** · **Resultado:** `CORRIGIDO EM TESTE OFFLINE`

---

## 1. Causa raiz

### O erro

A validação real de 29/11 produziu:

| POST | HTTP | Resultado |
|---|---|---|
| 1 | **200** | `functionCall {name: resumo_por_veredito, args: {}, id: call_4802132461963817651}` |
| 2 | **400** | `Function call is missing a thought_signature in functionCall parts` |

### Onde a assinatura era descartada

Dois pontos em `app/infrastructure/gemini_tools.py`:

**`_extrair_chamadas`** lia apenas `name` e `args`:

```python
args = chamada.get("args")
saida.append(ChamadaFerramenta(
    nome=nome.strip(),
    argumentos=args if isinstance(args, dict) else {},
))          # <-- thoughtSignature, id e a part inteira eram perdidos
```

**`turno_modelo`** reconstruía a part do zero:

```python
{"functionCall": {"name": c.nome, "args": c.argumentos}}   # <-- sem assinatura
```

A assinatura chegava na resposta, era **ignorada na leitura** e **ausente na
escrita**. O histórico enviado no POST 2 não a continha.

### O contrato oficial

Confirmado em `docs.cloud.google.com/.../thinking/thought-signatures`:

| Regra | Texto |
|---|---|
| Posição | `thoughtSignature` é **irmã** de `functionCall`, no nível da part |
| Obrigação | *"you must return the thought signatures from previous responses in your subsequent requests, even when using MINIMAL thinking levels"* |
| Consequência | *"If a required thought signature is not returned when using Gemini 3 models, the model will return a 400 error"* |
| **Paralelas** | *"only the first functionCall part will contain the thought_signature"* |
| **Sequenciais** | *"each functionCall part will contain a thought_signature"* |

**A representação real, da documentação:**

```json
{
  "content": {
    "role": "model",
    "parts": [
      {
        "functionCall": {"name": "check_flight", "args": {"flight": "AA100"}},
        "thoughtSignature": "<SIGNATURE_A>"
      }
    ]
  }
}
```

A assinatura está ao lado de `functionCall`, **não dentro dele**. Meu código
anterior nem a procurava.

---

## 2. Comportamento anterior vs. corrigido

### Antes

```
POST 1 resposta:  {"functionCall": {...}, "thoughtSignature": "abc..."}
                  → _extrair_chamadas descarta a assinatura

POST 2 envio:     {"role": "model", "parts": [{"functionCall": {"name": ..., "args": ...}}]}
                  → API: HTTP 400 missing thought_signature
```

### Depois

```
POST 1 resposta:  {"functionCall": {...}, "thoughtSignature": "abc..."}
                  → ChamadaFerramenta guarda thought_signature + parte_original

POST 2 envio:     {"role": "model", "parts": [{"functionCall": {...}, "thoughtSignature": "abc..."}]}
                  → assinatura preservada verbatim
```

---

## 3. Arquivos alterados

**Um único arquivo:** `app/infrastructure/gemini_tools.py`

### 3.1 `ChamadaFerramenta` — três campos novos

| Campo | Tipo | Papel |
|---|---|---|
| `id_chamada` | `str \| None` | `functionCall.id` (Gemini 3 envia; usado na correlação) |
| `thought_signature` | `str \| None` | a assinatura, para inspeção e teste |
| `parte_original` | `dict \| None` | **a part completa**, reenviada sem reconstrução |

**Por que `parte_original` e não só a assinatura:** reconstruir a part com os
campos que conhecemos perderia qualquer campo futuro que a API adicione. Guardar
a part inteira é a única forma de garantir reenvio fiel.

### 3.2 `_extrair_chamadas` — captura completa

```python
assinatura = parte.get("thoughtSignature")   # na PART, não no functionCall
id_chamada = chamada.get("id")

saida.append(ChamadaFerramenta(
    nome=nome.strip(),
    argumentos=args if isinstance(args, dict) else {},
    id_chamada=id_chamada if isinstance(id_chamada, str) else None,
    thought_signature=assinatura if isinstance(assinatura, str) else None,
    parte_original=dict(parte),                # cópia rasa da part inteira
))
```

### 3.3 `turno_modelo` — reenvio verbatim

```python
for c in resposta.chamadas:
    if c.parte_original is not None:
        partes.append(dict(c.parte_original))       # VERBATIM
    else:
        partes.append({"functionCall": {"name": c.nome, "args": c.argumentos}})
```

**Fallback preservado:** chamadas construídas manualmente (testes, uso direto da
API) continuam funcionando, sem assinatura.

---

## 4. O que NÃO foi feito

| Proibição | Cumprida |
|---|---|
| `skip_thought_signature_validator` | **não usado** |
| Assinaturas artificiais | **não criadas** |
| Truncar/decodificar/alterar a assinatura | **não** |
| Registrar a assinatura em logs | **não** |
| Tocar em Intelligence / Relatórios / Analyst | **não** |
| Chamadas reais ao Gemini | **0** |

A assinatura é tratada como **string opaca**: copiada byte a byte.

---

## 5. Testes

`tests/test_copilot_thought_signature.py` — **29 testes**.

| Grupo | Testes | Cobre |
|---|---|---|
| Extração | 8 | captura, exatidão, id, part original, ausência, vazia, tipo inválido |
| Turno do modelo | 7 | reenvio, id, verbatim, campo desconhecido, fallback, não-fabricação |
| Paralelas | 3 | só a 1ª tem assinatura, ordem preservada |
| Sequenciais | 1 | cada uma tem a sua |
| Function response | 3 | `role: "user"`, nunca `function`, nome correspondente |
| **Regressão HTTP 400** | **4** | **o cenário exato da falha real** |
| Segurança | 4 | 6 ferramentas read-only, fora do registro rejeitada, limites |

### O teste de regressão

```python
def test_regressao_http400_segunda_requisicao_tem_assinatura(self):
    """Cenário exato da validação real de 29/11."""
    chamada = {"name": "resumo_por_veredito", "args": {},
               "id": "call_4802132461963817651"}
    dados = RespostaComAssinatura([chamada]).json()
    chamadas = _extrair_chamadas(dados)
    turno = turno_modelo(RespostaComTools(estado="OK", chamadas=chamadas))

    assert turno["parts"][0]["thoughtSignature"] == ASSINATURA
    assert turno["parts"][0]["functionCall"]["id"] == "call_4802132461963817651"
```

E a demonstração de que a versão antiga falharia:

```python
def test_sem_a_correcao_falharia(self):
    antigo = {"role": "model", "parts": [
        {"functionCall": {"name": c.nome, "args": c.argumentos}}
        for c in chamadas
    ]}
    assert "thoughtSignature" not in antigo["parts"][0]   # o bug
    novo = turno_modelo(...)
    assert "thoughtSignature" in novo["parts"][0]         # a correção
```

### Payload completo do POST 2

Teste que valida a estrutura que a aplicação envia:

```python
contents = [
    {"role": "user", "parts": [{"text": "Quantas..."}]},
    turno_modelo(...),                          # tem thoughtSignature
    turno_funcao("resumo_por_veredito", {...}), # role: "user"
]
assert [c["role"] for c in contents] == ["user", "model", "user"]
assert "thoughtSignature" in contents[1]["parts"][0]
```

---

## 6. Regressão

| Item | Resultado |
|---|---|
| **Suíte completa** | **1146 passed, 14 skipped, 0 failed** |
| Thought signature | **29 passed** |
| Function calling | **21 passed** |
| Copilot tools | **37 passed** |
| Copilot conversa | **19 passed** |
| **Total Copilot** | **106 testes** |
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 69 source files** |

Banco usado: `flexcurtail_test` (descartável, protegido por `guarda_destrutiva`).

---

## 7. Integridade

| Verificação | Estado |
|---|---|
| Banco ORIGINAL | **222.096 / 7.546 / 37.730 / 32** — idêntico |
| Hash da cadeia | `0f59ea1888091452` — **idêntico** |
| Banco ISOLADO | 222.096 / 22.224 / 111.120 / 20 — inalterado |
| `.env` | **não alterado** (29/11 07:25) |
| Migrations | nenhuma |
| Porta 8000 | não tocada |
| Chamadas externas | **0** |

---

## 8. Tabela de critérios

| Critério | Resultado |
|---|---|
| Captura da assinatura | **APROVADA** — 8 testes |
| Preservação integral | **APROVADA** — verbatim, sem transformação |
| Reenvio ao Gemini | **APROVADO em teste offline** |
| FunctionResponse | **APROVADO** — `role: "user"` |
| ID da ferramenta | **APROVADO** — preservado |
| Chamadas paralelas | **APROVADO** — só a 1ª com assinatura, ordem mantida |
| Segurança somente leitura | **APROVADA** — 6 ferramentas verificadas |
| Testes Copilot | **106 aprovados** |
| Suíte completa | **1146 passed, 0 failed** |
| Ruff | **All checks passed** |
| Mypy | **Success em 69 arquivos** |
| Chamadas externas | **ZERO** |

---

## 9. Limitações restantes

| # | Limitação |
|---|---|
| 1 | **Correção não validada contra o provedor** — apenas offline |
| 2 | A assinatura real tem formato opaco; os testes usam uma string fictícia |
| 3 | Não sei se a API aceita reenvio **verbatim** da part — teoricamente sim, pela doc |

### Sobre a limitação 3

A documentação é explícita: *"you must return the thought signatures from
previous responses"*. Reenviar a part original é a interpretação mais literal
possível. Mas **só uma chamada real confirma**.

**Não declaro o Copilot aprovado em produção.** Ele está **corrigido e
preparado**.

---

## 10. Próximo passo

O Copilot está pronto para nova validação real de **até 2 POST**.

| Item | Estado |
|---|---|
| Correção implementada | **SIM** |
| Testes offline | **SIM** — 29 novos, 106 no total |
| Procedimento | atualizado em `PROCEDIMENTO_VALIDACAO_COPILOT.md` |
| Autorização | **pendente** |
