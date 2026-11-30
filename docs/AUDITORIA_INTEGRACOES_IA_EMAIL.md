# Auditoria de integrações — Resend, Firecrawl, Devin e IA

**Data:** 29/11/2026 · **Alterações:** **nenhuma** ·
**Chamadas externas nesta auditoria:** **zero**

---

## Sumário — os três níveis, lado a lado

| Integração | A. Código | B. Credencial | C. Teste real |
|---|---|---|---|
| **Resend** | ✅ | ✅ preenchida | ✅ **HTTP 200, recebido** |
| **Firecrawl** | ✅ | ✅ preenchida | ✅ **HTTP 200, 3 resultados** |
| **Devin** | ✅ (v3) | ✅ preenchida | ❌ **403 no v1; v3 nunca testado** |
| **Copilot (IA)** | ✅ | ✅ preenchida | ✅ **2 POST, HTTP 200** |
| **Inteligência** | ✅ | ✅ | ✅ HTTP 200 |
| **Relatórios** | ✅ | ✅ | ✅ PDF 7.102 bytes |

**A coluna A não prova B nem C.** As seções abaixo separam cada nível.

---

## 1. RESEND — configuração histórica

### O que estava configurado originalmente

| Item | Valor |
|---|---|
| Variável | `FLEXCURTAIL_RESEND_FROM` |
| **Remetente** | **`alertas@flexcurtail.local`** |
| Presente desde | **27/11 07:22** (backup mais antigo do `.env`) |

**Verifiquei os 5 backups do `.env` disponíveis:**

| Data | Arquivo | `RESEND_FROM` |
|---|---|---|
| 27/11 07:22 | `.env.bak` | `alertas@flexcurtail.local` |
| 28/11 15:25 | `.env.example.bak` | `alertas@flexcurtail.local` |
| 28/11 19:48 | `env-antes-devin-v3` | `alertas@flexcurtail.local` |
| 28/11 19:48 | `env-antes-resend` | `alertas@flexcurtail.local` |
| 28/11 21:04 | `env-antes-flash-lite` | `alertas@flexcurtail.local` |

**O remetente nunca mudou no arquivo.** Sempre `alertas@flexcurtail.local`.

### Por que `.local` não funciona

`alertas@flexcurtail.local` usa o TLD reservado `.local` (RFC 6762, mDNS).
**Não existe no DNS público.** O Resend não pode verificar SPF/DKIM/DMARC de um
domínio que não resolve.

### A configuração temporária do teste

No teste real de 28/11, usei **`onboarding@resend.dev`** — o domínio de teste
oficial do Resend. Ele só entrega para o e-mail do dono da conta.

**Isso foi feito em memória, não no `.env`.** O teste instanciou o
`ResendCliente` com `remetente="onboarding@resend.dev"` explícito.

### A restauração

| Item | Estado |
|---|---|
| Documentada | **SIM** — `VALIDACAO_RESEND_REAL.md:204,240` |
| Método | hash SHA256 do `.env` idêntico ao original |
| Estado atual | `FLEXCURTAIL_RESEND_FROM=alertas@flexcurtail.local` |

**Confirmado agora:** o `.env` tem `alertas@flexcurtail.local`, e seu
`LastWriteTime` é **29/11 07:25** — anterior a esta auditoria.

### Implementação ativa

| Componente | Arquivo | Função |
|---|---|---|
| Cliente | `app/infrastructure/resend.py` | `ResendCliente.enviar()` |
| Endpoint | `POST https://api.resend.com/emails` | — |
| Service | `notificar()` | monta alerta e envia |
| Webhooks | `app/infrastructure/resend_webhooks.py` | validação Svix |
| Router | `app/api/routers/webhooks.py` | `POST /webhooks/resend` |

### Variáveis efetivamente usadas

| Variável no `.env` | Campo em `Settings` | Estado |
|---|---|---|
| `FLEXCURTAIL_RESEND_API_KEY` | `resend_api_key: SecretStr` | **preenchida (36 chars)** |
| `FLEXCURTAIL_RESEND_FROM` | `resend_from: str` | `alertas@flexcurtail.local` |

**Não existe variável de nome do remetente.** O código usa só o endereço:

```python
# resend.py:190-193
if self.remetente is None:
    self.remetente = s.resend_from
if self.remetente is None:
    self.remetente = "alertas@flexcurtail.local"
```

**Não inventei `RESEND_FROM_NAME`** — ela não existe no projeto.

### Webhooks (variável adicional)

