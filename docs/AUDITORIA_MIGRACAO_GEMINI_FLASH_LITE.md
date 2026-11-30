# Auditoria e preparação de migração — Gemini Flash-Lite

**Data:** 29/11/2026 · **Chamadas reais nesta tarefa:** **0** · **Resultado:** `DIAGNÓSTICO CONCLUÍDO — AGUARDANDO AUTORIZAÇÃO`

---

## Correção de premissa — leia antes do resto

A tarefa afirma:

> Existe um histórico anterior de execução bem-sucedida com o modelo
> `gemini-3.5-flash-lite`, que precisa ser recuperado.

**Esse histórico não existe neste projeto.**

Busquei em todas as fontes possíveis:

| Fonte | Resultado |
|---|---|
| `*.md`, `*.py`, `*.json`, `*.ts`, `.env*` (exceto `node_modules`/`.venv`) | **0** ocorrências de `flash-lite` |
| Backups do `.env` (2 arquivos) | modelo sempre `gemini-2.5-flash` |
| `.env` atual | `gemini-2.5-flash` |
| Registros em `gemini_analysis` | 3 registros, todos `gemini-2.5-flash` |
| Backups `.json` de validação (2) | `gemini-2.5-flash` |
| Dumps `.dump` do banco (3) | **falso positivo** — casaram por "3.5" numérico em binário; **0** identificadores Gemini dentro |

### Histórico real das chamadas reais

| # | Data | Modelo | Resultado |
|---|---|---|---|
| 1 | 28/11 15:45 | `gemini-2.5-flash` | HTTP 200, `RESPOSTA_INVALIDA` (schema MAIÚSCULO) |
| 2 | 28/11 18:11 | `gemini-2.5-flash` | HTTP 200, `MAX_TOKENS` |
| 3 | 29/11 10:11 | `gemini-2.5-flash` | **HTTP 404** — modelo descontinuado |

**O modelo que respondeu HTTP 200 foi `gemini-2.5-flash`** — e nas duas vezes a
resposta **não** foi utilizável. Nunca houve execução bem-sucedida de nenhum
módulo Gemini.

### O modelo existe, oficialmente

O `gemini-3.5-flash-lite` **é real** e está em GA. A confusão provável é que ele
exista na documentação do Google, não no histórico do FlexCurtail.

**A preparação continua válida** — o modelo é um candidato legítimo. Mas ela é
uma **migração nova**, não a recuperação de algo que funcionou.

---

## A. Histórico comprovado

### O que as chamadas HTTP 200 realmente provaram

| Execução | HTTP | `finishReason` | Tokens (in/out) | Parser |
|---|---|---|---|---|
| 1 | 200 | STOP | 787 / 36 | **falhou** — texto não-JSON |
| 2 | 200 | **MAX_TOKENS** | 0 / 0 (não capturado) | não alcançado |

**HTTP 200 comprovou apenas:** autenticação aceita, modelo existia, endpoint
correto, conectividade OK.

**Nunca comprovou:** JSON válido, parser funcionando, schema respeitado, módulo
funcional.

### A distinção que a tarefa pede

| Nível | Estado |
|---|---|
| Modelo que **respondeu** | `gemini-2.5-flash` (via 200 e via 404) |
| Modelo que **produziu resposta válida** | **nenhum** |
| Modelo que **passou pelo parser** | **nenhum** |
| Módulo com **execução funcional comprovada** | **nenhum** dos quatro |

**Limitação da evidência:** não há registro de sucesso para recuperar. Qualquer
migração parte de zero em termos de resposta válida.

---

## B. Diagnóstico do modelo

### Identificador confirmado

```
gemini-3.5-flash-lite
```

Verificado em `docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-5-flash-lite`.

| Especificação | Valor |
|---|---|
| **Context window** | **1.048.576** tokens |
| **Maximum output tokens** | **65.536** |
| Launch stage | **GA** |
| Release date | 21/07/2026 |
| Retirement date | 21/07/2027 ou depois |
| Regiões | `us`, `eu` |
| Thinking | **Suportado** |
| System instructions | **Suportado** |
| Structured output | **Suportado** |
| Function calling | **Suportado** |

### Descoberta que muda o orçamento

A documentação diz:

> 3.5 Flash-Lite **defaults to minimal thinking**, which optimizes for speed and
> cost efficiency. This is ideal for high-throughput classification, routing, or
> **JSON extraction tasks**.

E oferece níveis: `thinking_level.MINIMAL` (default), `LOW`, `MEDIUM`, `HIGH`.

**Isso é a diferença central em relação ao 2.5-flash.**

O `gemini-2.5-flash` consumia ~600–900 tokens de raciocínio dentro de
`maxOutputTokens` — foi por isso que 1.200 truncou. O 3.5 Flash-Lite **gasta
muito menos por padrão**.

| Modelo | Raciocínio típico | Impacto no orçamento |
|---|---|---|
| `gemini-2.5-flash` | ~600–900 tokens | 1.200 truncava |
| `gemini-3.5-flash-lite` | **mínimo por padrão** | 4.000 é folgado |

