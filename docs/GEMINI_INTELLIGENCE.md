# Gemini Intelligence — implementação

**Data:** 28/11/2026 · **Chamadas reais:** **0** · **Resultado:** `CONCLUÍDA COM RESTRIÇÕES`

---

## 1. Escopo — o que já estava definido

Antes de implementar, verifiquei o escopo nos documentos existentes.

`docs/GEMINI_ANALYST_V1.md` define:

> | **Gemini Intelligence** | `montar_contexto` por associação; agregações em SQL | consultas agregadas (período, subsistema), detecção de anomalia |

`docs/GEMINI_ANALYST_V1_CORRECAO.md` confirma:

> | 2 | **Gemini Intelligence** | não iniciado — análises agregadas, padrões, anomalias |

**Escopo implementado:** análises agregadas por período e subsistema,
identificação de padrões e detecção de anomalias. Exatamente o previsto, sem
adições inventadas.

Nenhuma divergência entre documentação e código foi encontrada.

---

## 2. Funcionalidades implementadas

| # | Funcionalidade | Como funciona |
|---|---|---|
| 1 | **Apuração agregada** | SQL puro: contagens, distribuição por veredito, evidências, energia somada, cobertura |
| 2 | **Detecção de anomalia** | Compara taxa do recorte com a histórica; marca desvio ≥ 25% |
| 3 | **Interpretação por IA** | Envia o agregado ao Gemini; recebe síntese, padrões, tendências, hipóteses |
| 4 | **Cache por assinatura** | SHA-256 do agregado; invalidado quando os números mudam |
| 5 | **Limites por usuário** | Hora e dia, contados no PostgreSQL |
| 6 | **Circuit breaker** | Herdado do adaptador Gemini existente |
| 7 | **Persistência** | Tabela `gemini_intelligence`, separada da do Analyst |
| 8 | **Tratamento de falhas** | 8 estados tipados, nenhum colapsado em booleano |

---

## 3. A separação que define segurança

### O schema enviado ao provedor não tem número

```python
SCHEMA_INTELLIGENCE = {
    "type": "object",
    "properties": {
        "sintese": {"type": "string"},
        "padroes": {"type": "array", "items": {"type": "string"}},
        # ... apenas campos de texto
    },
}
```

**Não há `agregado`, `associacoes`, `percentual`, `distribuicao` nem qualquer
campo numérico.** O modelo não consegue expressar uma alteração de número —
não existe campo onde escrevê-la.

É o mesmo princípio que protege o status no Analyst: a proteção é estrutural,
não uma checagem que pode falhar.

Verificado por teste:

```python
def test_schema_nao_tem_campo_numerico(self):
    proibidos = {"associacoes", "percentual", "distribuicao", ...}
    assert not (props.keys() & proibidos)
```

### A detecção de anomalia é do motor

`_detectar_anomalias` compara a taxa do recorte com a do histórico completo.
É aritmética. A IA **interpreta o que o motor já encontrou**, nunca o contrário.

```
Motor: "Taxa de INSUFFICIENT_INFORMATION no subsistema S está 42% acima da média"
IA:    "Essa concentração sugere investigar cobertura de preço no S"
```

Duas camadas, duas responsabilidades.

---

## 4. Arquivos

### Criados

| Arquivo | Papel |
|---|---|
| `app/api/schemas_intelligence.py` | Contratos Pydantic (entrada, saída, agregado, anomalia) |
| `app/application/intelligence_gemini.py` | Apuração, anomalia, cache, limites, orquestração |
| `migrations/versions/0015_gemini_intelligence.py` | Tabela `gemini_intelligence` |
| `tests/test_intelligence_gemini.py` | **37 testes** unitários |
| `tests/test_intelligence_integracao.py` | **11 testes** de integração |

### Alterados

| Arquivo | Mudança |
|---|---|
| `app/persistence/schema.py` | +`GeminiIntelligence` |
| `app/api/routers/operacao.py` | +`POST /intelligence/analysis` e `_parse_data` |

**Não alterado:** `gemini.py`, `analise_gemini.py`, `schemas_gemini.py`,
motor determinístico, cálculo, evidências, auditoria, frontend.

**O Analyst V1 permanece intacto** — nenhum arquivo dele foi tocado.

---

## 5. Reutilização da infraestrutura existente

Não criei um segundo cliente Gemini.

| Componente | Reutilizado | Como |
|---|---|---|
| `GeminiCliente` | **sim** | Mesma instância, mesmo circuit breaker, mesmo retry |
| `ResultadoChamada` | **sim** | Mesmos estados tipados |
| `_strip_code_fence` | **sim** | Mesmo tratamento de cerca markdown |
| `_diagnosticar_resposta` | **sim** | Mesmo tratamento de `finishReason` |
| `_extrair_texto` | **sim** | Mesmo filtro de `thought` |
| `_extrair_uso` | **sim** | Mesma extração de tokens |
| `get_settings` | **sim** | Mesmas variáveis `FLEXCURTAIL_GEMINI_*` |
| `LimiteExcedido`, `NaoProcessavel` | **sim** | Mesmos erros da aplicação |

