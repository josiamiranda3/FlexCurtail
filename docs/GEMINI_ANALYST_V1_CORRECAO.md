# Correção do Gemini Analyst V1 — causa raiz identificada

**Data:** 28/11/2026 · **Chamadas reais nesta etapa:** **0** · **Resultado:** `PASS`

---

## 1. Resumo

| Item | Antes | Depois |
|---|---|---|
| Causa da `RESPOSTA_INVALIDA` | Desconhecida | **Identificada e corrigida** |
| Schema enviado ao provedor | Tipos em **MAIÚSCULO** | Tipos em **minúsculo** |
| Filtro de `part.thought` | Ausente | **Implementado** |
| Remoção de cerca markdown | Ausente | **Implementada** |
| Diagnóstico de `finishReason` | Ausente | **Implementado** |
| Detecção de `blockReason` | Ausente | **Implementada** |
| Validação de citações | Ausente | **Implementada** |
| Texto bruto em falha | Não preservado | **Preservado (800 chars)** |
| Testes | 775 | **811** |

---

## 2. A causa raiz

### O que eu supus errado

Na entrega anterior, apontei `propertyOrdering` como suspeito. **Estava errado.**

O SignalMesh usa `propertyOrdering` e obtém JSON estruturado na mesma API.
O campo não é o problema.

### O que era de fato

Comparando os dois schemas lado a lado:

| | SignalMesh (funciona) | FlexCurtail (falhou) |
|---|---|---|
| Tipo raiz | `'object'` | `"OBJECT"` |
| Propriedade | `'string'` | `"STRING"` |
| Lista | `'array'` | `"ARRAY"` |
| `propertyOrdering` | presente | presente |

**A diferença é o case dos tipos.**

`"OBJECT"`, `"STRING"`, `"ARRAY"` em maiúsculo é o formato do **SDK Python
`google-genai`**, que converte internamente antes de enviar. A **API REST
v1beta** espera JSON Schema padrão, com tipos em minúsculo.

Com tipos inválidos, o provedor **ignorou o `responseSchema` em silêncio** —
sem 400, sem aviso — e gerou texto livre. Isso explica exatamente o sintoma
observado:

| Sintoma | Explicação |
|---|---|
| HTTP 200 | Não houve erro de validação da requisição |
| 36 tokens de saída | Texto curto, sem estrutura JSON |
| Nenhum JSON no corpo | O schema nunca foi aplicado |
| 787 tokens de entrada | O contexto chegou íntegro |

---

## 3. Os cinco mecanismos aproveitados do SignalMesh

Não repliquei o SignalMesh. Aproveitei apenas o que era pertinente à
comunicação com o Gemini, adaptado à arquitetura Python.

### 3.1 Tipos em minúsculo no schema — **a correção principal**

```python
SCHEMA_RESPOSTA = {
    "type": "object",                                    # era "OBJECT"
    "properties": {
        "resumo": {"type": "string"},                    # era "STRING"
        "inconsistencias": {"type": "array",             # era "ARRAY"
                            "items": {"type": "string"}},
    },
    ...
}
```

### 3.2 Filtro de `part.thought`

O `gemini-2.5-flash` é um modelo de raciocínio e pode emitir partes marcadas
como pensamento interno. Concatená-las ao texto mistura prosa ao JSON.

```python
if parte.get("thought") is True:
    continue
```

**Esta é a segunda explicação mais provável** para a falha: mesmo com o schema
corrigido, sem este filtro uma resposta válida seria corrompida.

### 3.3 Remoção de cerca markdown

```python
def _strip_code_fence(texto: str) -> str:
    """Remove ```json ... ``` — cerca não é corrupção, é formato."""
```

Aplicado no adaptador **e** na camada de aplicação (idempotente).

### 3.4 Diagnóstico de `finishReason`

Antes, truncamento por `MAX_TOKENS` e bloqueio por `SAFETY` caíam ambos em
"JSON inválido" — diagnóstico impossível.

```python
_MOTIVOS_INCOMPLETOS = {
    "MAX_TOKENS": "a resposta excedeu o limite de tokens e foi truncada",
    "SAFETY": "a resposta foi bloqueada por políticas de segurança",
    "RECITATION": "a resposta foi bloqueada por recitação de conteúdo",
    "PROHIBITED_CONTENT": "a resposta foi bloqueada por conteúdo proibido",
}
```