### Compatibilidade dos parâmetros que enviamos

O `GeminiCliente` envia exatamente:

| Parâmetro | Suportado pelo 3.5 Flash-Lite? | Base |
|---|---|---|
| `systemInstruction` | **SIM** | doc: "System instructions Supported" |
| `contents[].role/parts` | **SIM** | API REST padrão |
| `generationConfig.temperature` | **SIM** | parâmetro padrão de geração |
| `generationConfig.maxOutputTokens` | **SIM** | teto 65.536 |
| `generationConfig.responseMimeType` | **SIM** | doc: "Structured output Supported" |
| `generationConfig.responseSchema` | **SIM** | idem |
| `tools[].functionDeclarations` | **SIM** | doc: "Function calling" suportado |

**Nenhum parâmetro nosso é incompatível.** Não enviamos `thinkingConfig`, então
o modelo usa o default (`minimal`) — o que nos favorece.

### Classificação da compatibilidade (como pedido)

| Nível | Estado |
|---|---|
| **1. Documentada pelo Google** | **SIM** — todos os 7 parâmetros |
| **2. Identificada no código** | **SIM** — cliente não usa nada além dos 7 |
| **3. Comprovada por testes offline** | **PENDENTE** — testes não criados (tarefa proíbe implementar) |
| **4. Dependente de chamada real** | **SIM** — modelo aceitará nossa chave? ver abaixo |

### Risco não resolvido

O `gemini-2.5-flash` retornou 404 dizendo *"no longer available to **new
users**"*. O 3.5 Flash-Lite é GA e mais recente — mas **não há garantia de que a
chave tenha acesso**. Isso só uma chamada real resolve.

---

## C. Matriz dos módulos

| Módulo | Modelo candidato compatível | Ajustes necessários | Preparação offline |
|---|---|---|---|
| **Analyst** | `gemini-3.5-flash-lite` | **Nenhum no código.** Só `FLEXCURTAIL_GEMINI_MODELO` | **COMPATÍVEL** — usa `responseSchema`, suportado |
| **Intelligence** | `gemini-3.5-flash-lite` | **Nenhum no código.** Só a variável | **COMPATÍVEL** — idem |
| **Copilot** | `gemini-3.5-flash-lite` | **Nenhum no código.** Só a variável | **COMPATÍVEL COM RESSALVA** — ver abaixo |
| **Relatórios** | `gemini-3.5-flash-lite` | **Nenhum no código.** Só a variável | **COMPATÍVEL** — idem |

### A ressalva do Copilot

O Copilot usa **function calling** (`tools[].functionDeclarations`). O modelo
declara suporte, mas há uma diferença de comportamento entre modelos:

- O 3.5 Flash-Lite tem `thinking_level` configurável.
- Com thinking mínimo, o modelo pode ter **menos capacidade de decidir quando
  chamar uma ferramenta**.

Isso não é incompatibilidade — é **risco de qualidade**. Pode exigir
`thinking_level.LOW` ou `MEDIUM` para o Copilot, o que significaria
**aumentar** o orçamento dele, não reduzir.

**Registro como risco, não como problema.** Só a chamada real mostra.

---

## D. Orçamento recomendado

### Situação atual

| Módulo | Orçamento hoje |
|---|---|
| Analyst | 4.000 |
| Intelligence | 4.000 |
| Copilot | 4.000 |
| Relatórios | 4.000 |

### Recomendação

**Manter 4.000 em todos os quatro.**

Justificativa por módulo:

| Módulo | JSON esperado | Raciocínio (estimado) | 4.000 basta? |
|---|---|---|---|
| **Analyst** | ~715 tokens | ~100–300 (mínimo) | **SIM** — sobra ~3.000 |
| **Intelligence** | ~768 tokens | ~100–300 | **SIM** |
| **Relatórios** | ~647 tokens | ~100–300 | **SIM** |
| **Copilot** | livre (resposta conversacional) | ~100–300 | **SIM**, com folga para 2 turnos |

### Por que NÃO reduzir

Reduzir para 2.000 pareceria "eficiente", mas:

1. **Não há medição real.** O raciocínio "mínimo" é default documentado, não
   valor medido na nossa carga.
2. **O custo é por token consumido, não por token reservado.**
   `maxOutputTokens` é teto, não gasto. Baixar o teto não economiza nada se a
   resposta cabe — só arrisca truncar.
3. **A tarefa alerta:** *"Não confundir redução de preço por token com redução
   da quantidade de tokens consumidos."* O Flash-Lite é mais barato por token;
   isso não muda quantos tokens a resposta precisa.

### Por que NÃO aumentar

`maxOutputTokens` do modelo é **65.536**. Poderíamos usar 8.192 ou mais.

Mas nossos contratos cabem em ~800 tokens. Um teto de 4.000 é **5x o
necessário** com o raciocínio mínimo. Aumentar não melhora nada e reserva
orçamento à toa.

**Conclusão: 4.000 continua adequado.** Se a primeira chamada real mostrar
`MAX_TOKENS`, o ajuste é uma variável de ambiente.

