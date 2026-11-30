# Configuração do Gemini Analyst V1

**Data:** 28/11/2026 · **Escopo:** reconciliação completa de ambiente · **Chamadas reais:** nenhuma

---

## 1. Resumo

| Item | Estado |
|---|---|
| `FLEXCURTAIL_GEMINI_API_KEY` carregada | **PASS** |
| `gemini_configurado == True` | **PASS** |
| Modelo `gemini-2.5-flash` | **PASS** |
| `gemini_max_tentativas == 1` | **PASS** |
| Config coerente: Settings ↔ `.env.example` ↔ `.env` | **PASS** — 38 = 38 = 21 |
| Credencial em arquivo versionável | **PASS** — removida |
| MCP do ONS | **PASS** |
| Resend opcional | **PASS** |
| Chamadas ao Gemini / Resend / MCP | **0 / 0 / 0** |
| Testes | **775 passam** |

---

## 2. Diagnóstico inicial

A tarefa anterior modificou `config.py` e `.env.example`, mas **não** o `.env`.
A auditoria confirmou:

| Grandeza | Valor medido |
|---|---|
| Campos em `Settings` | 38 |
| Variáveis no `.env.example` | 30 (**8 ausentes**) |
| Variáveis no `backend/.env` | 18 (**0 Gemini**) |
| Variáveis no `.env` da raiz | 0 (arquivo inexistente) |

### Qual `.env` o backend carrega

`Settings` usa `env_file=".env"` — **relativo ao CWD do processo**.

```python
# prova: rodando com cwd=backend/
env_file resolvido: C:\...\Flexcurtail\backend\.env
arquivo existe: True
```

Os scripts (`rodar_suite.py`), o `e2e-isolado.ps1` e o uvicorn são todos
iniciados com `cd backend`, então **`backend/.env` é sempre o arquivo efetivo**.
Não há `.env` na raiz.

---

## 3. A credencial

### O que encontrei

A linha `FLEXCURTAIL_GEMINI_API_KEY` do `.env.example` tinha **53 caracteres**
de valor. Eu a havia deixado vazia na entrega anterior.

Caracterização **sem revelar o conteúdo**:

| Propriedade | Medida |
|---|---|
| Comprimento | 53 |
| Prefixo `AQ.` (Google AI Studio, formato novo) | **match** |
| Só `[A-Za-z0-9._-]` | sim |
| Contém palavra de placeholder | não |
| Estrutura JWT (3 segmentos) | não (2 segmentos) |
| Símbolos distintos | 38 de 53 |

### A decisão

O formato `AQ.` com 53 caracteres é o formato **atual** das chaves do Google AI
Studio (o formato antigo `AIza…` tem ~39). Some-se a isso: o usuário declarou
ter inserido a chave, e o valor aparecia **apenas** nesse arquivo — não era
placeholder, nem chave de outro provedor.

**Decisão: transferir.** O valor foi movido para `backend/.env` por leitura e
escrita em Python, sem passar por stdout, log ou variável de ambiente do shell.

> Ressalva registrada: a aparência do token **não é prova de validade**. A
> validade só será confirmada na chamada real. A decisão de transferir baseou-se
> na declaração do usuário + formato compatível + ausência de marcador de
> placeholder — não no formato isoladamente.

Se a chamada real devolver 401/403, a chave é inválida ou expirou; a correção é
substituir o valor no `.env`.

---

## 4. Arquivos modificados

| Arquivo | Mudança |
|---|---|
| `backend/.env` | **+3 variáveis**: `GEMINI_API_KEY` (transferida), `GEMINI_MODELO`, `GEMINI_MAX_TENTATIVAS=1` |
| `backend/.env.example` | **+8 variáveis** que faltavam; `SECRET_KEY` esvaziado; chave Gemini esvaziada |
| `.gitignore` | **+2 regras**: `*.bak`, `backups/env-*/` |

**Preservado integralmente no `.env`:** URL do banco, `SECRET_KEY`, CORS,
senhas, todas as 17 variáveis originais. Nenhuma duplicata.

---

## 5. Reconciliação completa

`.env.example` e `Settings` agora batem **exatamente**:

```
campos em Settings        : 38
variaveis no .env.example : 38
em Settings mas fora do exemplo : (nenhuma)
no exemplo mas fora de Settings : (nenhuma)
no .env mas fora de Settings    : (nenhuma)
```

### As 8 variáveis que faltavam

| Variável | Default | Por que faltava |
|---|---|---|
| `FLEXCURTAIL_API_PREFIX` | `/api/v1` | esquecida na documentação |
| `FLEXCURTAIL_SESSION_COOKIE` | `fc_session` | idem |
| `FLEXCURTAIL_DB_ECHO` | `false` | idem |
| `FLEXCURTAIL_ONSS_BASE_URL` | `https://dados.ons.org.br` | idem |
| `FLEXCURTAIL_GEMINI_BASE_URL` | `.../v1beta` | idem |
| `FLEXCURTAIL_GEMINI_MAX_TOKENS_ENTRADA` | `12000` | idem |
| `FLEXCURTAIL_GEMINI_CUSTO_ENTRADA_POR_MILHAO` | `0.30` | idem |
| `FLEXCURTAIL_GEMINI_CUSTO_SAIDA_POR_MILHAO` | `2.50` | idem |

