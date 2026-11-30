# Integrações Firecrawl · Resend · Devin

**Data:** 28/11/2026 · **Chamadas reais a APIs externas:** **0** · **Resultado:** `CONCLUÍDO COM RESTRIÇÕES`

---

## 1. Descoberta que muda o escopo

A inspeção mostrou que **os três clientes já existiam** desde a Fase 7:

| Cliente | Arquivo | Tamanho |
|---|---|---|
| Firecrawl | `app/infrastructure/firecrawl.py` | 12,5 KB |
| Resend | `app/infrastructure/resend.py` | 16,4 KB |
| Devin | `app/infrastructure/devin.py` | 11 KB |

E **134 testes** já cobriam esses módulos, todos passando.

Então este trabalho **não foi implementar três integrações do zero** — foi
auditar o que existe, identificar lacunas reais face ao pedido e fechá-las sem
reescrever o que funciona.

### Lacunas identificadas

| Serviço | Estado anterior | Lacuna real |
|---|---|---|
| **Firecrawl** | `coletar()` (scrape de URL) | **sem busca por termo** |
| **Resend** | envio de e-mail, 5 tipos de alerta | **sem webhooks** |
| **Devin** | `criar_sessao`, `consultar_sessao` | nenhuma — já completo |

**Devin não precisou de alteração naquele momento** — mas a validação real
posterior revelou que a credencial cog_ é de Service User e só autentica na
v3. O módulo foi migrado em 28/11; detalhes em docs/MIGRACAO_DEVIN_V3.md.

---

## 2. O que foi implementado

### 2.1 Firecrawl — busca por termo

Novo método `FirecrawlCliente.buscar()` usando `POST /v2/search`.

```python
def buscar(self, consulta, *, limite=MAX_RESULTADOS_BUSCA,
           fontes=None) -> ResultadoBusca
```

**Separação deliberada entre buscar e coletar:**

| | `buscar` | `coletar` |
|---|---|---|
| Entrada | termo | URL |
| Saída | candidatos (URL + título + trecho) | conteúdo completo |
| Custo | baixo | consome crédito |
| Resultado | `CandidatoBusca` | `ResultadoColetaPublica` |

Misturar os dois faria cada busca baixar páginas que o usuário talvez nunca
olhe — multiplicando consumo de crédito.

**Quarentena preservada:** `CandidatoBusca.confiavel` é sempre `False`, e
`pode_ingerir` não existe. Um resultado de busca **não tem hash, nem conteúdo,
nem proveniência verificada**. Tratá-lo como dado seria o erro de confundir
snippet de buscador com fonte primária.

**Limites:**
- `MAX_RESULTADOS_BUSCA = 8` — cada candidato pode virar uma coleta paga
- `MAX_CARACTERES_CONSULTA = 400` — consulta longa não melhora resultado

**Novo estado `VAZIO`:** busca sem resultado é *resultado*, não falha. Distinto
de `FALHA_PROVEDOR`, para que o chamador saiba a diferença.

**Reutiliza a validação de URL** já existente (`url_publica_valida`), que
bloqueia SSRF: `http://127.0.0.1/admin` é marcado `url_valida=False`.

### 2.2 Resend — webhooks de entrega

Novo módulo `app/infrastructure/resend_webhooks.py`.

**Por que módulo separado:** `resend.py` **envia** (chave de API, retry,
idempotência). O novo módulo **recebe** (HMAC, janela de tempo, corpo bruto).
Direções opostas.

**Implementação Svix conforme documentação oficial:**

```
mensagem assinada = {svix-id}.{svix-timestamp}.{corpo_bruto}
assinatura        = HMAC-SHA256(chave, mensagem), base64
cabeçalho         = svix-signature: "v1,<base64>" [pode ter várias]
segredo           = base64 com prefixo whsec_
```

**Três decisões de segurança:**

1. **Corpo bruto obrigatório.** `validar_e_interpretar` recebe `bytes`, não
   `dict`. JSON re-serializado quebra a assinatura — chaves reordenadas,
   espaços removidos. Testado: `test_corpo_como_str_rejeitado`.

