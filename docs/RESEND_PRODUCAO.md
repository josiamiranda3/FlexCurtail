# Resend em produção — FlexCurtail

**Última atualização:** 29/11/2026
**Status:** implementação validada · **configuração externa pendente**

---

## 1. Visão geral

O FlexCurtail usa o Resend para **alertas operacionais** — falha de ingestão e
falha de processamento. Não é canal de marketing, nem de autenticação.

**Princípio central:** o envio é **operação secundária**. O núcleo do produto
(ingestão, reconciliação, cálculo, auditoria) funciona sem e-mail. Uma falha do
Resend nunca derruba o backend.

---

## 2. Arquitetura

```
┌────────────────────────────────────────────────────────────┐
│  Fluxo de negócio (ingestão / processamento)               │
│                                                             │
│  └─► notificar(tipo, destinatario, dados, referencia)       │
│         │                                                   │
│         ▼                                                   │
│      ResendCliente()                                        │
│         │  montar_alerta() → assunto, texto, html           │
│         ▼                                                   │
│      enviar()  ← wrapper de logging                         │
│         │                                                   │
│         ├─ _enviar_nucleo()  ← 9 pontos de retorno          │
│         │     ├─ chave de idempotência (SHA-256)           │
│         │     ├─ deduplicação local                         │
│         │     ├─ até 3 tentativas (429 e 5xx)              │
│         │     └─ retorna ResultadoEnvio                     │
│         │                                                   │
│         └─ _registrar()  ← log sem dado sensível            │
│                                                             │
└────────────────────────────────────────────────────────────┘
```

### Módulos

| Arquivo | Papel |
|---|---|
| `app/infrastructure/resend.py` | **envia** — cliente, templates, idempotência |
| `app/infrastructure/resend_webhooks.py` | **recebe** — validação Svix |
| `app/api/routers/webhooks.py` | rotas `POST /webhooks/resend` |
| `app/core/config.py` | campos `resend_*` |

**Enviar e receber são direções opostas.** Por isso são módulos separados.

### Estados de envio

| Estado | Significado |
|---|---|
| `ENVIADO` | Resend aceitou (HTTP 2xx) |
| `JA_ENVIADO` | deduplicado — mesmo evento já notificado |
| `NAO_CONFIGURADO` | `API_KEY` ausente — **nenhuma** chamada de rede |
| `PAYLOAD_INVALIDO` | destinatário malformado |
| `FALHA_REDE` | timeout ou erro de conexão |
| `FALHA_PROVEDOR` | 4xx/5xx do Resend |
| `LIMITE_EXCEDIDO` | 429 após todas as tentativas |

---

## 3. Variáveis de ambiente

Todas com prefixo `FLEXCURTAIL_`.

| Variável | Campo | Obrigatória | Ambiente |
|---|---|---|---|
| `FLEXCURTAIL_RESEND_API_KEY` | `resend_api_key: SecretStr` | **sim** (para enviar) | local + Render |
| `FLEXCURTAIL_RESEND_FROM` | `resend_from: str` | **sim** (para entregar) | local + Render |
| `FLEXCURTAIL_RESEND_WEBHOOK_SECRET` | `resend_webhook_secret: SecretStr` | não | local + Render |

### A variável do remetente — correção de 29/11

**O `render.yaml` declarava `FLEXCURTAIL_RESEND_REMETENTE`.**

O campo em `Settings` é `resend_from`, então o pydantic-settings deriva
`FLEXCURTAIL_RESEND_FROM`. Com o nome antigo, o valor cadastrado no Render era
**ignorado** e o código caía no default `alertas@flexcurtail.local` — domínio
`.local`, que o Resend não consegue verificar.

**Corrigido.** Agora `render.yaml` declara `FLEXCURTAIL_RESEND_FROM`.

Um teste trava isso: `test_render_nao_usa_nome_invalido`.

### Nunca versionar

A API key e o segredo de webhook **não** vão para o repositório. Verificado por
teste automatizado (`TestSemSegredoNoCodigo`).

---

## 4. Configuração local