| Variável | Campo | Estado |
|---|---|---|
| `FLEXCURTAIL_RESEND_WEBHOOK_SECRET` | `resend_webhook_secret` | **ausente do `.env`** |

**Distinção importante em código** (`config.py:344-350`):

> *"Distinto de `resend_configurado`: é possível enviar e-mail sem receber
> webhooks."*

Sem o segredo, os webhooks ficam **desabilitados** — o código nunca aceita
"tudo" por falta de configuração.

### O teste real anterior

De `VALIDACAO_RESEND_REAL.md`:

| Item | Valor |
|---|---|
| Data | 28/11/2026, 23:24:41 UTC |
| Endpoint | `POST https://api.resend.com/emails` |
| **HTTP** | **200** |
| **ID da mensagem** | `01a22479-bb79-7a22-a10e-91abb3bddccc` |
| Tempo | 0,64 s |
| Estado do cliente | `ENVIADO` |
| **Remetente** | `onboarding@resend.dev` |
| **Destinatário** | `jmolima2000@gmail.com` |
| Tentativas | **1** (`max_tentativas=1`) |

**E o mais importante:** o documento registra que o **recebimento foi
confirmado pelo destinatário** — não apenas o aceite da API.

### Domínio verificado no Resend

| Item | Estado |
|---|---|
| `flexcurtail.local` | **impossível verificar** (TLD mDNS) |
| `resend.dev` | **domínio de teste do Resend**, já ativo |
| Domínio próprio | **não registrado** |

**Pendência externa real:** registrar e verificar um domínio próprio para
enviar a terceiros.

### Variáveis necessárias no Render

| Variável | Obrigatória | Valor |
|---|---|---|
| `FLEXCURTAIL_RESEND_API_KEY` | **sim** | chave do painel Resend |
| `FLEXCURTAIL_RESEND_FROM` | **sim** | `onboarding@resend.dev` (teste) ou domínio próprio verificado |
| `FLEXCURTAIL_RESEND_WEBHOOK_SECRET` | opcional | `whsec_...` do painel, se quiser receber eventos |

**Nenhuma tem valor no repositório.** Todas marcadas `sync: false` no
`render.yaml`.

### Procedimento para o teste de e-mail em produção

**Requer autorização específica** — envia e-mail real.

```
1. Deploy do backend com as 3 variáveis acima
2. POST /api/v1/... (endpoint que dispara notificação)
   OU script que instancia ResendCliente e chama enviar()
3. Verificar:
   - HTTP 200
   - id de mensagem retornado
   - estado = ENVIADO
   - recebimento na caixa do destinatário
4. Conferir o remetente no cabeçalho do e-mail recebido
```

**Custo:** zero (o Resend é gratuito até 3.000 e-mails/mês; 1 e-mail é
irrelevante).

---

## 2. FIRECRAWL — estado real

### Implementação

| Item | Local |
|---|---|
| Cliente | `app/infrastructure/firecrawl.py` (482 linhas) |
| Métodos | `coletar()` (scrape) e `buscar()` (search) |
| Endpoints | `POST /v2/scrape` e `POST /v2/search` |
| Chave | `firecrawl_api_key: SecretStr` |
| Timeout | 45 s, `MAX_TENTATIVAS=2` |
| Proteção | **SSRF** — bloqueia loopback, esquemas não-http |

### Uso real no produto: **nenhum**

Fiz uma varredura em todo `app/`:

```
grep "FirecrawlCliente|from app.infrastructure.firecrawl" app/**.py
  → só a própria definição em firecrawl.py:226
```

**Nenhum módulo instancia o cliente.** Não há endpoint, não há router, não há
serviço que o chame.

O que existe é apenas **status**:

```python
# config.py:77-80 — em /config/integrations
"id": "firecrawl",
"nome": "Firecrawl",
"configurada": s.firecrawl_configurado,
```

E a documentação do próprio router (`fontes.py:30`):

> *"Núcleo (ONS, CCEE) e extras (Resend, Firecrawl, Devin) são reportados
> [como status]."*

### Relação com Fontes de dados e Ingestões

| Módulo | Relação com Firecrawl |
|---|---|
| `Fontes de dados` | **nenhuma** — as fontes são ONS/CCEE, definidas por migration |
| `Ingestões` | **nenhuma** — a ingestão usa `ons.py` e `ccee_ckan.py` |
| `Configurações` | **apenas exibe o status** da chave |