2. **Janela anti-replay de 300 s.** Sem ela, um payload capturado valeria para
   sempre. Testado nos dois lados: `test_timestamp_antigo_rejeitado` e
   `test_timestamp_futuro_rejeitado`.

3. **`hmac.compare_digest`.** Comparação em tempo constante evita timing attack.

**Verificação antes do parse:** payload forjado nunca é processado.
Testado: `test_invalido_nao_interpreta`.

**Tipos de evento mapeados:** 8 (sent, delivered, delivery_delayed, bounced,
complained, opened, clicked, failed). Três marcam falha: `bounced`, `failed`,
`complained`.

**Evento desconhecido:** aceito (assinatura válida) mas não dispara ação.
Aceitar sem entender seria pior que ignorar.

### 2.3 Endpoint de webhook

`POST /webhooks/resend` — **fora do prefixo versionado**.

Motivo: o Resend envia para a URL exata configurada no painel. Colocar sob
`/api/v1` obrigaria a URL a conhecer nossa versão de API — e subir de versão
quebraria entregas já configuradas.

**Códigos HTTP escolhidos com critério:**

| Estado | HTTP | Por quê |
|---|---|---|
| `VALIDO` | 200 | Resend considera entregue, não retenta |
| `SEM_SEGREDO` | 503 | Configuração faltando; retentar faz sentido |
| `ASSINATURA_INVALIDA` | 401 | Retentar não conserta assinatura forjada |
| `TIMESTAMP_FORA_DA_JANELA` | 401 | Replay |
| `SEM_CABECALHOS` / `CORPO_INVALIDO` | 400 | Requisição malformada |

**Logs sem PII:** nem destinatário nem assunto são registrados — apenas tipo e
id da mensagem.

`GET /webhooks/resend/status` informa se o segredo está configurado. **Nunca o
valor.**

---

## 3. Validação do endpoint por HTTP

Executado com `TestClient`, segredo injetado em memória:

| Cenário | HTTP | Resposta |
|---|---|---|
| Sem segredo configurado | **503** | `SEM_SEGREDO` |
| Status | **200** | `configurado=false` |
| Assinatura válida | **200** | `{"ok":true}` |
| Assinatura forjada | **401** | `ASSINATURA_INVALIDA` |
| Replay de 1 hora atrás | **401** | `TIMESTAMP_FORA_DA_JANELA` |

---

## 4. Variáveis de ambiente reconhecidas

**Nenhum valor revelado.**

| Variável | Tipo | Estado |
|---|---|---|
| `FLEXCURTAIL_FIRECRAWL_API_KEY` | `SecretStr \| None` | já existia |
| `FLEXCURTAIL_RESEND_API_KEY` | `SecretStr \| None` | já existia |
| `FLEXCURTAIL_RESEND_FROM` | `str` | já existia |
| **`FLEXCURTAIL_RESEND_WEBHOOK_SECRET`** | `SecretStr \| None` | **NOVA** |
| `FLEXCURTAIL_DEVIN_API_KEY` | `SecretStr \| None` | já existia |

A nova variável foi adicionada ao `.env.example` **vazia**, com comentário
explicando que vazio desabilita a validação. Não foi escrita no `.env` — não
tenho o segredo e inventá-lo seria pior que deixá-lo ausente.

Nova propriedade `Settings.resend_webhooks_configurados`, distinta de
`resend_configurado`: é possível enviar e-mail sem receber webhooks.

---

## 5. Verificação de segurança

| Verificação | Resultado |
|---|---|
| Credenciais no frontend | **nenhuma** |
| Chaves hardcoded no código | **nenhuma** |
| `.env` no `.gitignore` | **sim** (`.env`, `*.env`) |
| Uso de `SecretStr` | **sim**, nos 5 campos |
| Configuração centralizada | **sim**, `app/core/config.py` |
| Timeouts | **sim** (Firecrawl 45 s, Resend 10 s, Devin próprio) |
| Limites de requisição | **sim** (retry configurável, limites de busca) |
| Nenhuma chave impressa | **confirmado** |

