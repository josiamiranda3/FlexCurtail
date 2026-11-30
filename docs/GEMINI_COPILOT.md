# Gemini Copilot — implementação

**Data:** 28/11/2026 · **Chamadas reais:** **0** · **Resultado:** `CONCLUÍDO COM RESTRIÇÕES`

---

## 1. Escopo identificado na documentação

`docs/GEMINI_ANALYST_V1.md` definia:

> | **Gemini Copilot** | schema restrito, normalização defensiva, auditoria | ferramentas de leitura + orquestração de tool calls |

**Escopo implementado:** ferramentas read-only + orquestração real de tool calling.
Nada além disso.

A documentação **não previa** interface de Copilot no frontend. Implementei mesmo
assim porque o projeto já tem precedente direto: o Analyst V1 possui
`analise-gemini.component.ts`, `analise.service.ts` e `analise.model.ts`. Seguir
o padrão existente é coerente; inventar um redesign não seria.

---

## 2. Arquitetura implementada

```
Pergunta do usuário
      │
      ▼
┌─────────────────────────────────────────┐
│ copilot.py (router)                     │  HTTP + sessão
└────────────────┬────────────────────────┘
                 ▼
┌─────────────────────────────────────────┐
│ CopilotGemini (application)             │  orquestração
│  · histórico limitado                   │
│  · loop de tool calling (≤4 turnos)     │
│  · validação de nome e argumentos       │
│  · persistência da conversa             │
└───────┬─────────────────────┬───────────┘
        ▼                     ▼
┌──────────────────┐  ┌──────────────────┐
│ copilot_tools    │  │ gemini_tools     │
│ (application)    │  │ (infrastructure) │
│                  │  │                  │
│ REGISTRO fechado │  │ gere_com_tools   │
│ 6 ferramentas    │  │ turno_modelo     │
│ somente leitura  │  │ turno_funcao     │
└────────┬─────────┘  └────────┬─────────┘
         ▼                     ▼
   SQLAlchemy (SELECT)    GeminiCliente
                          (reutilizado)
```

### Separação de responsabilidades

| Camada | Arquivo | Responsabilidade |
|---|---|---|
| Infraestrutura | `gemini_tools.py` | Protocolo HTTP de function calling |
| Aplicação (tools) | `copilot_tools.py` | Registro, validação, execução SQL |
| Aplicação (orquestração) | `copilot_gemini.py` | Loop, limites, persistência |
| Apresentação | `routers/copilot.py` | HTTP, sessão |
| Contratos | `schemas_copilot.py` | Pydantic |

---

## 3. Ferramentas disponíveis

Seis ferramentas, todas `SELECT`. O modelo escolhe; ele nunca escreve SQL.

| Ferramenta | Finalidade | Argumentos |
|---|---|---|
| `consultar_reconciliacoes` | Lista registros com veredito, confiança, subsistema, energia | `veredito`, `de`, `ate`, `subsistema`, `limite` |
| `resumo_por_veredito` | Contagem e percentual por veredito | `de`, `ate`, `subsistema` |
| `concentracao_por_subsistema` | Quais subsistemas concentram ocorrências | `de`, `ate` |
| `detalhar_evento` | Um evento/associação + as cinco evidências | `associacao_id` ou `evento_id` |
| `resumo_geral` | Panorama: totais e período coberto | — |
| `evidencias_com_falha` | Quais tipos de evidência mais falham | `de`, `ate` |

### O registro é um `dict` fechado

```python
REGISTRO: dict[str, Ferramenta] = {...}
```

Nome fora do registro é rejeitado. **Não há `getattr` dinâmico** — um erro de
digitação do modelo, ou um nome malicioso, não alcança outro símbolo do módulo.

### Todas as ferramentas devolvem envelope estruturado

```python
{
  "fonte": "reconciliation + event",
  "consultado_em": "...",
  "dados": [...],
  "vazio": false,
  "mensagem_vazio": "Nenhuma reconciliacao encontrada..."
}
```