**Firecrawl é uma capacidade implementada e não conectada.** O suporte a
scraping existe e está testado; falta o produto decidir onde expô-lo.

### Teste real anterior

De `VALIDACAO_FIRECRAWL_REAL.md`:

| Item | Valor |
|---|---|
| Data | 28/11/2026 |
| Endpoint | `POST https://api.firecrawl.dev/v2/search` |
| **HTTP** | **200** |
| **Resultados** | **3** |
| Tempo | **3,23 s** |
| Tentativas | 1 |
| Todos `confiavel=False` | **True** |

### Por que os resultados são `confiavel=False`

Isso é **por desenho**, não falha:

> Conteúdo extraído da web **não é evidência oficial** de operação elétrica.
> Resultados sem proveniência suficiente permanecem não confiáveis e não podem
> ser ingeridos automaticamente.

### Como comprovar uso em produção

**Não é possível hoje** — não há caminho de produto que o invoque.

Para comprovar, seria preciso:
1. Criar um endpoint de coleta assistida (decisão de produto)
2. Expor na tela de Fontes com aviso de "conteúdo externo"
3. Chamar e verificar `confiavel=False` preservado

**Não é bloqueador de deploy.** O Hack Brasil pede a integração, e ela está
implementada e comprovada por chamada real — só não está no fluxo do usuário.

---

## 3. DEVIN — estado real

### Implementação

| Item | Local |
|---|---|
| Cliente | `app/infrastructure/devin.py` |
| API | **v3** — `/v3/organizations/{org_id}/sessions` |
| Métodos | `criar_sessao()`, `consultar_sessao()` |
| Auth | `Bearer` com credencial `cog_` (Service User) |
| Permissão exigida | **`UseDevinSessions`** (`org.devins.use`) |
| Timeout | 30 s, sem retry |

### Uso real no produto: **nenhum**

Mesma varredura:

```
grep "DevinCliente|from app.infrastructure.devin"
  → só a própria definição em devin.py
```

**Nenhum consumidor.** Só status em `/config/integrations`.

### Credenciais presentes

| Variável | Estado |
|---|---|
| `FLEXCURTAIL_DEVIN_API_KEY` | **preenchida (56 chars)** |
| `FLEXCURTAIL_DEVIN_ORG_ID` | **preenchida (36 chars)** |

### O teste real: **403**

De `VALIDACAO_DEVIN_REAL.md`:

| Item | Valor |
|---|---|
| Data | 28/11/2026 |
| Endpoint | **`POST https://api.devin.ai/v1/sessions`** |
| **HTTP** | **403** `{"detail":"Unauthorized"}` |
| Tentativas | 1 |

**O endpoint testado era o v1.** Depois disso, migrei para v3 — e **o v3 nunca
foi exercitado com chamada real**.

### O bloqueio

A criação de sessão exige a permissão **`UseDevinSessions`** (`org.devins.use`).
`ManageOrgSessions` **não a substitui**.

| Verificação | Estado |
|---|---|
| Chave tem acesso? | **não validado** |
| Permissão `UseDevinSessions`? | **não confirmado** |
| v3 testado? | **não** |

### Como demonstrar sem expor credenciais

| Forma | Prova |
|---|---|
| 62 testes offline | contrato v3 correto (payload, auth, erros) |
| Status em `/config/integrations` | chave presente |
| Chamada real controlada | **requer autorização + permissão** |

**Não criei integração fictícia.** O que existe é código real e testado
offline; a credencial tem acesso não comprovado.

---

## 4. COPILOT — as seis ferramentas

### Confirmadas e somente leitura

Verifiquei por AST que **nenhuma** contém operação de escrita:

| Ferramenta | Classificação |
|---|---|
| `consultar_reconciliacoes` | **LEITURA** |
| `resumo_por_veredito` | **LEITURA** |
| `concentracao_por_subsistema` | **LEITURA** |
| `detalhar_evento` | **LEITURA** |
| `resumo_geral` | **LEITURA** |
| `evidencias_com_falha` | **LEITURA** |

Proibidos verificados: `s.add(`, `.commit(`, `delete(`, `update(`, `insert(`,
`TRUNCATE`, `DROP`. **Zero ocorrências em todas.**

### Os quatro níveis de execução — distinção que importa