```bash
# backend/.env  (NÃO versionado)
FLEXCURTAIL_RESEND_API_KEY=re_...
FLEXCURTAIL_RESEND_FROM=onboarding@resend.dev
FLEXCURTAIL_RESEND_WEBHOOK_SECRET=whsec_...
```

O `.env.example` documenta os três nomes, sem valores.

---

## 5. Configuração no Render

**Nenhuma está cadastrada ainda.** O `render.yaml` declara os nomes com
`sync: false` — o valor precisa ser preenchido manualmente no painel.

| Variável | Valor a cadastrar | Estado |
|---|---|---|
| `FLEXCURTAIL_RESEND_API_KEY` | a chave do painel Resend | **pendente** |
| `FLEXCURTAIL_RESEND_FROM` | `onboarding@resend.dev` (teste) ou `alertas@<domínio verificado>` | **pendente** |
| `FLEXCURTAIL_RESEND_WEBHOOK_SECRET` | `whsec_...` de Webhooks → Signing Secret | **pendente** (opcional) |

**Distinção importante:**

| Camada | Estado |
|---|---|
| Nome declarado no código | ✅ |
| Nome declarado no `render.yaml` | ✅ (corrigido) |
| Nome no `.env` local | ✅ |
| **Valor cadastrado no Render** | ❌ **pendente — ação manual** |

---

## 6. Configuração de remetente

### O problema

`alertas@flexcurtail.local` usa o TLD reservado `.local` (RFC 6762, mDNS).
**Não existe no DNS público.** O Resend não pode verificar SPF/DKIM/DMARC de um
domínio que não resolve.

### O que o Resend exige

Da documentação oficial (`resend.com/docs/dashboard/domains/introduction`):

> *"Resend sends emails using a domain you own (i.e., not a shared or public
> domain). You must add and verify at least one domain to send emails with
> Resend."*

| Requisito | Obrigatório |
|---|---|
| Domínio próprio | **sim** |
| Registros DNS (SPF, DKIM) | **sim** |
| Verificação no painel | **sim** |

### Alternativa gratuita: `onboarding@resend.dev`

Da documentação (`403-error-resend-dev-domain`):

> *"You can only send testing emails to your own email address. To send emails
> to other recipients, please verify a domain."*

| Item | Valor |
|---|---|
| Remetente | `onboarding@resend.dev` |
| **Destinatários permitidos** | **apenas o e-mail do dono da conta** |
| Custo | R$ 0 |
| Uso em produção | **não** — só teste |

### Estado atual

| Item | Estado |
|---|---|
| Domínio próprio verificado | ❌ **não existe** |
| `resend.dev` disponível | ✅ (só para o dono da conta) |
| Remetente em uso no `.env` | `alertas@flexcurtail.local` — **não entrega** |
| Remetente no `render.yaml` | **a cadastrar** |

**Não inventei domínio.** O projeto não tem um, e criar um exigiria compra —
fora do orçamento.

---

## 7. Requisitos de domínio e DNS

Para enviar a **terceiros** (não apenas ao dono da conta):

```
1. resend.com/domains → Add Domain
2. Informar o domínio (ex.: flexcurtail.com.br — NÃO comprado)
3. Adicionar os registros DNS que o Resend indicar:
      MX    (opcional, para receber)
      TXT   SPF   (v=spf1 include:...)
      TXT   DKIM  (resend._domainkey...)
      TXT   DMARC (opcional, recomendado)
4. Aguardar a verificação (minutos a 48h)
5. Trocar FLEXCURTAIL_RESEND_FROM para alertas@<dominio-verificado>
```

**Sem os registros DNS, o Resend recusa o envio com 403.**

**Nenhum domínio foi comprado.** Custo de um `.com.br`: ~R$ 40/ano —
**não autorizado** nesta fase.

---

## 8. Tratamento de falhas

### O que já estava correto

