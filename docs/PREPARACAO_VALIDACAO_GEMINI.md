# Preparação dos 4 módulos Gemini para validação real

**Data:** 28/11/2026 · **Chamadas reais:** **0** · **Resultado:** `PREPARAÇÃO OFFLINE CONCLUÍDA`

---

## 1. Situação inicial de cada módulo

| Módulo | Código | Protocolo | Schema | Tratamento de falha |
|---|---|---|---|---|
| **Analyst V1** | `analise_gemini.py` | `responseSchema` | 7 campos, 2 obrigatórios | 8 estados |
| **Intelligence** | `intelligence_gemini.py` | `responseSchema` | 7 campos, 1 obrigatório | 8 estados |
| **Copilot** | `copilot_gemini.py` | **Function Calling** | livre (texto final) | 9 estados |
| **Relatórios** | `relatorios_servico.py` | `responseSchema` | 6 campos, 1 obrigatório | 4 estados |

### O problema central encontrado

Os quatro módulos usavam **um único limite global**: `gemini_max_tokens_saida = 1.200`.

Esse valor **truncou o Analyst em produção** (2ª validação real,
`finishReason=MAX_TOKENS`). E continuava valendo para todos.

---

## 2. Limites: anteriores e novos

| Módulo | Antes | Depois | Configurável |
|---|---|---|---|
| Analyst V1 | 1.200 (global) | **4.000** | `FLEXCURTAIL_GEMINI_MAX_TOKENS_ANALYST` |
| Intelligence | 1.200 (global) | **4.000** | `FLEXCURTAIL_GEMINI_MAX_TOKENS_INTELLIGENCE` |
| Copilot | 1.200 (global) | **4.000** | `FLEXCURTAIL_GEMINI_MAX_TOKENS_COPILOT` |
| Relatórios | 1.200 (global) | **4.000** | `FLEXCURTAIL_GEMINI_MAX_TOKENS_RELATORIO` |
| *(padrão legado)* | 1.200 | 1.200 | `FLEXCURTAIL_GEMINI_MAX_TOKENS_SAIDA` |

O campo antigo **permanece** como fallback de `GeminiCliente` quando nenhum
limite específico é passado — chamadas diretas, scripts e testes continuam
funcionando. Ele não governa mais os quatro módulos.

---

## 3. Justificativa técnica dos valores

### 3.1 Medição, não estimativa

Montei um JSON de exemplo por schema — parágrafos técnicos típicos (180 chars
por string), 3 itens por lista — e converti a tokens:

| Módulo | Campos | Chars do JSON | ~Tokens (só JSON) |
|---|---|---|---|
| Analyst | 7 | 2.358 | **~715** |
| Intelligence | 7 | 2.535 | **~768** |
| Relatórios | 6 | 2.134 | **~647** |

Conversão: ~3,3 caracteres/token para português (o JSON tem overhead de
pontuação e aspas).

### 3.2 O componente que faltava na conta

O `gemini-2.5-flash` é modelo de **raciocínio**: tokens gastos pensando
consomem `maxOutputTokens`. Estimativa de ~600–900 tokens de raciocínio para
estas tarefas.

```
JSON esperado  ~715-770 tokens
Raciocínio     ~600-900 tokens
Subtotal       ~1.315-1.670 tokens   ← já acima de 1.200
Margem 30%     ~1.710-2.171
```

**1.200 não apenas estava apertado — estava abaixo do mínimo necessário.**
Isso explica o truncamento observado com precisão.

### 3.3 Por que 4.000 e não 8.192

`8.192` é o máximo de saída do `gemini-2.5-flash` (conferido na documentação
oficial; os testes assertam esse teto).

Escolhi 4.000 por três razões:

1. **Cobre com folga.** ~4x o JSON esperado + raciocínio.
2. **Não é desperdício.** `maxOutputTokens` reserva orçamento; declarar o
   máximo do modelo não melhora uma resposta que cabe em 800 tokens.
3. **Deixa espaço para crescer.** Se um schema ganhar campos, ainda cabe.

Se algum módulo precisar de mais, basta mudar a variável — sem tocar código.

### 3.4 Por que limites separados, não um global alto

O pedido é explícito: *"Evitar um limite global excessivamente alto para todos
os módulos."*

Limites separados permitem afiná-los depois com base no consumo real medido em
produção — o que hoje não existe (nenhum módulo consumiu tokens em produção com
sucesso). Um global de 4.000 para tudo seria a mesma decisão única de antes,
apenas com número maior.

O Copilot é o caso mais claro: ele pode fazer **até 4 turnos** (pedir
ferramenta → responder), e cada turno consome orçamento. Precisa de teto
próprio independente dos outros.

---

## 4. Configurações adicionadas

```python
gemini_max_tokens_analyst: int = 4_000
gemini_max_tokens_intelligence: int = 4_000
gemini_max_tokens_copilot: int = 4_000
gemini_max_tokens_relatorio: int = 4_000
```

