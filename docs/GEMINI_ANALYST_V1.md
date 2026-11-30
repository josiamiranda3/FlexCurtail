# Gemini Analyst V1

**Data:** 28/11/2026 · **Escopo:** backend + frontend · **Motor determinístico:** não alterado

---

## 1. Resumo

| Item | Resultado |
|---|---|
| Análise de eventos reais | **funcional** (`AS-3e87eaa864864ec0`, veredito `ASSOCIATED`) |
| Status oficial protegido | **provado por teste e por schema** |
| Motor opera sem Gemini | **provado por teste** |
| Cache, limites, circuit breaker | **implementados e testados** |
| Tabela própria | `gemini_analysis` (migration 0014) |
| Testes | **29 unitários + 11 integração + 745 suíte** |
| Endpoint validado por HTTP | **20/20** |
| Chave da API | **ausente** — estado `CONFIGURACAO_AUSENTE` |

**A IA não foi chamada de verdade**: não há credencial neste ambiente. Tudo o
que está provado foi provado com dublês e com o caminho real de banco.

---

## 2. Diagnóstico inicial

Auditoria do repositório antes de qualquer alteração:

| Descoberta | Impacto na implementação |
|---|---|
| Routers em `app/api/routers/` (operacao, dados, fontes, config) | Endpoint entrou em `operacao.py`, junto de `/reconciliations/{id}` |
| Contratos em `app/api/schemas.py` (Pydantic) | Contratos novos em arquivo próprio |
| **`app/domain/` proíbe `pydantic`** (teste de arquitetura) | Contratos foram para `app/api/schemas_gemini.py` |
| `ReconciliacaoDetalhe` já traz associação + 5 evidências | Contexto da IA reusa essa estrutura |
| `Errors`: `NaoEncontrado(recurso, id)`, `LimiteExcedido()` **sem argumentos** | Ajustado — o detalhe do limite vai na coluna `detalhe` |
| `Event` usa `usina_nome` e `energia_restringida_mwh` | Campos corretos no contexto |
| Settings com `env_prefix="FLEXCURTAIL_"`, `SecretStr`, `_tem_segredo` | 20 novas variáveis seguindo o padrão |
| Migration head `0013_source_health` | Nova `0014_gemini_analysis` |
| `LimiteExcedido` já mapeia HTTP 429 | Reaproveitado |

---

## 3. Arquitetura

```
app/
├── api/
│   ├── schemas_gemini.py      ← contratos (Pydantic) — camada HTTP
│   └── routers/operacao.py    ← POST /reconciliations/{id}/analysis
├── application/
│   └── analise_gemini.py      ← contexto, limites, cache, orquestração
├── infrastructure/
│   └── gemini.py              ← adaptador HTTP puro (sem banco)
└── persistence/
    └── schema.py              ← GeminiAnalysis
```

### Separação de responsabilidades

| Camada | Sabe | Não sabe |
|---|---|---|
| `infrastructure/gemini.py` | HTTP, retry, circuit breaker | banco, regras, contexto |
| `application/analise_gemini.py` | banco, contexto, cache, limites | detalhes de HTTP do provedor |
| `api/routers` | autenticação, contrato | como o contexto é montado |

O adaptador recebe `(prompt, schema)` e devolve estado tipado. Isso permite
testá-lo sem banco e a orquestração sem rede.

### Por que os contratos não estão no domínio

Há um teste de arquitetura que proíbe `pydantic`, `fastapi` e `sqlalchemy` em
`app/domain/`. Os contratos são de fronteira HTTP, então pertencem à API. **Se o
Gemini for removido um dia, nenhuma regra de domínio muda.**

---

## 4. Fluxo de análise

```
POST /reconciliations/{id}/analysis
      │
      ├─ autenticação (cookie de sessão)  → 401 se ausente
      │
      ├─ montar_contexto(id)              → 404 se não existe
      │     evento + associação + 5 evidências
      │     assinatura = SHA-256(conteúdo)
      │
      ├─ cache (mesma assinatura, < 1h)   → devolve sem chamar a API
      │
      ├─ limites do usuário (hora/dia)    → 429 se excedido
      │
      ├─ sem chave?                       → CONFIGURACAO_AUSENTE, sem chamada
      │
      ├─ Gemini (schema restrito)
      │
      └─ resposta = bloco oficial (do banco) + bloco interpretativo (da IA)
```