Todas foram **documentadas**, não adicionadas ao `.env` — o padrão do código já
é o valor correto e a tarefa pediu para não explicitar o que não precisa.

### Duas correções de segurança no `.env.example`

| Variável | Antes | Depois |
|---|---|---|
| `FLEXCURTAIL_GEMINI_API_KEY` | **53 chars** (credencial) | vazio |
| `FLEXCURTAIL_SECRET_KEY` | `troque-esta-chave-em-producao` | vazio |

O segundo era um placeholder reconhecível — não era segredo — mas induzia a
copiar um valor fraco. Agora está vazio, com instrução de como gerar.

---

## 6. Configuração final do `.env`

```bash
# --- Gemini Analyst (IA) ---
FLEXCURTAIL_GEMINI_API_KEY=<a chave fornecida>
FLEXCURTAIL_GEMINI_MODELO=gemini-2.5-flash
FLEXCURTAIL_GEMINI_MAX_TENTATIVAS=1
```

Só três linhas explícitas. Todo o resto usa o default de `config.py`, que já
está correto:

| Parâmetro | Valor efetivo | Origem |
|---|---|---|
| `gemini_timeout_s` | 30.0 | default |
| `gemini_max_tokens_entrada` | 12.000 | default |
| `gemini_max_tokens_saida` | 1.200 | default |
| `gemini_temperatura` | 0.2 | default |
| `gemini_cache_ttl_s` | 3.600 | default |
| `gemini_limite_por_hora` | 30 | default |
| `gemini_limite_por_dia` | 200 | default |
| `gemini_circuito_limite` | 3 | default |
| `gemini_circuito_espera_s` | 120 | default |
| `gemini_base_url` | `.../v1beta` | default |

---

## 7. MCP do ONS

Correção anterior preservada e revalidada.

| Situação | Endpoint |
|---|---|
| `FLEXCURTAIL_ONS_MCP_URL` vazia | `https://mcp.dados.tiago.ons.org.br/` |
| preenchida | o valor configurado |
| argumento do construtor | precedência sobre a variável |

`ons_mcp_url` existe em `Settings` (`Settings.model_fields`) e o `getattr`
defensivo foi removido — há teste que falha se ele voltar.

**Nenhuma chamada ao servidor MCP.**

---

## 8. Resend

| Item | Estado |
|---|---|
| `FLEXCURTAIL_RESEND_API_KEY` | presente, **vazia** |
| Obrigatória | **não** |
| Confundida com Gemini | **não** — teste garante que uma não configura a outra |
| E-mail enviado | **nenhum** |

---

## 9. Segurança

### O incidente que eu criei e corrigi

Fiz backup de `.env` e `.env.example` antes de editar. O backup
`.env.example.bak` ficou com a credencial dentro, e `backups/` não estava no
`.gitignore`.

**Corrigido em três passos:**

1. O valor foi substituído no backup por
   `[REMOVIDO-DO-BACKUP-APOS-TRANSFERENCIA]`.
2. `.gitignore` ganhou `*.bak` e `backups/env-*/`.
3. Verificação: a chave existe em **exatamente um arquivo** — `backend/.env`.

Optei por **não** ignorar `backups/` inteiro: ele guarda artefatos legítimos
(baselines, resultados de execução) que devem ser versionados.

### Situação atual

| Verificação | Resultado |
|---|---|
| `backend/.env` no `.gitignore` | **sim** |
| `.env` da raiz | não existe |
| `.env.example` com segredo | **não** — todos vazios |
| Credencial em arquivo versionável | **não** |
| Histórico git com credencial | **não há repositório git** — nada foi commitado |
| Chave no frontend | **não** — só o endpoint interno |
| Chave em log | **não** — `_limpar_segredo` mascara |
| Arquivos contendo a chave | **1** (`backend/.env`) |

**Rotação de credencial: não necessária.** Sem repositório git, a chave nunca
saiu do disco local. Se um dia o projeto for versionado, o `.gitignore` já
protege.

---

## 10. Validação efetiva

Executada com o **mesmo carregamento do backend** (`cwd=backend`, `Settings()`):

```
  [PASS] 1. API key carregada
  [PASS] 2. gemini_configurado
  [PASS] 3. modelo gemini-2.5-flash
  [PASS] 4. max_tentativas == 1
  [PASS] 5. chave nao vazia

  todos passam: True
```

Pelo script completo (`verificar_config_gemini.py`):