---

## 6. Arquivos

### Criados

| Arquivo | Conteúdo |
|---|---|
| `app/infrastructure/resend_webhooks.py` | Validação Svix + interpretação (≈370 linhas) |
| `app/api/routers/webhooks.py` | Endpoint + status |
| `tests/test_integracoes_fase8.py` | **35 testes** |

### Modificados

| Arquivo | Mudança |
|---|---|
| `app/infrastructure/firecrawl.py` | +`buscar()`, `CandidatoBusca`, `ResultadoBusca`, constantes, estado `VAZIO` |
| `app/core/config.py` | +`resend_webhook_secret`, +`resend_webhooks_configurados` |
| `app/main.py` | +registro do router de webhooks (na raiz) |
| `backend/.env.example` | +`FLEXCURTAIL_RESEND_WEBHOOK_SECRET` (vazia) |

**Não alterado:** `resend.py`, `devin.py`, `gemini.py`, módulos de IA,
motor determinístico, bancos, migrations.

---

## 7. Testes

### 35 novos

| Grupo | Testes |
|---|---|
| Firecrawl busca | 16 |
| Assinatura Svix | 10 |
| Interpretação de eventos | 7 |
| Validar + interpretar | 3 |

Destaques:

| Teste | Prova |
|---|---|
| `test_candidato_nunca_e_confiavel` | busca não produz dado confiável |
| `test_endpoint_de_busca_correto` | usa `/v2/search`, não `/v2/scrape` |
| `test_busca_sem_resultados_e_vazio_nao_falha` | ausência ≠ erro |
| `test_url_invalida_marcada` | SSRF bloqueado (`127.0.0.1`) |
| `test_corpo_adulterado_rejeitado` | 1 byte muda → assinatura quebra |
| `test_corpo_como_str_rejeitado` | exige bytes, não JSON re-serializado |
| `test_timestamp_antigo_rejeitado` | anti-replay |
| `test_invalido_nao_interpreta` | verificação antes do parse |
| `test_multiplas_assinaturas_uma_confere` | formato real do Svix |

### Suíte completa

```
968 passed, 38 skipped
```

Eram 932. **+36 testes** (35 novos + 1 reorganização).

---

## 8. Ruff, Mypy

| Ferramenta | Resultado |
|---|---|
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 69 source files** |

---

## 9. Situação de cada integração

| Serviço | Implementação | Testes | Chamada real |
|---|---|---|---|
| **Firecrawl** | **completa** — scrape + busca | 16 novos + existentes | **nunca executada** |
| **Resend (envio)** | **completa** — 5 tipos de alerta | existentes | **nunca executada** |
| **Resend (webhooks)** | **completa** — Svix validado | 20 novos | **nunca recebido** |
| **Devin** | **completa** — criar/consultar sessão | existentes | **nunca executada** |

### Classificação honesta

**Nenhuma das três é "operacional".** Todas são **preparadas e testadas com
mocks**. A distinção importa:

- ✅ O código está correto e cobre erros, timeout, limites, fallback.
- ❌ Nunca provamos que a API real aceita nossos payloads.

Exatamente como aconteceu com o Gemini: a estrutura estava certa e faltava um
detalhe (o case dos tipos). **Mocks não provam contrato.**

---

## 10. Dependências externas pendentes

| # | Dependência | Bloqueia |
|---|---|---|
| 1 | Validação real do Firecrawl | confirmar que `/v2/search` aceita nosso payload |
| 2 | Domínio verificado no Resend | envio real; `alertas@flexcurtail.local` não existe |
| 3 | Segredo de webhook no painel Resend | receber eventos reais |
| 4 | Endpoint público (HTTPS) | Resend precisa alcançar `/webhooks/resend` |
| 5 | **Repositório no GitHub** | **Devin não opera sem repo conectado** |
| 6 | ~~Verificação de endpoints Devin v3~~ | **resolvido** — migrado para v3 |

### Sobre o item 5 — Devin

O pedido é explícito: *"como o repositório ainda não foi publicado, implementar
somente o que puder ser validado independentemente dessa conexão"*.