| Item | Estado |
|---|---|
| Não levanta exceção | ✅ retorna `ResultadoEnvio` |
| Timeout | ✅ configurável (padrão do módulo) |
| Tentativas | ✅ máximo 3, com backoff |
| 429 | ✅ respeita `Retry-After` (cap 10 s) |
| 4xx | ✅ **não** retenta (erro de payload) |
| 5xx | ✅ retenta até 3 |
| Segredo em mensagem | ✅ `_limpar_segredo` em todo detalhe |
| Idempotência | ✅ `Idempotency-Key` + dedup local |

### A lacuna corrigida: logging

**Antes (29/11):** `resend.py` não tinha `logging`. Uma falha em produção era
**silenciosa** — nenhum rastro do que aconteceu.

**Agora:**

```python
_log = logging.getLogger(__name__)
```

O wrapper `enviar()` chama `_registrar()` em **todo** desfecho. Isso cobre os
9 pontos de retorno do núcleo e qualquer um adicionado no futuro.

| Estado | Nível |
|---|---|
| `ENVIADO` / `JA_ENVIADO` | `INFO` |
| `NAO_CONFIGURADO` / `PAYLOAD_INVALIDO` | `WARNING` |
| `FALHA_REDE` / `FALHA_PROVEDOR` / `LIMITE_EXCEDIDO` | `ERROR` |

### O que o log contém — e o que nunca contém

| Registrado | Nunca registrado |
|---|---|
| estado, tipo de alerta | **API key** |
| domínio do destinatário (`@exemplo.com`) | **e-mail completo** |
| código HTTP, tentativas, duração | **corpo do e-mail** |
| id da mensagem | **token de webhook** |
| detalhe do erro (já redigido) | — |

**Três testes travam isso:** `test_log_nunca_contem_api_key`,
`test_log_nunca_contem_email_completo`, `test_log_nunca_contem_corpo`.

### Falha de configuração vs indisponibilidade

| Situação | Estado | Ação do operador |
|---|---|---|
| Sem API key | **NAO_CONFIGURADO** | cadastrar a variável |
| Chave inválida (401) | FALHA_PROVEDOR | trocar a chave |
| Domínio não verificado (403) | FALHA_PROVEDOR | verificar o domínio |
| 429 | LIMITE_EXCEDIDO | aguardar / reduzir volume |
| 5xx / timeout | FALHA_REDE / FALHA_PROVEDOR | investigar o provedor |

**A distinção aparece no log.** `NAO_CONFIGURADO` é `WARNING` (problema nosso);
`FALHA_PROVEDOR` é `ERROR` (problema externo).

---

## 9. Testes automatizados

| Arquivo | Testes | Foco |
|---|---|---|
| `tests/test_resend.py` | 33 | cliente, templates, idempotência |
| `tests/test_integracoes.py` | 10 | cliente legado |
| **`tests/test_resend_producao.py`** | **30** | **logging, variáveis, resiliência** |

### `test_resend_producao.py` — o que cobre

| Grupo | Testes |
|---|---|
| Logging do desfecho | 9 |
| Variáveis no `render.yaml` | 6 |
| Resiliência (7 status + timeout + rede) | 12 |
| Segredo no código | 1 |
| Apoio | 2 |

**Todos usam mock. Nenhum consome crédito. Nenhum acessa a internet.**

```
1312 passed, 14 skipped
ruff: All checks passed
mypy: Success (69 arquivos)
```

---

## 10. Teste real

### O teste de 28/11 (histórico)

| Item | Valor |
|---|---|
| Data | 28/11/2026, 23:24:41 UTC |
| HTTP | **200** |
| ID da mensagem | `01a22479-...` |
| Remetente | `onboarding@resend.dev` |
| Destinatário | o e-mail do dono da conta |
| Recebimento | **confirmado pelo destinatário** |

### O teste de hoje (29/11)

**NÃO EXECUTADO — PENDENTE DE CONFIGURAÇÃO.**

| Condição | Estado |
|---|---|
| API key válida | ✅ |
| **Remetente permitido** | ❌ **`alertas@flexcurtail.local` não entrega** |
| Domínio verificado | ❌ não existe |
| Destinatário autorizado | ✅ (o dono da conta) |