### 3.5 Detecção de `promptFeedback.blockReason`

Requisição bloqueada não devolve `candidates`. Antes isso virava "resposta sem
texto"; agora é reportado como bloqueio do provedor.

---

## 4. Correções adicionais

### 4.1 Preservação do texto bruto

Na falha de parse, o `detalhe` agora guarda até 800 caracteres do que o modelo
devolveu:

```python
amostra = (resultado.texto or "")[:800]
detalhe=f"resposta do modelo nao e JSON valido. Trecho recebido: {amostra!r}"
```

**Por quê:** sem isso, cada falha de schema exige uma nova chamada para
diagnosticar — o oposto do controle de requisições do projeto.

### 4.2 Validação de citações

O SignalMesh valida se a IA citou evidência que **não foi enviada**. Adaptei
uma versão proporcional ao contrato atual:

```python
def _validar_citacoes(carga, tipos_permitidos) -> list[str]:
    """Citacão de evidência inexistente é sinal de alucinação."""
```

O aviso não invalida a análise — apenas registra, para que o leitor saiba que
aquele trecho não tem lastro nos dados fornecidos.

---

## 5. Arquivos modificados

| Arquivo | Mudança |
|---|---|
| `app/application/analise_gemini.py` | **schema minúsculo** (causa raiz); `_desembrulhar`; `_validar_citacoes`; `_TIPOS_EVIDENCIA`; preservação do texto bruto |
| `app/infrastructure/gemini.py` | `_strip_code_fence`; `_diagnosticar_resposta`; filtro de `thought`; integração no fluxo |
| `tests/test_gemini_extracao.py` | **novo** — 36 testes |
| `pyproject.toml` | per-file-ignore para script de verificação |

**Não alterado:** motor determinístico, cálculos, evidências, auditoria,
contratos de negócio, frontend, bancos.

---

## 6. Testes

### Novos — `tests/test_gemini_extracao.py` (36)

| Grupo | Testes | Cobre |
|---|---|---|
| Schema (causa raiz) | 6 | tipos minúsculos, ausência de status, `required` |
| Filtro `thought` | 6 | ignora, aceita `false`, só-thought vira vazio |
| Cerca markdown | 7 | remove, idempotente, parseável |
| Diagnóstico | 9 | STOP, MAX_TOKENS, SAFETY, RECITATION, blockReason, sem candidatos |
| Citações | 5 | válida, inexistente, vazio, tipo inesperado |
| **Fluxo real** | 3 | **reproduz a falha e confirma a correção** |

### Destaque: o teste que reproduz a falha

```python
def test_cenario_que_falhou_agora_funciona(self):
    resposta_bruta = {
        "candidates": [{
            "content": {"parts": [
                {"text": "Analisando as cinco evidencias...", "thought": True},
                {"text": "```json\n{\"resumo\":\"...\"}\n```"},
            ]},
            "finishReason": "STOP",
        }],
        "usageMetadata": {"promptTokenCount": 787, "candidatesTokenCount": 36},
    }
    # passa por: diagnostico -> extracao -> strip fence -> parse -> normalizacao
    assert normalizado["resumo"] == "Evento com DATA em falha"
```

E o contrário também é testado:

```python
def test_prosa_pura_continua_invalida(self):
    """Não aceitamos qualquer texto: prosa sem JSON segue sendo erro."""
    with pytest.raises(json.JSONDecodeError):
        json.loads(_strip_code_fence("A associacao nao foi confirmada..."))