### O status oficial é injetado depois

```python
# application/analise_gemini.py
return AnaliseGeminiOut(
    status_oficial=ctx.veredito,          # ← do banco
    confianca_oficial=ctx.confianca,      # ← do banco
    justificativa_oficial=ctx.justificativa,  # ← do banco
    ...
    resumo=interpretativo["resumo"],      # ← da IA
```

Nunca há leitura do status a partir da resposta do modelo.

---

## 5. Como o status oficial é protegido

Três camadas independentes. Qualquer uma sozinha bastaria; as três juntas
tornam a violação impossível por construção.

### Camada 1 — O schema enviado ao provedor não tem o campo

```python
SCHEMA_RESPOSTA = {
    "properties": {
        "resumo", "interpretacao", "inconsistencias",
        "hipoteses", "nao_verificado", "recomendacoes",
        "informacoes_adicionais",
    },
}
```

O Gemini valida o JSON contra esse schema. Ele **não consegue expressar** uma
alteração de status — não há campo para isso.

### Camada 2 — A normalização descarta campos desconhecidos

```python
def _normalizar_interpretativo(carga):
    return {
        "resumo": _texto("resumo"),
        "interpretacao": _texto("interpretacao"),
        ...
    }
```

Se o modelo inventar `status_oficial: "ASSOCIATED"`, a chave é ignorada.

### Camada 3 — O backend sobrescreve com o valor do banco

Mesmo que as duas anteriores falhassem, `status_oficial=ctx.veredito` vem do
registro lido no início da requisição.

### Teste que prova

```python
def test_modelo_tentando_alterar_status_e_ignorado(...):
    carga_maliciosa = {..., "status_oficial": "ASSOCIATED", "veredito": "ASSOCIATED"}
    resposta = a.analisar(associacao_real, solicitante_id="teste-user")
    assert resposta.status_oficial == veredito_banco
```

Executado sobre uma associação real do banco de teste.

---

## 6. Contratos

`app/api/schemas_gemini.py`

| Modelo | Papel |
|---|---|
| `AnaliseIn` | entrada: `associacao_id`, `forcar` |
| `AnaliseGeminiOut` | resposta completa, `extra="forbid"` |
| `FatoVerificado` | campo + valor + fonte (tabela/campo) |
| `EvidenciaResumida` | as 5 evidências como estão no banco |
| `ReferenciaDados` | rastreabilidade da consulta |
| `UsoTokens` | consumo da chamada |
| `EstadoAnalise` | estado + detalhe + versão do prompt |

### Blocos com naturezas distintas

| Bloco | Campos | Origem |
|---|---|---|
| **Determinístico** | `status_oficial`, `confianca_oficial`, `justificativa_oficial`, `fatos`, `evidencias`, `referencia` | banco |
| **Interpretativo** | `resumo`, `interpretacao`, `inconsistencias`, `hipoteses`, `nao_verificado`, `recomendacoes`, `informacoes_adicionais` | IA |
| **Metadados** | `estado`, `uso` | backend |

---

## 7. Minimização de dados

O contexto enviado contém **apenas**:

```json
{
  "evento": {"evento_id","ons_id","inicio","fim","subsistema","usina","energia_mwh","origem"},
  "associacao": {"veredito_oficial","confianca_oficial","justificativa_oficial","regra","regra_versao","origem"},
  "evidencias": [5 itens com tipo, resultado, mensagem, campos comparados]
}
```

**Não** contém: nome ou e-mail de usuário, token de sessão, hash de senha, ids
de outras associações, preços de outros eventos, ou qualquer coisa que permita
reconstruir a base.

Serialização compacta (`separators=(",",":")`) reduz tokens de entrada.

---

## 8. Controle de tokens e custos

### Configuração (20 variáveis)