---

## E. Plano de migração

**Nenhuma alteração de código é necessária.** Isso é o ponto principal.

| # | Alteração | Onde | Tipo |
|---|---|---|---|
| 1 | `FLEXCURTAIL_GEMINI_MODELO=gemini-3.5-flash-lite` | `backend/.env` | **1 linha, variável** |
| 2 | Atualizar comentário do campo `gemini_modelo` | `app/core/config.py` | documentação |
| 3 | Atualizar `.env.example` | `backend/.env.example` | exemplo |
| 4 | Atualizar docs (3 arquivos) | `docs/` | documentação |

### O que NÃO precisa mudar

| Componente | Motivo |
|---|---|
| `GeminiCliente` | parâmetros todos suportados |
| `gemini_tools.py` | `functionDeclarations` suportado |
| Os 4 schemas | `responseSchema` suportado |
| Os 4 parsers | contrato de resposta idêntico |
| Orçamento de 4.000 | suficiente com raciocínio mínimo |
| `_strip_code_fence`, filtro `thought`, diagnóstico | independentes de modelo |

### Testes a criar (quando autorizado)

| # | Teste |
|---|---|
| 1 | Config aceita `gemini-3.5-flash-lite` |
| 2 | Payload enviado não mudou (7 parâmetros) |
| 3 | Os 4 módulos referenciam o modelo configurado |
| 4 | Parser funciona com resposta simulada do modelo novo |
| 5 | Function calling do Copilot com payload simulado |
| 6 | Fallback preservado em cada módulo |

**Não criei esses testes** — a tarefa diz: *"Não implementar mudanças permanentes
nesta tarefa. Primeiro apresentar o diagnóstico e o plano de migração."*

---

## F. Riscos

| # | Risco | Gravidade | Mitigação |
|---|---|---|---|
| 1 | **A chave pode não ter acesso ao 3.5 Flash-Lite** | **ALTA** | só a chamada real prova; 404 repetiria |
| 2 | Copilot com thinking mínimo pode escolher mal as ferramentas | **MÉDIA** | testar; se falhar, `thinking_level.LOW` |
| 3 | `temperature: 0.2` pode ter efeito diferente no modelo novo | **BAIXA** | ajustável |
| 4 | Orçamento 4.000 pode revelar-se curto se o modelo pensar mais | **BAIXA** | variável de ambiente |
| 5 | Regiões `us`/`eu` — latência pode mudar | **BAIXA** | observar |
| 6 | **O histórico de sucesso não existe** | **INFORMATIVO** | migração começa de zero |

### Sobre o risco 1 — o mais sério

O 404 anterior disse *"no longer available to new users"*. A expressão "new
users" sugere que contas antigas mantêm acesso. Nosso projeto foi criado agora —
podemos ser "new users" também para o 3.5 Flash-Lite.

**Não há como saber sem chamar.** Isso deve ser dito com clareza antes de
autorizar.

---

## G. Integridade

| Verificação | Resultado |
|---|---|
| Banco ORIGINAL | **222.096 / 7.546 / 32** — idêntico ao baseline |
| Hash da cadeia de auditoria | `0f59ea1888091452` — **idêntico** |
| Evidências | **não alteradas** |
| Migrations | **nenhuma executada** |
| `.env` | **não modificado** (28/11 21:04) |
| `FLEXCURTAIL_GEMINI_MODELO` | **`gemini-2.5-flash`** — inalterado |
| Registro `FALHA_PROVEDOR` | **preservado** — 1 registro, intacto |
| Chamadas ao Gemini | **0** |
| Firecrawl / Resend / Devin | **0** |
| Porta 8000 | não tocada |
| Deploy | nenhum |

---

## H. Encerramento

### Modelo recomendado

# `gemini-3.5-flash-lite`

**Confirmado oficialmente.** GA, 1M de contexto, 65.536 de saída, com
`responseSchema` e `functionDeclarations`.

### É compatível com os quatro?

**Sim, tecnicamente** — os 7 parâmetros que enviamos são todos suportados.

**Com uma ressalva no Copilot:** thinking mínimo pode degradar a escolha de
ferramentas. Risco de qualidade, não de compatibilidade.

### Alterações necessárias

**Uma linha em `.env`.** Nenhuma mudança de código.

### Comprovado vs. dependente de chamada real

| Comprovado nesta tarefa | Depende de chamada real |
|---|---|
| Modelo existe e é GA | A chave tem acesso? |
| 7 parâmetros suportados | O modelo aceita nosso payload? |
| Orçamento 4.000 é suficiente por cálculo | `finishReason` real |
| Nenhum código precisa mudar | JSON completo e parser |
| Copilot: `functionDeclarations` suportado | O modelo chama ferramentas corretamente |

### O que eu preciso que você decida

1. **Autorizar a alteração do modelo** em `.env` (1 linha).
2. **Autorizar testes offline** para travar a configuração.
3. **Autorizar 1 chamada real** ao Analyst para validar acesso.

**Não alterei nada. Não chamei nada. Aguardo autorização.**