| Nível | O que é | Onde |
|---|---|---|
| **1. Execução direta da ferramenta** | chama `executar_ferramenta(s, nome, args)` e recebe `{dados}`, `{total}`, etc. | testado em 29/11 — **6/6 OK contra o Supabase** |
| **2. Orquestração pelo modelo** | Gemini escolhe **qual** ferramenta chamar, via `functionDeclarations` | validado — POST 1 devolveu `functionCall {name: resumo_por_veredito}` |
| **3. Resposta do modelo** | texto final redigido a partir do retorno da ferramenta | validado — POST 2 devolveu distribuição correta |
| **4. Fallback determinístico** | quando o provedor falha, o sistema **não inventa** — registra o estado | `CONFIGURACAO_AUSENTE`, `LIMITE_FERRAMENTAS`, `FALHA_PROVEDOR` |

### Estado do provedor

| Item | Valor |
|---|---|
| Modelo efetivo | **`gemini-3.5-flash-lite`** |
| Origem | `.env` (`FLEXCURTAIL_GEMINI_MODELO`) |
| Default no código | `gemini-2.5-flash` — **não usado**, o `.env` sobrescreve |
| Chave | `FLEXCURTAIL_GEMINI_API_KEY` — **preenchida (53 chars)** |
| Budget | **4.000** tokens por módulo |

**Atenção:** em produção, o `render.yaml` já define
`FLEXCURTAIL_GEMINI_MODELO=gemini-3.5-flash-lite`. O default de `config.py`
está desatualizado, mas **nunca é usado** enquanto a variável existir.

### Teste real (29/11)

| Item | Valor |
|---|---|
| POST 1 | **HTTP 200**, `STOP`, 574/14 tokens, `functionCall` válido |
| `thoughtSignature` | **204 chars**, reenviada idêntica |
| POST 2 | **HTTP 200**, `STOP`, 739/78 tokens |
| Resposta | distribuição correta: 17.496 / 4.728 / 22.224 |

**Nota:** aquele teste rodou contra o banco **isolado** (22.224). Em produção
com o Supabase, os números serão 5.635 / 1.911 / 7.546.

---

## 5. INTELIGÊNCIA — o que funciona sem IA

### A fronteira está explícita no código

`intelligence_gemini.py:3-13`:

> *"1. **Apurar** — somar, contar, distribuir, comparar. SQL puro,
> determinístico.*
> *2. **Interpretar** — enviar o agregado à IA e receber leitura.*
>
> *A IA **não calcula nada**. Ela recebe o agregado pronto e comenta. O schema
> [de resposta] não tem nenhum campo numérico do agregado."*

### O fluxo, passo a passo

| # | Etapa | Depende de IA? |
|---|---|---|
| 1 | Consulta dos dados | **não** — SQL |
| 2 | Cálculo dos indicadores | **não** — determinístico |
| 3 | Envio do agregado ao modelo | **sim** |
| 4 | Geração da interpretação | **sim** |
| 5 | Apresentação | **não** — o agregado aparece sempre |

### O que a interface mostra se a IA falhar

O frontend (`intelligence.component.html`) tem uma seção separada com
`ESTADOS_SEM_SINTESE`. Quando o provedor falha:

```
fc-alert tone="info" titulo="Sem interpretação por IA"
  "O agregado acima é completo e verificável. A interpretação não foi gerada."
```

**Os KPIs, a distribuição e as anomalias continuam visíveis.** A IA é camada
adicional, não requisito.

---

## 6. RELATÓRIOS — as quatro modalidades

### Os quatro estados distinguem IA presente de ausente

```python
EstadoRelatorioValor = Literal[
    "CONCLUIDO",         # com interpretação da IA
    "CONCLUIDO_SEM_IA",  # determinístico, sem IA
    "SEM_DADOS",         # período sem reconciliações
    "FALHA_IA",          # provedor falhou; documento ainda gerado
]
```

E há o campo explícito:

```python
com_ia: bool = False
```

### Comportamento quando o provedor está indisponível

`relatorios_servico.py:16`:

> *"`estado = CONCLUIDO_SEM_IA` e `interpretacao = None` — não com erro 500."*

**O relatório é gerado de qualquer forma.** A ausência da IA é **registrada**,
não escondida.

### As quatro modalidades

| Tipo | Determinístico | IA |
|---|---|---|
| `EXECUTIVO` | indicadores, KPIs, distribuição | opcional |
| `PERIODO` | série temporal, totais | opcional |
| `SUBSISTEMA` | quebra por N/NE/S/SE | opcional |
| `ANOMALIAS` | desvios calculados pelo motor | opcional |

**Nenhuma modalidade depende da IA para existir.** Todas têm conteúdo
determinístico completo.

### Histórico e exportação