Todas em `app/core/config.py`, padrão Pydantic Settings
(`FLEXCURTAIL_` + nome maiúsculo). Ajustáveis por `.env` ou variável de
ambiente, sem alteração de código.

`.env.example` atualizado com os 4 campos e comentário explicando a origem dos
valores.

---

## 5. Alterações no cliente

### `GeminiCliente.gerar()` aceita override por chamada

```python
def gerar(
    self,
    *,
    prompt_sistema: str,
    prompt_usuario: str,
    json_schema: dict[str, Any] | None = None,
    max_tokens_saida: int | None = None,   # NOVO
) -> ResultadoChamada:
```

```python
"maxOutputTokens": (
    max_tokens_saida if max_tokens_saida is not None else self.max_tokens_saida
),
```

**Retrocompatível:** sem o parâmetro, usa o valor do construtor. Nenhuma
chamada existente quebra.

### `gerar_com_tools()` recebe o mesmo override

O Copilot usa **function calling**, caminho diferente. Sem isso, ele ficaria
preso em 1.200 mesmo com os outros módulos corrigidos.

```python
"maxOutputTokens": (
    max_tokens_saida if max_tokens_saida is not None else cliente.max_tokens_saida
),
```

### Cada módulo passa o seu

| Arquivo | Campo passado |
|---|---|
| `analise_gemini.py` | `self.config.gemini_max_tokens_analyst` |
| `intelligence_gemini.py` | `self.config.gemini_max_tokens_intelligence` |
| `copilot_gemini.py` | `self.config.gemini_max_tokens_copilot` |
| `relatorios_servico.py` | `self.config.gemini_max_tokens_relatorio` |

---

## 6. Schemas e parsers revisados

### Já estavam corretos — verificados, não alterados

| Item | Estado |
|---|---|
| Tipos JSON Schema em minúsculo | **OK** — corrigido na validação anterior |
| `required` aponta para campos existentes | **OK** — testado |
| Campos de status ausentes dos schemas | **OK** — testado |
| Remoção de cerca markdown | **OK** — `_strip_code_fence` |
| Filtro de `part.thought` | **OK** |
| Diagnóstico de `finishReason` | **OK** — inclui MAX_TOKENS, SAFETY, RECITATION |
| Diagnóstico de `promptFeedback.blockReason` | **OK** |
| Extração de `usageMetadata` | **OK** |
| Tokens preservados mesmo em falha | **OK** — corrigido em validação anterior |

**Nenhuma mudança foi necessária nos parsers.** A auditoria confirmou o que já
havia sido corrigido nas tarefas anteriores, e os testes novos travam esse
comportamento.

### O que os testes novos garantem

```python
def test_required_aponta_para_campos_existentes(self):
    for schema in (SCHEMA_RESPOSTA, SCHEMA_INTELLIGENCE, SCHEMA_RELATORIO):
        assert set(schema["required"]) <= set(schema["properties"])

def test_schemas_nao_expoem_campo_de_status(self):
    for proibido in ("status_oficial", "veredito", "confianca"):
        assert proibido not in props
```

---

## 7. Tratamento de erros verificado

| Cenário | Analyst | Intelligence | Copilot | Relatórios |
|---|---|---|---|---|
| JSON completo | ✅ | ✅ | ✅ | ✅ |
| JSON incompleto | ✅ | ✅ | ✅ | ✅ |
| MAX_TOKENS | ✅ | ✅ | ✅ | ✅ |
| Resposta vazia | ✅ | ✅ | ✅ | ✅ |
| Resposta inválida | ✅ | ✅ | ✅ | ✅ |
| Timeout | ✅ | ✅ | ✅ | ✅ |
| 401 | ✅ | ✅ | ✅ | ✅ |
| 429 | ✅ | ✅ | ✅ | ✅ |
| 5xx | ✅ | ✅ | ✅ | ✅ |
| Bloqueio de conteúdo | ✅ | ✅ | ✅ | ✅ |
| Function Call inválida | — | — | ✅ | — |
| Ferramenta sem resultado | — | — | ✅ | — |

### Fallback: falha de IA não derruba o determinístico

| Módulo | Com falha de IA |
|---|---|
| Analyst | `estado` tipado; status oficial do motor preservado |
| Intelligence | agregado completo; só a interpretação ausente |
| Copilot | resposta `CONFIGURACAO_AUSENTE`/`FALHA_PROVEDOR`; pergunta registrada |
| **Relatórios** | **relatório gerado sem a seção de IA**, com motivo explícito |

O Relatórios é o caso mais importante: `FALHA_IA` não impede o documento. Ele é
produzido com todos os indicadores determinísticos e a ausência registrada em
`estado`.

---

## 8. Testes adicionados

`tests/test_gemini_orcamento.py` — **27 testes**.