`vazio` distingue **"não há dados"** de **"a consulta falhou"**. Sem isso o
modelo trataria os dois como iguais e inventaria uma explicação.

---

## 4. Fluxo de tool calling

Protocolo real da Gemini REST v1beta, não simulação:

```
1. POST com tools=[{functionDeclarations: [...]}]
2. Resposta: candidates[0].content.parts[0].functionCall = {name, args}
3. Orquestrador valida nome (registro) e argumentos
4. Executa a ferramenta (SELECT)
5. Anexa turno {role: "model", parts: [{functionCall}]}
6. Anexa turno {role: "function", parts: [{functionResponse}]}
7. Repete — até o modelo devolver texto, ou até o limite
```

### `role: "function"` é obrigatório

Sem ele a API rejeita a continuação. Está implementado e testado.

### Limites

| Limite | Valor | Motivo |
|---|---|---|
| `MAX_TURNOS` | 4 | Ida ao provedor. Acima é loop. |
| `MAX_FERRAMENTAS_POR_TURNO` | 3 | Excesso de chamadas numa rodada |
| `MAX_CHAMADAS_TOTAIS` | 6 | Teto absoluto por pergunta |
| `MAX_HISTORICO` | 12 | Contexto e custo |
| `MAX_LINHAS` | 25 | Resposta grande degrada a qualidade |

O contador de chamadas é **cumulativo por pergunta**. Sem ele, o modelo poderia
rodar `4 turnos × 3 ferramentas = 12` chamadas com o limite aparente de 3.

Testado: modelo que pede ferramenta indefinidamente para em `MAX_TURNOS` e
devolve `LIMITE_FERRAMENTAS`.

---

## 5. Contexto conversacional

### Persistência justificada

Duas tabelas novas:

| Tabela | Papel |
|---|---|
| `copilot_conversation` | Conversa (dono, título, timestamps) |
| `copilot_message` | Turnos (papel, conteúdo, ferramentas usadas, tokens) |

**Por que persistir:** "E no último mês?" só faz sentido com a pergunta
anterior. Memória de processo perderia a conversa a cada restart e não
funcionaria com múltiplas instâncias.

**Isolamento:** toda busca filtra por `usuario_id`. Pedir o id de outra pessoa
devolve **404**, não a conversa alheia. O `usuario_id` **nunca** vem do corpo
da requisição — vem da sessão.

Testado: usuário "intruso" tentando acessar conversa de "dono" recebe
`NaoEncontrado`.

---

## 6. Endpoints

| Método | Rota | Função |
|---|---|---|
| `POST` | `/api/v1/copilot/chat` | Envia pergunta, devolve resposta |
| `GET` | `/api/v1/copilot/conversations/{id}` | Histórico da conversa |
| `GET` | `/api/v1/copilot/tools` | Lista ferramentas (auditoria) |

Router próprio (`routers/copilot.py`) em vez de mais rotas em `operacao.py`,
que já concentra 20.

### `POST /copilot/chat`

```json
{
  "mensagem": "quais subsistemas concentram mais ocorrencias?",
  "conversa_id": null,
  "forcar": false
}
```

Resposta:

```json
{
  "conversa_id": "CV-...",
  "resposta": "...",
  "ferramentas_usadas": [
    {"nome": "concentracao_por_subsistema", "sucesso": true, "linhas": 4, "duracao_ms": 12}
  ],
  "fundamentada_em_dados": true,
  "limitacoes": [],
  "estado": {"estado": "CONCLUIDA", "turnos": 2, ...},
  "uso": {"entrada": 500, "saida": 80, "total": 580}
}
```

### `fundamentada_em_dados` — a transparência central

| Valor | Significado |
|---|---|
| `true` | Houve ≥1 ferramenta executada **com sucesso** |
| `false` | Conhecimento geral do modelo, ou todas as consultas falharam |

Sem esse campo, uma resposta inventada e uma resposta baseada em dados
pareceriam iguais — e o usuário atribuiria ao sistema números que a IA gerou.