A única duplicação deliberada é `_desembrulhar` em `intelligence_gemini.py`:
duas linhas, idempotentes, para que a camada de aplicação não dependa da
garantia da camada de baixo.

---

## 6. Endpoint e contratos

### `POST /api/v1/intelligence/analysis`

| Item | Valor |
|---|---|
| Tag | `inteligencia` |
| Permissão | `UsuarioAtual` (sessão) |
| Request | `IntelligenceIn` |
| Response | `IntelligenceOut` |
| No OpenAPI | **sim** — 4 schemas publicados |

### Entrada

```json
{
  "de": "2025-09-01T00:00:00Z",   // opcional
  "ate": "2025-10-01T00:00:00Z",  // opcional, exclusive
  "subsistema": "SE",              // opcional: N | NE | S | SE
  "forcar": false
}
```

Período omitido ⇒ histórico completo (mesmo comportamento do overview, que
evita mostrar zero quando o dado é de outro mês).

Data sem fuso ⇒ **422**, não interpretação silenciosa.

### Saída — três blocos

| Bloco | Campos | Origem |
|---|---|---|
| **Determinístico** | `agregado`, `referencia` | motor (SQL) |
| **Interpretativo** | `sintese`, `padroes`, `tendencias`, `anomalias_interpretadas`, `hipoteses`, `limitacoes`, `recomendacoes` | IA |
| **Metadados** | `estado`, `uso` | backend |

### Oito estados

`CONCLUIDA` · `CONFIGURACAO_AUSENTE` · `FALHA_PROVEDOR` · `QUOTA_EXCEDIDA` ·
`RESPOSTA_INVALIDA` · `LIMITE_EXCEDIDO` · `CIRCUITO_ABERTO` · **`SEM_DADOS`**

`SEM_DADOS` é novo e específico deste módulo: escopo vazio não vira chamada
paga. Verificado por teste — `t.chamadas == 0`.

---

## 7. Testes

### Unitários — 37

| Grupo | Testes |
|---|---|
| Schema protege números | 4 |
| Contexto agregado | 6 |
| Envio ao cliente | 2 |
| Resposta válida | 5 |
| Resposta inválida | 4 |
| Erros de comunicação | 3 |
| Sem chave | 1 |
| Contratos de saída | 4 |
| Anomalia determinística | 3 |
| Independência do motor | 3 |
| Rastreabilidade | 2 |

### Integração — 11 (banco real, provedor mockado)

| Teste | Prova |
|---|---|
| `agregado_bate_com_contagem_direta` | SQL confere com `count(*)` |
| `percentuais_somam_cem` | distribuição fecha em 100% |
| `filtro_por_subsistema_reduz` | recorte ≤ total |
| `escopo_vazio_nao_gera_anomalia` | sem dado, sem anomalia |
| `sem_dados_nao_chama_provedor` | **0 chamadas** |
| `sem_chave_estado_honesto` | agregado completo sem IA |
| `analise_persistida_em_tabela_propria` | grava em `gemini_intelligence` |
| `analise_persistida...` | **auditoria, reconciliação e evidências com contagem inalterada** |
| `cache_evita_segunda_chamada` | 1 chamada para 2 pedidos |
| `intervalo_invertido_rejeitado` | 422 |
| `vereditos_inalterados_apos_analise` | **status preservado** |
| `evidencias_inalteradas` | **contagem idêntica** |

### Suíte completa

```
853 passed, 15 skipped
```

Eram 813. **+40 testes.**

Os 15 skips são testes de integração que exigem seed de associações no banco de
teste recriado — cada um declara o motivo.

---

## 8. Ruff e Mypy

| Ferramenta | Resultado |
|---|---|
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 57 source files** |

Uma correção no caminho: minha docstring usava `'TODOS'` como rótulo de escopo,
e o teste de arquitetura rejeita a substring `TODO`. Trocado por `'GLOBAL'`.

---

## 9. Impacto no banco

### Migration 0015

| Item | Valor |
|---|---|
| Nome | `0015_gemini_intelligence` |
| Revisa | `0014_gemini_analysis` |
| Operação | **cria tabela nova** |
| Tabela | `gemini_intelligence` (18 colunas, 3 índices) |
| Altera dados existentes | **não** |

### Onde foi aplicada