| Variável | Padrão | Função |
|---|---|---|
| `FLEXCURTAIL_GEMINI_API_KEY` | — | credencial (só no backend) |
| `FLEXCURTAIL_GEMINI_MODELO` | `gemini-2.5-flash` | troca de modelo sem deploy |
| `FLEXCURTAIL_GEMINI_BASE_URL` | `.../v1beta` | endpoint |
| `FLEXCURTAIL_GEMINI_TIMEOUT_S` | 30 | timeout por chamada |
| `FLEXCURTAIL_GEMINI_MAX_TENTATIVAS` | 2 | retry |
| `FLEXCURTAIL_GEMINI_MAX_TOKENS_ENTRADA` | 12.000 | teto de contexto |
| `FLEXCURTAIL_GEMINI_MAX_TOKENS_SAIDA` | 1.200 | teto de resposta |
| `FLEXCURTAIL_GEMINI_TEMPERATURA` | 0.2 | consistência técnica |
| `FLEXCURTAIL_GEMINI_CIRCUITO_LIMITE` | 3 | falhas até abrir |
| `FLEXCURTAIL_GEMINI_CIRCUITO_ESPERA_S` | 120 | tempo aberto |
| `FLEXCURTAIL_GEMINI_LIMITE_POR_HORA` | 30 | por usuário |
| `FLEXCURTAIL_GEMINI_LIMITE_POR_DIA` | 200 | por usuário |
| `FLEXCURTAIL_GEMINI_CACHE_TTL_S` | 3.600 | validade do cache |
| `FLEXCURTAIL_GEMINI_CUSTO_ENTRADA_POR_MILHAO` | 0.30 | relatório de custo |
| `FLEXCURTAIL_GEMINI_CUSTO_SAIDA_POR_MILHAO` | 2.50 | relatório de custo |

### Três camadas de proteção

| Camada | Onde | Comportamento |
|---|---|---|
| **Circuit breaker** | adaptador | após 3 falhas seguidas, para de tentar por 120 s |
| **Limites por usuário** | PostgreSQL | conta análises da hora e do dia |
| **Cache** | PostgreSQL | mesma assinatura + < 1 h ⇒ não chama a API |

### Cache e invalidação

A chave é a **assinatura**: SHA-256 de `(versão do prompt, veredito, confiança,
justificativa, evidências)`. Se a associação ou qualquer evidência mudar, a
assinatura muda e o cache é descartado automaticamente — sem TTL curto nem
invalidação manual.

### Preparado para Batch API e Context Caching

A interface do adaptador (`gerar(prompt_sistema, prompt_usuario, json_schema)`)
isola o transporte. Trocar para Batch exige um método novo, não uma reescrita.

**Não implementados** porque, com uma análise por vez e contexto de ~500 tokens,
não há benefício econômico comprovado.

---

## 9. Segurança

| Requisito | Implementação |
|---|---|
| Chave só no backend | `SecretStr` + header `x-goog-api-key` (nunca na URL) |
| Chave não vaza em erro | `_limpar_segredo` em toda mensagem |
| Autenticação | cookie de sessão + `UsuarioAtual` |
| Validação de entrada | `extra="forbid"`, `min_length`, `max_length` |
| Validação de saída | schema do provedor + normalização defensiva |
| Prompt injection | schema sem campo de status + normalização + status do banco |
| Conteúdo externo | o contexto é montado de campos tipados, nunca de texto livre |
| Logging | sem chave, sem dados pessoais, sem justificativa completa |

### O que a IA não pode fazer

Não altera dados (não há `update`/`delete` no módulo — há teste que verifica).
Não modifica evidências. Não toca auditoria. Não aprova associações. Não infere
fatos fora do contexto.

---

## 10. Persistência

`gemini_analysis` — tabela própria, migration `0014_gemini_analysis`.

| Coluna | Conteúdo |
|---|---|
| `id` | `GA-{assinatura[:16]}-{timestamp}` |
| `associacao_id` | FK para `reconciliation` (só leitura) |
| `solicitante_id` | quem pediu |
| `assinatura` | chave do cache |
| `modelo`, `versao_prompt` | rastreabilidade da geração |
| `estado`, `detalhe` | resultado da operação |
| `tokens_entrada`, `tokens_saida`, `latencia_ms` | consumo |
| `resumo`, `conteudo` | resultado (JSON) |
| `criado_em` | data |

**Por que tabela separada:** análise de IA é interpretação, não fato
reconciliado. Misturá-la com `audit_event` contaminaria a trilha com conteúdo
não determinístico.

Nenhum registro existente é alterado. A migration só cria.

---

## 11. Interface

`AnaliseGeminiComponent` — dentro do modal de detalhe da reconciliação.

### Estrutura visual

| Bloco | Aparência | Rótulo |
|---|---|---|
| **Motor determinístico** | borda sólida neutra | "não gerado por IA" |
| **Interpretação da IA** | borda **tracejada ciano** | "sujeita a erro" |