### Nove estados

`CONCLUIDA` · `CONFIGURACAO_AUSENTE` · `FALHA_PROVEDOR` · `QUOTA_EXCEDIDA` ·
`RESPOSTA_INVALIDA` · `LIMITE_EXCEDIDO` · `CIRCUITO_ABERTO` ·
`LIMITE_FERRAMENTAS` · `CONVERSA_NAO_ENCONTRADA`

---

## 7. Frontend

| Arquivo | Papel |
|---|---|
| `data-access/copilot.model.ts` | Contratos espelhando o backend |
| `data-access/copilot.service.ts` | Chamadas HTTP |
| `features/copilot/copilot.component.ts` | Componente standalone |
| `features/copilot/copilot.component.html` | Template |
| `features/copilot/copilot.component.scss` | Estilos com tokens `--fc-*` |
| `app.routes.ts` | Rota `copilot` (lazy) |

### Decisões de interface

**Selo de fundamentação por turno.** Cada resposta do assistente mostra
`consultou dados` ou `sem consulta`. É o que impede o usuário de confundir
interpretação com fato.

**Ferramentas auditáveis.** O botão "Ver ferramentas" lista exatamente o que a
IA pode consultar, com aviso de que tudo é leitura.

**Falha honesta.** Em estado de erro, o turno mostra o motivo real, não texto
inventado.

**Detalhe das consultas.** Cada turno permite expandir quais ferramentas rodaram,
quantas linhas e quanto tempo levaram.

**Acessibilidade:** `role="log"`, `aria-live="polite"`, `aria-expanded`,
`prefers-reduced-motion`, foco visível.

**Responsivo:** quebra em 640px.

A chave da API **nunca** aparece no frontend — o navegador só fala com
`/copilot/*`.

### Build

```
Initial total: 287.12 kB (81.11 kB gzip)
```

O componente é **lazy** — quem não abre a tela não baixa o código.

Há um aviso de budget no `landing.component.scss` (22.34 kB vs 22 kB), que
**pré-existe** e não é deste trabalho.

---

## 8. Arquivos

### Criados — backend

| Arquivo | Linhas |
|---|---|
| `app/infrastructure/gemini_tools.py` | ~290 |
| `app/application/copilot_tools.py` | ~430 |
| `app/application/copilot_gemini.py` | ~430 |
| `app/api/schemas_copilot.py` | ~150 |
| `app/api/routers/copilot.py` | ~130 |
| `migrations/versions/0016_copilot.py` | ~95 |
| `tests/test_copilot_tools.py` | **37 testes** |
| `tests/test_copilot_conversa.py` | **19 testes** |

### Criados — frontend

`copilot.model.ts`, `copilot.service.ts`, `copilot.component.{ts,html,scss}`

### Modificados

| Arquivo | Mudança |
|---|---|
| `app/persistence/schema.py` | +`CopilotConversation`, +`CopilotMessage` |
| `app/main.py` | +registro do router |
| `app.routes.ts` | +rota `copilot` |

**Não alterado:** `gemini.py`, `analise_gemini.py`, `intelligence_gemini.py`,
motor determinístico, cálculo, evidências, auditoria.

**Analyst e Intelligence permanecem intactos.**

---

## 9. Testes

### Distribuição — 56 novos

| Arquivo | Testes | Cobre |
|---|---|---|
| `test_copilot_tools.py` | **37** | cenários 1–18 |
| `test_copilot_conversa.py` | **19** | cenários 19–29 |

### Mapa dos 32 cenários exigidos