| Banco | Migration | Tabela | Estado |
|---|---|---|---|
| **Original** | `0013_source_health` | **ausente** | **intocado** |
| **Isolado** | `0015_gemini_intelligence` | criada | pronto |
| Teste | `0015_gemini_intelligence` | criada | pronto |

**A migration não foi aplicada no banco original**, conforme exigido.

### Integridade

| Grandeza | Original | Isolado |
|---|---|---|
| `event` | 222.096 | 222.096 |
| `reconciliation` | **7.546** | **26.844** |
| `evidence_association` | 37.730 | 134.220 |
| `audit_event` | 32 | 55 |
| Hash da cadeia | `0f59ea1888091452` | — |

**Idênticos ao baseline.** Nada foi alterado.

---

## 10. Por que tabela separada do Analyst

| | `gemini_analysis` | `gemini_intelligence` |
|---|---|---|
| Escopo | UMA associação | UM período |
| Chave estrangeira | `associacao_id` → `reconciliation` | nenhuma (janela + subsistema) |
| Cache | assinatura da associação | assinatura do agregado |

Misturá-las exigiria campos anuláveis em ambas e tornaria o cache ambíguo — a
mesma assinatura de período não deve colidir com assinatura de associação.

Além disso, `agregado_json` guarda a **apuração do motor no instante da
análise**. Sem isso, uma interpretação antiga seria lida como se referindo aos
números atuais.

---

## 11. Pendências

| # | Pendência | Natureza |
|---|---|---|
| 1 | **Chamada real ao provedor** | bloqueada — exige autorização |
| 2 | Validação do JSON completo em produção | depende de #1 |
| 3 | Tela no frontend | fora do escopo (não previsto nos docs) |
| 4 | Orçamento de tokens do Analyst | **não tocado**, conforme instrução |

### Sobre a pendência 2

A primeira chamada do Analyst revelou que o schema estava errado. O Intelligence
usa o **mesmo** `responseMimeType` + `responseSchema` já corrigidos, e o mesmo
adaptador com `stripCodeFence`, filtro de `thought` e diagnóstico de
`finishReason`. Mas **não houve chamada real** — a prova é apenas estrutural.

Registro isso como risco, não como garantia.

---

## 12. Situação

# `CONCLUÍDA COM RESTRIÇÕES`

**Concluída porque:** a funcionalidade está implementada, integrada, documentada
e coberta por 48 testes novos. O motor determinístico opera sem ela. Nenhum
banco foi alterado.

**Com restrições porque:** nunca foi executada contra o provedor real. O
agregado, a persistência, o cache e a proteção são comprovados por teste
offline; a resposta da IA em produção não.

O requisito da tarefa — "não considere testes offline como comprovação de
funcionamento real da API Gemini" — está respeitado: não afirmo que funciona em
produção.

---

## 13. Pronta para autorização de chamada real?

**Sim, tecnicamente preparada.**

| Requisito | Estado |
|---|---|
| Endpoint funcional | **SIM** — registrado, no OpenAPI |
| Contratos tipados | **SIM** — `extra="forbid"` |
| Schema em minúsculo | **SIM** — mesmo padrão corrigido no Analyst |
| Reutiliza o cliente existente | **SIM** — sem duplicação |
| Sem chave não chama | **SIM** — testado |
| Escopo vazio não chama | **SIM** — testado, `SEM_DADOS` |
| Persistência | **SIM** — testada |
| Cache | **SIM** — testado |
| Status determinístico intacto | **SIM** — testado |
| Migration só no isolado | **SIM** — original em 0013 |

**Uma chamada bastaria** para validar: o agregado de setembro tem 26.844
associações, contexto rico para interpretação.

### O que eu recomendaria antes

O Analyst V1 tem uma pendência aberta: o `max_tokens_saida=1200` é insuficiente
para o modelo de raciocínio. **O Intelligence herda a mesma configuração.**

Se a chamada do Intelligence for feita com 1.200 tokens, ela provavelmente
sofrerá o mesmo `MAX_TOKENS` já observado.

**Não alterei esse valor** — a tarefa proíbe explicitamente. Registro como
recomendação: ajustar o orçamento antes de qualquer chamada real, seja do
Analyst ou do Intelligence.

---

## 14. Próximo processo

| # | Capacidade | Estado |
|---|---|---|
| 1 | Gemini Analyst V1 | implementado, 2 chamadas reais (MAX_TOKENS pendente) |
| 2 | **Gemini Intelligence** | **implementado nesta entrega**, sem chamada real |
| 3 | Gemini Copilot | não iniciado |
| 4 | Relatórios inteligentes | não iniciado |

O próximo é o **Gemini Copilot**, mas ele depende de mecanismos que ainda não
existem (ferramentas de leitura + orquestração de tool calls).

Não iniciei. Aguardo autorização.