| Item | Estado |
|---|---|
| Persistência | **CORRIGIDA em 29/11** (defeito C — faltava `commit()`) |
| Histórico | funciona após a correção |
| Exportação PDF | **7.102 bytes**, `%PDF` válido |
| Isolamento | só o dono lê o próprio relatório |

### Não classifico como IA

Um relatório `CONCLUIDO_SEM_IA` é **documento determinístico**. Os números vêm
do motor; a IA só acrescenta comentário. Chamar isso de "resposta de IA" seria
incorreto.

---

## 7. Custos e chamadas que exigem autorização

| Integração | Custo por chamada | Exige autorização? |
|---|---|---|
| **Gemini** `3.5-flash-lite` | ~$0.0004 por 1k tokens in + $0.0025/1k out | **sim** — chamada paga |
| **Firecrawl** | plano free: 500 créditos/mês | **sim** — consome crédito |
| **Resend** | free: 3.000 e-mails/mês | **sim** — envia e-mail real |
| **Devin** | consome sessão da organização | **sim** + permissão |

### Custo estimado das validações pendentes

| Ação | Chamadas | Custo |
|---|---|---|
| Validar Resend em produção | 1 e-mail | ~$0 (free tier) |
| Validar Devin v3 | 1 sessão | consome sessão |
| Copilot em produção | 2 POST | ~$0.001 |
| Inteligência em produção | 1 chamada | ~$0.001 |
| Relatórios em produção | 1 chamada | ~$0.002 |

**Total aproximado: menos de 1 centavo em Gemini + 1 e-mail + 1 sessão Devin.**

---

## 8. Pendências e critérios de aprovação

### Pendências externas (configuração)

| # | Item | Bloqueia | Critério de aprovação |
|---|---|---|---|
| R1 | Domínio verificado no Resend | envio a terceiros | domínio com SPF/DKIM verdes no painel |
| R2 | `RESEND_WEBHOOK_SECRET` no Render | receber eventos | `GET /webhooks/resend/status` |
| D1 | Permissão `UseDevinSessions` | validar Devin | confirmada no painel Devin |
| D2 | Teste real v3 | comprovar Devin | HTTP 200 com `session_id` |
| F1 | Endpoint de coleta Firecrawl | uso pelo usuário | decisão de produto |

### O que já está comprovado

| Integração | Nível C |
|---|---|
| Resend | **HTTP 200 + recebimento confirmado** |
| Firecrawl | **HTTP 200, 3 resultados, 3,23 s** |
| Copilot | **2 POST, HTTP 200, resposta correta** |
| Inteligência | **HTTP 200** |
| Relatórios | **HTTP 200, PDF 7.102 bytes** |
| **Devin** | **❌ 403 (v1); v3 não testado** |

### O que falta para o Hack Brasil

| Item | Estado |
|---|---|
| Firecrawl integrado | **SIM** (código + teste real) |
| Resend integrado | **SIM** (código + teste real + recebimento) |
| Devin integrado | **código sim, teste real não** |
| IA (4 módulos) | **SIM** (todos com teste real) |

**Duas de três integrações obrigatórias têm comprovação nível C.** A terceira
(Devin) tem A e B, mas não C.

---

## 9. O que NÃO foi feito

| Restrição | Estado |
|---|---|
| Alterar código | **não** |
| Alterar `.env` | **não** (07:25, inalterado) |
| Modificar bancos | **não** |
| Migrations | **não** |
| Chamadas pagas | **nenhuma** |
| Enviar e-mails | **não** |
| Configurações externas | **não** |
| Publicar segredos | **não** — só contagens de caracteres |
| Deploy | **não** |

---

## 10. Resumo em uma tabela

| Integração | Implementada | Credencial | Teste real | Bloqueio |
|---|---|---|---|---|
| **Resend** | ✅ | ✅ | ✅ 200 + recebido | domínio próprio para 3ºs |
| **Firecrawl** | ✅ | ✅ | ✅ 200 | sem endpoint no produto |
| **Devin** | ✅ v3 | ✅ | ❌ 403 (v1) | `UseDevinSessions` |
| **Gemini/Copilot** | ✅ | ✅ | ✅ 2 POST | — |
| **Gemini/Inteligência** | ✅ | ✅ | ✅ 200 | — |
| **Gemini/Relatórios** | ✅ | ✅ | ✅ PDF | — |

**A única integração sem comprovação de execução real é o Devin** — e o
bloqueio é uma permissão externa, não código.