| # | Cenário | Onde |
|---|---|---|
| 1 | Registro das ferramentas | `TestRegistro` (5) |
| 2 | Validação dos argumentos | `TestArgumentos` (5) |
| 3 | Execução autorizada | `TestComFerramenta` (2) |
| 4 | Ferramenta inexistente | `TestArgumentos::test_ferramenta_inexistente` |
| 5 | Argumentos inválidos | `TestArgumentos` (4) |
| 6 | Consultas sem resultado | `vazio` no envelope |
| 7 | Erros na execução | `executar_ferramenta` devolve `FALHA_CONSULTA` |
| 8 | **Todas somente leitura** | `TestSomenteLeitura` (3) |
| 9 | Resposta sem ferramenta | `TestSemFerramenta` |
| 10 | Solicitação de ferramenta | `TestComFerramenta` |
| 11 | Execução e retorno | `test_resultado_da_tool_vai_no_historico` |
| 12 | Continuação após tool response | idem |
| 13 | Múltiplas chamadas | `test_conversa_com_ferramentas_nao_altera_dominio` |
| 14 | **Bloqueio de loops** | `test_loop_de_tools_interrompido` |
| 15 | Limite excedido | `test_excesso_de_tools_no_turno_bloqueado` |
| 16 | Resposta inválida | `test_resposta_sem_candidatos` |
| 17 | Erro de comunicação | `test_erro_de_rede` |
| 18 | Ausência de API Key | `test_sem_chave_estado_honesto` |
| 19 | Criar/recuperar conversa | `TestConversa` (3) |
| 20 | Continuidade de contexto | `TestContinuidade` (2) |
| 21 | **Isolamento entre usuários** | `TestIsolamento` (2) |
| 22 | Histórico inexistente | `test_conversa_inexistente_404` |
| 23 | Limite de contexto | `test_historico_limitado` |
| 24 | Status oficial inalterado | `test_vereditos_inalterados` |
| 25 | Evidências inalteradas | `test_evidencias_inalteradas` |
| 26 | Cálculos inalterados | `test_conversa_com_ferramentas_nao_altera_dominio` |
| 27 | Auditoria inalterada | idem (`audit_event`) |
| 28 | Nenhuma escrita indevida | `test_so_escreve_nas_tabelas_do_copilot` |
| 29 | Contratos entrada/saída | `TestContrato` (3) |
| 30 | HTTP e erros | estados tipados |
| 31 | Integração com serviços | testes contra banco real |
| 32 | Build do frontend | **PASS** |

### A prova de somente-leitura não depende de inspeção

```python
def test_conversa_com_ferramentas_nao_altera_dominio(self, sessao_db):
    antes = {
        "reconciliation": ..., "evidence": ..., "audit": ...,
    }
    # Conversa com 3 ferramentas reais executadas
    r = cop.conversar(usuario_id="u1", mensagem="resuma a base por subsistema")
    depois = {...}
    assert depois == antes, f"Copilot alterou dados de dominio: {antes} -> {depois}"
```

Isso mede o banco antes e depois. Um `session.execute(text(...))` escondido no
código passaria pela inspeção de fonte, mas **não passaria por este teste**.

### Suíte completa

```
909 passed, 15 skipped
```

Eram 853. **+56 testes.**

Os 15 skips são testes de integração que exigem seed de associações no banco de
teste recriado.

---

## 10. Ruff e Mypy

| Ferramenta | Resultado |
|---|---|
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 62 source files** |

Três correções no caminho: `dict` sem type args em Pydantic, `Literal` para
severidade, e um bloco de rota sem fechamento em `app.routes.ts`.

---

## 11. Migrações e bancos

### Migration 0016

| Item | Valor |
|---|---|
| Nome | `0016_copilot` |
| Revisa | `0015_gemini_intelligence` |
| Operação | cria 2 tabelas novas |
| Altera dados existentes | **não** |

### Onde foi aplicada

| Banco | Migration | `copilot_conversation` |
|---|---|---|
| **Original** | `0013_source_health` | **ausente** |
| **Isolado** | `0016_copilot` | criada |
| Teste | `0016_copilot` | criada |

**Não aplicada no original**, conforme exigido.

### Integridade

| Grandeza | Original | Isolado |
|---|---|---|
| `event` | 222.096 | 222.096 |
| `reconciliation` | **7.546** | **26.844** |
| `evidence_association` | 37.730 | 134.220 |
| `audit_event` | 32 | 55 |
| Hash da cadeia | `0f59ea1888091452` | `55d9d0f23800dac1` |