| Verificação | Resultado |
|---|---|
| `gemini_api_key` definida | **True** (53 chars, valor não exibido) |
| `gemini_configurado` | **True** |
| `gemini_modelo` | `gemini-2.5-flash` |
| `gemini_max_tentativas` | **1** |
| `get_settings()` em runtime | **True / 1** (não apenas a instância direta) |
| `GeminiCliente()` instanciado | **configurado=True, modelo correto, 1 tentativa** |

O item "runtime" importa: `get_settings()` tem `@lru_cache`. Os **4 backends
que estavam rodando** carregaram o `.env` antigo; reiniciei um na porta 8010 e
confirmei `health/ready = 200`. Os demais processos continuam com config antiga
em memória e precisam de restart antes de qualquer uso real.

---

## 11. Testes

| Suíte | Resultado |
|---|---|
| `test_gemini_configuracao.py` | **30 passed** |
| Suíte completa | **775 passed, 7 skipped** |
| Ruff / Mypy | limpos |

Os 7 skips são testes de integração que exigem seed de associações no banco de
teste recriado — cada um declara o motivo.

---

## 12. Confirmação: nenhuma chamada real

| Provedor | Chamadas |
|---|---|
| **Gemini API** | **0** |
| **Resend** | **0** |
| **MCP do ONS** | **0** |

Evidências:

1. `validar_gemini_http.py` — o único script que dispara a análise — **não foi
   executado**.
2. `gemini_analysis` no banco isolado: **0 registros**. Qualquer análise
   gravaria uma linha.
3. Nenhuma consulta de descoberta de modelos.
4. Nenhum `curl`/`Invoke-WebRequest` para `generativelanguage.googleapis.com`.
5. Reconciliação inalterada: **26.844** no isolado, **7.546** no original.

---

## 13. Scripts criados nesta tarefa

| Script | Função |
|---|---|
| `scripts/auditar_ambiente.py` | compara Settings ↔ `.env.example` ↔ `.env`, só nomes |
| `scripts/caracterizar_chave.py` | caracteriza o valor sem exibir o conteúdo |
| `scripts/transferir_chave_gemini.py` | move a credencial com `--dry` disponível |
| `scripts/verificar_config_gemini.py` | valida a config carregada, sem rede |

Todos são de **auditoria**. Nenhum faz chamada externa.

---

## 14. Pendências para a validação real

| # | Pendência | Responsável |
|---|---|---|
| 1 | **Autorizar** a chamada única ao Gemini | **você** |
| 2 | Reiniciar backends que ficaram com config antiga em cache | operação |
| 3 | Confirmar que `AQ.`/`gemini-2.5-flash` são aceitos pela conta | a própria chamada |
| 4 | Medir tokens e latência reais | agente |
| 5 | Atualizar o relatório com o resultado real | agente |

### Roteiro da chamada única

```bash
# 1. Uma única requisição, sem retry (max_tentativas=1)
python scripts/validar_gemini_http.py
```

Se falhar: **parar**, registrar o `estado` e o `detalhe` devolvidos. Não repetir
sem autorização — `max_tentativas=1` e o circuit breaker garantem que uma
tentativa não vire três.

### Se a chave for rejeitada

| Estado devolvido | Significado | Ação |
|---|---|---|
| `FALHA_PROVEDOR` + HTTP 400/403 | chave inválida ou expirada | substituir no `.env` |
| `FALHA_PROVEDOR` + HTTP 404 | modelo não aceito pela conta | ajustar `GEMINI_MODELO` |
| `QUOTA_EXCEDIDA` + HTTP 429 | cota esgotada | aguardar / revisar plano |
| `RESPOSTA_INVALIDA` | resposta fora do schema | investigar o prompt |

---

## 15. Classificação

| # | Critério | Estado |
|---|---|---|
| 1 | Variável Gemini documentada no `.env.example` | **PASS** |
| 2 | Backend reconhece a chave | **PASS** |
| 3 | Modelo padrão preservado | **PASS** |
| 4 | Validação configurada para 1 tentativa | **PASS** |
| 5 | Suporte a URL do MCP corrigido | **PASS** |
| 6 | Endpoint padrão do ONS como fallback | **PASS** |
| 7 | Resend continua opcional | **PASS** |
| 8 | Nenhum segredo exposto | **PASS** — credencial só no `.env` |
| 9 | Nenhuma chamada real ao Gemini | **PASS** |
| 10 | Nenhuma chamada ao Resend ou MCP | **PASS** |
| 11 | Testes locais passam | **PASS** — 775 |
| 12 | Arquivos de ambiente reconciliados | **PASS** — 38 = 38 |

# `PASS`

Ambiente reconciliado, credencial no lugar correto, configuração validada
localmente. Falta apenas a autorização para a chamada real.

---

## Aguardo autorização

Não iniciei o Gemini Intelligence nem o Copilot. A validação real do provedor
permanece pendente de autorização expressa.