A distinção não é decorativa: se o usuário confundir os dois, a análise perde
o valor.

### Seções da análise

Resumo · Interpretação · Inconsistências · Hipóteses (com tag "não
confirmadas") · Recomendações · Informações adicionais · Não verificado.

### Estados tratados

| Estado | Mensagem ao usuário |
|---|---|
| `CONFIGURACAO_AUSENTE` | "O analista precisa de chave no servidor. Nenhum dado foi enviado." |
| `QUOTA_EXCEDIDA` | "A cota do provedor foi atingida. Tente mais tarde." |
| `LIMITE_EXCEDIDO` | 429 com mensagem do backend |
| `FALHA_PROVEDOR` | erro + "o motor não depende desta análise" |
| `RESPOSTA_INVALIDA` | resposta malformada, sugere nova tentativa |
| `CIRCUITO_ABERTO` | indisponível por falhas repetidas |
| Erro de rede | "não foi possível concluir a chamada" |

### Metadados exibidos

Modelo · tokens (entrada+saída) · latência · origem (cache) · versão do prompt ·
evidências consultadas.

---

## 12. Como operar

### Desabilitar o Gemini

Duas formas:

1. **Não definir** `FLEXCURTAIL_GEMINI_API_KEY` — o endpoint devolve
   `CONFIGURACAO_AUSENTE` e o painel explica que a IA não está configurada.
2. **Não chamar** o endpoint — a interface só consulta quando o usuário clica.

O motor de reconciliação **nunca** importa a camada de IA. Há teste que falha se
alguém adicionar esse import.

### Trocar de modelo

```
FLEXCURTAIL_GEMINI_MODELO=gemini-2.5-pro
```

Sem alterar código. O modelo usado fica registrado em cada análise.

### Migrar para modalidade paga

1. Obter a chave no Google AI Studio / Vertex.
2. Definir `FLEXCURTAIL_GEMINI_API_KEY` no ambiente do backend.
3. Ajustar `LIMITE_POR_HORA` / `LIMITE_POR_DIA` conforme o orçamento.
4. Monitorar consumo: `SELECT modelo, SUM(tokens_entrada), SUM(tokens_saida)
   FROM gemini_analysis GROUP BY modelo;`

### Consultar consumo

```sql
-- Consumo por dia
SELECT DATE(criado_em) AS dia,
       COUNT(*) AS analises,
       SUM(tokens_entrada) AS entrada,
       SUM(tokens_saida) AS saida,
       ROUND(AVG(latencia_ms)) AS latencia_media_ms
FROM gemini_analysis
GROUP BY 1 ORDER BY 1 DESC LIMIT 30;

-- Taxa de falha por estado
SELECT estado, COUNT(*) FROM gemini_analysis GROUP BY 1 ORDER BY 2 DESC;
```

---

## 13. Testes

### Unitários — `tests/test_gemini_analyst.py` (29)

| Bloco | Cobre |
|---|---|
| Adaptador | sem chave, sucesso, schema, header, 429, 4xx, timeout, resposta vazia, circuito, chave não vaza |
| Extração | múltiplas partes, ausência, uso malformado |
| **Schema protege status** | não há campo de status/veredito/confiança |
| Normalização | lista, string, tipo inesperado, ausente, `None` |
| **Prompt injection** | modelo devolve status → descartado |
| Resposta tipada | blocos separados, `extra="forbid"` |
| Rastreabilidade | versão do prompt, prompt sem dados de exemplo |

### Integração — `tests/test_gemini_integracao.py` (11)

Rodam contra o banco de teste real:

| Teste | Prova |
|---|---|
| `test_status_oficial_vem_do_banco` | resposta = veredito do banco |
| `test_modelo_tentando_alterar_status_e_ignorado` | injeção descartada |
| `test_analise_persistida_em_tabela_propria` | grava em `gemini_analysis` |
| `test_analise_persistida...` | **auditoria e reconciliação com contagem inalterada** |
| `test_sem_chave_devolve_estado_honesto` | sem chamada, sem resumo |
| `test_cache_evita_segunda_chamada` | 1 chamada para 2 pedidos |
| `test_forcar_ignora_cache` | `forcar=True` refaz |
| `test_evidencias_na_resposta` | 5 evidências |
| `test_evento_inexistente_levanta_404` | 404 |
| `test_reconciliacao_nao_importa_gemini` | **motor independente** |
| `test_modulo_de_ia_nao_escreve_em_tabelas_oficiais` | sem `delete`/`update` |

### Resultado da suíte

```
745 passed, 7 skipped
```

Os 7 skips são os testes de integração quando rodam sem seed de associações no
banco de teste recriado — o próprio teste declara o motivo.

### Endpoint por HTTP — `scripts/validar_gemini_http.py` (20 verificações)

```
[PASS] 401 sem autenticacao
[PASS] login demo
[PASS] detalhe via motor
[PASS] endpoint de analise responde — HTTP 200
       estado da analise: CONFIGURACAO_AUSENTE
[PASS] status_oficial presente — ASSOCIATED vs ASSOCIATED
[PASS] bloco de fatos preenchido — 5 fatos
[PASS] evidencias retornadas — 5 evidencias
[PASS] referencia rastreavel — regra=2026.1
[PASS] 404 para associacao inexistente
[PASS] motor continua respondendo — total=26844
[PASS] health/ready OK
```

### E2E

**64/64 PASS**, exit=0, banco original intacto (8/8/32).

---

## 14. Defeitos encontrados e corrigidos

| # | Defeito | Correção |
|---|---|---|
| 1 | Contratos em `domain/` violavam teste de arquitetura | Movidos para `api/schemas_gemini.py` |
| 2 | **Cache devolvia `status_oficial=""`** | `_resposta_de_registro` passou a receber o contexto |
| 3 | Campos `usina` / `energia_mwh` inexistentes em `Event` | `usina_nome` / `energia_restringida_mwh` |
| 4 | `NaoEncontrado` e `LimiteExcedido` com assinatura errada | Ajustados ao contrato real |
| 5 | Teste de append-only falhava por sequence dessincronizada | `setval` antes do INSERT (fragilidade pré-existente) |
| 6 | Teste de timeout mascarado por retry do Settings real | `max_tentativas=1` explícito |
| 7 | Cache vazando entre testes | Fixture `autouse` limpando só `gemini_analysis` |
| 8 | Migration não aplicada no isolado → HTTP 500 | `alembic upgrade head` no banco isolado |

O **defeito 2** era o mais relevante: um cache hit devolvia a análise
interpretativa sem o status oficial. Violava exatamente o contrato que a IA não
pode violar — e foi pego pelo teste de evidências, não por inspeção.

---

## 15. Métricas

| Métrica | Valor |
|---|---|
| Bundle inicial (frontend) | 286,00 kB (era 285,99) |
| Gzip | 80,67 kB |
| Tabela nova | 1 (`gemini_analysis`, 15 colunas, 3 índices) |
| Endpoints novos | 1 |
| Variáveis de ambiente novas | 20 |
| Arquivos criados | 6 |
| Arquivos alterados | 4 |
| Linhas de teste | ~700 |

### Tokens e latência

**Não medidos em chamada real** — sem credencial. O backend já registra
`tokens_entrada`, `tokens_saida` e `latencia_ms` por análise, então a medição
existe a partir da primeira chamada real.

---

## 16. Limitações

| # | Limitação | Impacto |
|---|---|---|
| 1 | **Nenhuma chamada real ao Gemini** | análise nunca foi validada contra o provedor |
| 2 | Modelo padrão (`gemini-2.5-flash`) não verificado neste ambiente | pode exigir ajuste de nome |
| 3 | Batch API / Context Caching não implementados | justificado: sem ganho em 1 análise |
| 4 | `gemini_max_tokens_entrada` não é imposto antes da chamada | o contexto é pequeno (~500 tokens), mas não há truncamento explícito |
| 5 | Análise agregada (por período/subsistema) não implementada | preparada: a interface aceita qualquer contexto |
| 6 | Sem streaming | resposta vem completa |

### Sobre a limitação 1

Isto é deliberado e declarado: **não há chave Gemini neste ambiente**. Tudo o
que foi provado usou dublês que reproduzem o envelope real da API
(`candidates[0].content.parts[].text` + `usageMetadata`).

O caminho real de banco, cache, limites, persistência e proteção do status foi
exercitado com dados verdadeiros.

---

## 17. Preparado para o Processo 2

| Módulo | O que já existe | O que falta |
|---|---|---|
| **Gemini Intelligence** | `montar_contexto` por associação; agregações em SQL | consultas agregadas (período, subsistema), detecção de anomalia |
| **Gemini Copilot** | schema restrito, normalização defensiva, auditoria | ferramentas de leitura + orquestração de tool calls |
| **Relatórios** | memória de cálculo e indicadores já determinísticos | template de relatório + geração |

### Recomendações para o Processo 2

1. **Obter a chave e rodar uma chamada real** antes de qualquer expansão. Toda
   a confiança no adaptador vem de dublês.
2. **Medir tokens reais** por tipo de evento (ASSOCIATED vs INSUFFICIENT) — o
   contexto muda de tamanho conforme as evidências.
3. **Implementar truncamento explícito** de contexto se as análises agregadas
   crescerem.
4. **Avaliar Batch API** quando houver análise em lote de período — aí o ganho
   é real.
5. **Considerar Vertex AI** em vez de AI Studio se houver requisito de
   residência de dados ou SLA.
6. **Não enviar dados de produção** enquanto não houver avaliação das condições
   de tratamento do provedor.

---

## 18. Classificação

| # | Critério | Estado |
|---|---|---|
| 1 | Gemini Analyst integrado | **PASS** |
| 2 | Análise de eventos reais autorizados | **PASS COM RESSALVA** — caminho real até o provedor, chamada mockada |
| 3 | Dados rastreáveis | **PASS** — `ReferenciaDados` + assinatura SHA-256 |
| 4 | Resposta validada por schema | **PASS** — schema do provedor + Pydantic `extra="forbid"` |
| 5 | Status oficial protegido | **PASS** — 3 camadas + teste com injeção |
| 6 | Interface integrada | **PASS** |
| 7 | Consumo monitorado | **PASS** — tokens, latência, modelo por análise |
| 8 | Cache e limites funcionando | **PASS** — testados |
| 9 | Motor opera sem Gemini | **PASS** — testado |
| 10 | Testes aprovados | **PASS** — 745 + 29 + 11 + 20 |
| 11 | Documentação e relatório | **PASS** |

# `PASS WITH RESERVATIONS`

**Ressalva única:** nenhuma chamada real à Gemini API foi executada, porque não
há credencial neste ambiente. Todo o resto — contexto, cache, limites,
persistência, proteção do status, interface, independência do motor — foi
implementado e provado com dados e caminhos reais.

---

## 19. Arquivos

### Criados

| Arquivo | Papel |
|---|---|
| `app/api/schemas_gemini.py` | contratos Pydantic |
| `app/application/analise_gemini.py` | contexto, limites, cache, orquestração |
| `app/infrastructure/gemini.py` | adaptador HTTP |
| `migrations/versions/0014_gemini_analysis.py` | tabela |
| `tests/test_gemini_analyst.py` | 29 testes unitários |
| `tests/test_gemini_integracao.py` | 11 testes de integração |
| `scripts/validar_gemini_http.py` | validação do endpoint |
| `frontend/src/app/data-access/analise.model.ts` | modelos |
| `frontend/src/app/data-access/analise.service.ts` | serviço |
| `frontend/src/app/features/reconciliacao/analise-gemini.component.ts` | painel |
| `frontend/src/app/features/reconciliacao/analise-gemini.component.scss` | estilos |

### Alterados

| Arquivo | Mudança |
|---|---|
| `app/core/config.py` | +20 variáveis Gemini |
| `app/persistence/schema.py` | +`GeminiAnalysis` |
| `app/api/routers/operacao.py` | +endpoint |
| `tests/test_migrations_db.py` | correção de sequence (pré-existente) |
| `frontend/.../reconciliacao.component.ts` | painel integrado |

**Nenhuma alteração em:** regras de reconciliação, cálculos, evidências,
auditoria, contratos existentes, autenticação.

---

## 20. Banco de dados

| Banco | `gemini_analysis` | `event` | `reconciliation` | `audit_event` |
|---|---|---|---|---|
| Original | **não criada** | 222.096 | 7.546 | 32 |
| Isolado | criada | 222.096 | 26.844 | 55 |
| Teste | criada | — | — | — |

A migration **não foi aplicada no banco original** — deliberado. Ele permanece
exatamente como estava.

Nenhum trigger desabilitado. Nenhum registro removido. Nenhum reset destrutivo.

---

## Aguardo autorização

Não iniciei o Processo 2. Não realizei deploy. A chave da Gemini API precisa ser
fornecida para a primeira chamada real.