**Idênticos ao baseline.**

---

## 12. Restrições e pendências

| # | Item | Estado |
|---|---|---|
| 1 | **Chamada real ao provedor** | bloqueada — exige autorização |
| 2 | Tool calling validado em produção | depende de #1 |
| 3 | Orçamento de tokens do Analyst | **não tocado** |
| 4 | Link do Copilot no menu de navegação | não feito — exigiria alterar o shell |
| 5 | Testes de componente Angular | não escritos |

### Sobre a pendência 2 — risco real

O Copilot usa `functionDeclarations`, um caminho **diferente** do Analyst e do
Intelligence (que usam `responseSchema`). Esse caminho nunca foi exercitado
contra o provedor real.

Os testes provam que o **payload está correto** e que o **parsing funciona**,
mas não que a API aceita o payload. É a mesma situação do Analyst antes da
primeira chamada: a estrutura estava certa e faltava um detalhe.

**Registro como risco, não como garantia.**

### Sobre a pendência 3

O Analyst sofreu `MAX_TOKENS` com `max_tokens_saida=1200` porque o
`gemini-2.5-flash` gasta orçamento raciocinando. O Copilot herda o mesmo valor.
Uma resposta conversacional com ferramentas tende a precisar de mais tokens
que uma análise estruturada.

**Não alterei** — a tarefa proíbe. Recomendo ajustar antes de qualquer chamada
real.

---

## 13. Confirmação: zero chamadas reais

| Provedor | Chamadas |
|---|---|
| Gemini | **0** |
| Resend | **0** |
| MCP | **0** |

Todos os testes usam transporte falso injetado. Nenhum acessa a rede.

Evidência adicional: `copilot_message` no banco isolado só tem registros dos
testes, que rodam no banco de teste descartável.

---

## 14. Situação final

# `CONCLUÍDO COM RESTRIÇÕES`

**Concluído porque:** backend e frontend implementados, integrados, documentados
e cobertos por 56 testes. Build do Angular passa. O motor determinístico opera
sem o Copilot. Nenhum banco do usuário foi alterado.

**Com restrições porque:** o caminho de `functionDeclarations` nunca foi
exercitado contra o provedor real. A garantia de leitura é comprovada por
medição de banco antes/depois, mas a comunicação com o Gemini é comprovada
apenas estruturalmente.

---

## 15. Pronto para uma chamada real?

**Sim, tecnicamente preparado.**

| Requisito | Estado |
|---|---|
| Endpoints registrados | **SIM** — 3 rotas |
| Ferramentas read-only | **SIM** — 6, verificadas |
| Tool calling real | **SIM** — protocolo `functionCall`/`functionResponse` |
| Limites de loop | **SIM** — 4 turnos, 6 chamadas |
| Isolamento de conversa | **SIM** — testado |
| Sem chave não chama | **SIM** |
| Frontend funcional | **SIM** — build passa |
| Status determinístico intacto | **SIM** — testado |
| Migration só no isolado | **SIM** |

### Antes de autorizar, considerar

1. **Ajustar `max_tokens_saida`** — 1.200 é pouco para o modelo de raciocínio.
2. **Escolher uma pergunta simples** na primeira chamada: `resumo_geral` exige
   uma ferramenta só e valida o ciclo completo com menos variáveis.

A primeira chamada do Copilot valida mais coisas que a do Analyst: além do
formato, valida o protocolo de duas idas (pedido de ferramenta + resposta
final).

---

## 16. Próximo processo

| # | Capacidade | Estado |
|---|---|---|
| 1 | Gemini Analyst V1 | 2 chamadas reais (MAX_TOKENS pendente) |
| 2 | Gemini Intelligence | implementado, sem chamada real |
| 3 | **Gemini Copilot** | **implementado**, sem chamada real |
| 4 | Relatórios inteligentes | não iniciado |

Não iniciei o item 4. Aguardo autorização.