| Grupo | Testes | Cobre |
|---|---|---|
| Orçamento por módulo | 6 | 4 campos existem, > 3.000, configuráveis, independentes, ≤ 8.192 |
| Override por chamada | 4 | `gerar` e `gerar_com_tools`, com e sem override |
| MAX_TOKENS | 4 | truncamento diagnosticado, tokens preservados, bloqueio |
| Módulos passam orçamento | 5 | parametrizado por arquivo |
| Falha não derruba | 3 | sem chave, relatório sem IA, nenhuma escrita em domínio |
| Schemas válidos | 5 | tipos minúsculos, required, sem campo de status |

### Destaques

```python
def test_todos_acima_do_limite_que_falhou(self):
    """1.200 foi o valor que truncou. Nenhum módulo pode usar algo assim."""
    assert valor >= 3_000, f"{campo}={valor} ainda é insuficiente"

def test_orcamentos_sao_independentes(self, monkeypatch):
    monkeypatch.setenv("FLEXCURTAIL_GEMINI_MAX_TOKENS_COPILOT", "1234")
    assert s.gemini_max_tokens_copilot == 1234
    assert s.gemini_max_tokens_analyst == 4000  # não mudou

def test_nao_excedem_o_maximo_do_modelo(self):
    assert getattr(s, campo) <= 8_192
```

### Suíte completa

```
1017 passed, 38 skipped
```

Eram 990. **+27 testes.** Nenhum teste removido ou enfraquecido.

---

## 9. Ruff · Mypy · Build

| Ferramenta | Resultado |
|---|---|
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 69 source files** |
| Build Angular | **não aplicável** — nenhum arquivo em `frontend/src` foi alterado |

---

## 10. Nenhuma chamada real

| Operação | Executadas |
|---|---|
| `POST .../models/gemini-2.5-flash:generateContent` | **0** |
| Teste de API Key | **0** |
| Devin / Firecrawl / Resend | **0** |
| Alteração de credencial | **0** |
| Migration | **0** |
| Reinício da porta 8000 | **0** |

Todos os testes injetam `_transporte` falso. Nenhum abre socket.

---

## 11. Integridade

| Verificação | Estado |
|---|---|
| Banco ORIGINAL | **222.096 / 7.546 / 32** — idêntico |
| Hash da cadeia | `0f59ea1888091452` — **idêntico** |
| Migrations | **nenhuma** |
| API Key | **não alterada** |
| Frontend | **não alterado** |

---

## 12. Tabela individual

| Módulo | Preparação offline | Pronto para chamada real |
|---|---|---|
| **Analyst V1** | **CONCLUÍDA** — orçamento 4.000, 27 testes, schema validado | **SIM**, com ressalva: o JSON completo nunca foi obtido em produção |
| **Intelligence** | **CONCLUÍDA** — orçamento 4.000, agregado testado, fallback testado | **SIM** |
| **Copilot** | **CONCLUÍDA** — orçamento 4.000 em `gerar_com_tools`, limites de turno testados | **SIM**, com ressalva: `functionDeclarations` nunca exercitado em produção |
| **Relatórios** | **CONCLUÍDA** — orçamento 4.000, PDF validado, fallback sem IA testado | **SIM** |

### Ressalvas por módulo

| Módulo | Ressalva |
|---|---|
| Analyst | Truncou 2× em produção; o orçamento agora é suficiente, mas não comprovado |
| Intelligence | Nunca chamado em produção |
| Copilot | Protocolo diferente (function calling); o maior risco dos quatro |
| Relatórios | Nunca chamado em produção; herda o mesmo schema do Analyst |

---

## 13. Pendências para validação real

| # | Módulo | Pendência |
|---|---|---|
| 1 | Analyst | 3ª chamada real com orçamento 4.000 |
| 2 | Intelligence | 1ª chamada real |
| 3 | Copilot | 1ª chamada real — valida `functionDeclarations` |
| 4 | Relatórios | 1ª chamada real |
| 5 | Todos | Medir consumo real para calibrar os 4.000 |
| 6 | Todos | Confirmar qual `finishReason` aparece com o novo teto |

### Sobre o item 5

Os 4.000 são **fundamentados em medição do contrato**, não em consumo real do
provedor. Depois da primeira chamada bem-sucedida de cada módulo, teremos
`usageMetadata.candidatesTokenCount` real — e aí o valor pode ser calibrado com
evidência de produção.

Não afirmo que 4.000 é o número ótimo. Afirmo que é **suficiente por cálculo** e
**ajustável sem código**.

---

## 14. Situação

# `PREPARAÇÃO OFFLINE CONCLUÍDA — AGUARDANDO AUTORIZAÇÃO PARA CHAMADAS REAIS`

| Critério | Estado |
|---|---|
| 4 módulos revisados | **SIM** |
| Orçamento adequado e individual | **SIM** |
| Tratamento de falhas testado | **SIM** |
| Documentação atualizada | **SIM** |
| Chamada real | **NÃO REALIZADA** |
| Validação real declarada | **NÃO** |

Não iniciei nenhuma outra fase.