**Por que não executei:** o `.env` aponta para `alertas@flexcurtail.local`.
Um envio com esse remetente falharia com 403. Repetir o teste exigiria
**sobrescrever o remetente em memória** com `onboarding@resend.dev` — o que é
possível, mas consumiria uma requisição real sem necessidade nova de informação:
o teste de 28/11 já comprovou que essa combinação funciona.

**Aguardando autorização** para repetir com o remetente de teste.

### Os três níveis de comprovação

| Nível | Estado |
|---|---|
| Requisição aceita pelo Resend | ✅ 28/11 (HTTP 200) |
| Mensagem entregue | ✅ 28/11 (id retornado) |
| **Recebida na caixa de entrada** | ✅ 28/11 (confirmado pelo destinatário) |

**Os três níveis foram comprovados em 28/11** — com `onboarding@resend.dev`.
**Não** com `alertas@flexcurtail.local`.

---

## 11. Limitações conhecidas

| # | Limitação | Impacto |
|---|---|---|
| **L1** | **Nenhum domínio próprio verificado** | sem envio a terceiros |
| **L2** | `resend.dev` só entrega ao dono da conta | inútil em produção real |
| **L3** | Default do código é `.local` | falha silenciosa se a env não for cadastrada |
| **L4** | **Nenhum consumidor de `notificar()` no app** | a integração não é acionada por nenhum fluxo |
| **L5** | Valores não cadastrados no Render | ação manual pendente |
| **L6** | Webhook sem segredo configurado | não recebe eventos |

### L4 é a mais relevante

`notificar()` existe, está testado e é robusto — mas **nenhum módulo de `app/`
o chama**. Verifiquei: só aparece em testes.

**A integração está implementada e não conectada.** Sem isso, nenhum e-mail é
enviado em produção, independentemente da configuração.

**Não corrigi** — a tarefa proíbe "criar novas funcionalidades de notificação".
Registro como lacuna.

---

## 12. Checklist de implantação

### Antes do deploy

- [x] `render.yaml` declara `FLEXCURTAIL_RESEND_FROM` (corrigido 29/11)
- [x] Logging de envio com proteção de segredo
- [x] Testes automatizados (30 novos, 1312 no total)
- [x] Ruff e Mypy limpos
- [x] Nenhuma credencial no repositório

### Ação manual no Render

- [ ] Cadastrar `FLEXCURTAIL_RESEND_API_KEY`
- [ ] Cadastrar `FLEXCURTAIL_RESEND_FROM` = `onboarding@resend.dev`
- [ ] Cadastrar `FLEXCURTAIL_RESEND_WEBHOOK_SECRET` (se usar webhooks)

### Ação manual no Resend

- [ ] Decidir: `resend.dev` (só testes) ou domínio próprio
- [ ] Se domínio próprio: registrar, adicionar DNS, aguardar verificação
- [ ] Trocar o remetente após verificar

### Para envio a terceiros (obrigatório)

- [ ] **Comprar um domínio** (~R$ 40/ano) — **não autorizado**
- [ ] Verificar SPF/DKIM no Resend
- [ ] Atualizar `FLEXCURTAIL_RESEND_FROM`

### Pendente de código

- [ ] Conectar `notificar()` a um fluxo real (ingestão/processamento)

### Validação final

- [ ] 1 envio real com `onboarding@resend.dev`
- [ ] Confirmar `estado=ENVIADO` e o id no log
- [ ] Confirmar recebimento na caixa

---

## 13. Resumo

| Camada | Estado |
|---|---|
| Implementação | ✅ **validada** (1312 testes) |
| Logging | ✅ **corrigido em 29/11** |
| Variáveis no código | ✅ corretas |
| Variáveis no `render.yaml` | ✅ **corrigido em 29/11** |
| Variáveis no Render (valores) | ❌ **pendente — manual** |
| Remetente para produção | ❌ **`alertas@flexcurtail.local` não entrega** |
| Consumidor no app | ❌ **nenhum** |
| Teste real | ✅ 28/11 (com `resend.dev`) |

**A implementação está pronta. A configuração externa não.**