O que **funciona** sem GitHub:
- Montagem do payload (`prompt`, `title`, `tags`, `idempotent`)
- Headers de autenticação (`Authorization: Bearer`)
- Máquina de estados (`EstadoSessaoDevin`)
- Tratamento de erro, timeout, parsing
- **Criação de sessão com `prompt` livre** — Devin aceita sessão sem repo

O que **depende** do GitHub:
- Sessão que abre PR automaticamente
- Consulta de resultado com diff
- Qualquer fluxo que toque código real

**Não presumi GitHub conectado.** O código não referencia `repo_url` como
obrigatório, e há teste de segurança (`test_devin_seguranca.py`) que verifica que
o cliente não tenta isso.

---

## 11. Pronto para validação real

| Serviço | Pronto? | Requisito para testar |
|---|---|---|
| Firecrawl busca | **SIM** | apenas a chave (já no `.env`) |
| Firecrawl scrape | **SIM** | idem |
| Resend envio | **SIM** | domínio verificado, ou usar `onboarding@resend.dev` |
| Resend webhooks | **SIM** | segredo + endpoint público |
| Devin | **PARCIAL** | sessão sem repo funciona; PR depende de GitHub |

### Ordem recomendada

1. **Firecrawl busca** — mais barato (1 chamada, sem crédito de scrape).
2. **Resend envio** — para o próprio e-mail do operador, nunca para terceiro.
3. **Devin** — sessão com prompt livre, sem repo.
4. **Resend webhooks** — por último: exige endpoint público.

---

## 12. Restrições cumpridas

| Restrição | Cumprida |
|---|---|
| Não modificar/reiniciar banco original | **SIM** — intacto |
| Não aplicar migrations ao original | **SIM** — segue `0013` |
| Não alterar porta 8000 | **SIM** — não tocada |
| Não executar deploy | **SIM** |
| Não enviar e-mails reais | **SIM** — 0 |
| Não consumir créditos Firecrawl | **SIM** — 0 |
| Não abrir sessões Devin | **SIM** — 0 |
| Não alterar funcionalidades aprovadas | **SIM** |
| Não remover testes existentes | **SIM** — 134 preservados |
| Não duplicar lógica Gemini/determinística | **SIM** |

---

## 13. Situação final

# `CONCLUÍDO COM RESTRIÇÕES`

**Concluído porque:** duas lacunas reais foram fechadas (busca Firecrawl,
webhooks Resend), com 36 testes novos, endpoint HTTP validado nos cinco
cenários de segurança, e nenhuma regressão.

**Com restrições porque:** nenhuma das três integrações foi exercitada contra a
API real. Todas são **preparadas**, não **operacionais**.

Não declaro operacional o que só passou em mock.

---

## 14. Atualização — migração do Devin para v3 (28/11)

Após a validação real de 28/11 (`POST /v1/sessions` → **HTTP 403
Unauthorized**), o cliente Devin foi migrado para a API v3.

| Item | Antes | Depois |
|---|---|---|
| Versão | v1 (legada) | **v3** |
| Endpoint | `/v1/sessions` | `/v3/organizations/{org_id}/sessions` |
| Credencial aceita | nenhuma (`cog_` dá 403) | `cog_` (Service User) |
| Configuração | só `DEVIN_API_KEY` | + `DEVIN_ORG_ID` |
| `idempotent` no payload | enviado | **removido** (não existe em v3) |
| `status` na criação | ausente | **capturado** |
| `created_at`/`updated_at` | ISO/ausente | **Unix segundos convertidos** |

**Permissão de criação:** a documentação oficial exige `UseDevinSessions`
(`org.devins.use`), **não** `ManageOrgSessions` — esta apenas envia mensagens,
termina e arquiva sessões. A premissa anterior estava incorreta.

Detalhes completos em [`MIGRACAO_DEVIN_V3.md`](./MIGRACAO_DEVIN_V3.md).

**Nenhuma chamada real foi executada na migração.** A validação de criação de
sessão continua pendente de autorização.