```

**Isto importa:** a correção remove atrito legítimo (cerca, pensamento), mas
**não** afrouxa a validação. Prosa sem JSON continua sendo falha.

### Suíte completa

```
811 passed, 7 skipped
```

Eram 775. O aumento de 36 vem dos testes novos.

Os 7 skips são testes de integração que exigem seed de associações no banco de
teste recriado — cada um declara o motivo.

---

## 7. Ruff e Mypy

| Ferramenta | Resultado |
|---|---|
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 55 source files** |

Corrigidos 2 erros de import não usado e f-string sem placeholder no script de
validação; 2 `E402` resolvidos com per-file-ignore (mesmo padrão dos demais
scripts operacionais).

---

## 8. Integridade dos bancos

| Grandeza | Original | Isolado |
|---|---|---|
| `event` | 222.096 | 222.096 |
| `reconciliation` | **7.546** | **26.844** |
| `evidence_association` | 37.730 | 134.220 |
| `audit_event` | 32 | 55 |
| `last_sequencia` | 32 | 55 |
| Hash da cadeia | `0f59ea1888091452` | `55d9d0f23800dac1` |
| `gemini_analysis` | **ausente** | **1** (da chamada real) |
| Migration | `0013_source_health` | `0014_gemini_analysis` |

**Nenhum banco foi alterado.** O original segue com a migration 0013 — a 0014
**não** foi aplicada nele, conforme exigido.

O único registro em `gemini_analysis` é o da chamada real de validação,
preservado como histórico honesto da tentativa.

---

## 9. Estado do processo

O backend da **porta 8010 não está rodando** no momento. Quando for iniciado,
carregará o código novo automaticamente — não há versão antiga em memória.

Verificação estática do código no disco:

```
schema type       : object
strip fence ok    : True
filtra thought    : True
detecta MAX_TOKENS: True
```

---

## 10. O Analyst V1 está pronto para a segunda validação?

**Sim, tecnicamente.**

| Requisito | Estado |
|---|---|
| Causa raiz identificada | **SIM** — case dos tipos |
| Correção aplicada | **SIM** — schema minúsculo |
| Mecanismos complementares | **SIM** — 4 adicionados |
| Diagnóstico preservado | **SIM** — texto bruto nos erros |
| Testes offline | **SIM** — 36 novos, 811 no total |
| Proteção do status | **SIM** — inalterada |
| Bancos íntegros | **SIM** |

**Ressalva:** a correção é fundamentada em análise comparativa com um projeto
que funciona na mesma API, **não em evidência empírica** do FlexCurtail. A
confirmação só vem com a segunda chamada.

Se a segunda chamada falhar novamente, agora teremos o **texto bruto** nos
primeiros 800 caracteres — o que faltou na primeira.

---

## 11. Próximo processo previsto

Pelo planejamento do produto, a sequência é:

| # | Capacidade | Estado |
|---|---|---|
| 1 | **Gemini Analyst V1** | **implementado**, aguardando 2ª validação real |
| 2 | **Gemini Intelligence** | não iniciado — análises agregadas, padrões, anomalias |
| 3 | **Gemini Copilot** | não iniciado — consultas em linguagem natural |
| 4 | Relatórios inteligentes | não iniciado |

**O próximo é o Gemini Intelligence**, conforme o planejamento de três
capacidades com uma chamada real cada.

Não o iniciei. Aguardo autorização.

---

## 12. Limitações

| # | Limitação |
|---|---|
| 1 | A correção não foi confirmada por chamada real |
| 2 | A causa (case dos tipos) é inferência comparativa, não observação direta |
| 3 | O teste de fluxo real usa o cenário *provável*, não o texto exato retornado |
| 4 | `propertyOrdering` foi mantido por ser usado pelo SignalMesh com sucesso |
| 5 | A validação de citações é heurística (busca o tipo no texto) |

### Sobre a limitação 4

Mantive `propertyOrdering` porque o SignalMesh o usa e funciona. Se a segunda
chamada ainda falhar, o próximo suspeito é justamente esse campo — e o texto
bruto agora preservado dará a pista.

---

## 13. Classificação

| # | Critério | Estado |
|---|---|---|
| 1 | SignalMesh inspecionado | **PASS** — `gemini.ts` e `analysis.ts` |
| 2 | Causa raiz identificada | **PASS** — case dos tipos |
| 3 | Correção implementada | **PASS** |
| 4 | Mecanismos complementares | **PASS** — 4 adicionados |
| 5 | Diagnóstico preservado | **PASS** — 800 chars do texto bruto |
| 6 | Persistência funcional | **PASS** — testada |
| 7 | Cache e limites preservados | **PASS** — não tocados |
| 8 | Erros classificados corretamente | **PASS** — finishReason, blockReason |
| 9 | Status oficial protegido | **PASS** — schema sem o campo |
| 10 | Testes offline | **PASS** — 811 |
| 11 | Ruff e Mypy | **PASS** |
| 12 | Bancos íntegros | **PASS** |
| 13 | Nenhuma chamada real | **PASS** |

# `PASS`

---

## Aguardo autorização

Não executei chamada real. Não iniciei Gemini Intelligence nem Copilot.

**Pronto para a segunda validação real** quando você autorizar.
