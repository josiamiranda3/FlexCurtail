# Validação real do Resend

**Data:** 28/11/2026 · **E-mails enviados:** **exatamente 1** · **Resultado:** `APROVADO`

> Substitui o relatório anterior (`BLOQUEADO`), cujo impedimento — remetente em
> domínio `.local` — foi resolvido com o domínio de teste oficial do Resend.

---

## 1. Resultado

# `APROVADO`

A API do Resend **aceitou** a mensagem. Autenticação válida, remetente aceito,
destinatário aceito, resposta com identificador.

**Aceitação não é entrega.** O Resend aceitou a mensagem para processamento; o
recebimento efetivo depende de confirmação do destinatário (seção 9).

---

## 2. Evidências técnicas

| Item | Valor |
|---|---|
| Horário UTC | `2026-11-28T23:24:41.463382+00:00` |
| Endpoint | `POST https://api.resend.com/emails` |
| **Código HTTP** | **200** |
| **ID da mensagem** | `01a22479-bb79-7a22-a10e-91abb3bddccc` |
| Tempo de resposta (medido) | **0,64 s** |
| Duração reportada pelo cliente | **640 ms** |
| Estado do cliente | **`ENVIADO`** |
| **Remetente** | `onboarding@resend.dev` |
| **Destinatário** | `jmolima2000@gmail.com` |
| Assunto | `Validação de integração — FlexCurtail + Resend` |
| Detalhe do cliente | `mensagem aceita pelo Resend` |
| Anexos | nenhum |

---

## 3. Garantia de tentativa única

O cliente foi instanciado com `max_tentativas=1`:

```python
cliente = ResendCliente(max_tentativas=1)
```

Verificação da lógica:

| Construção | Com `max_tentativas=1` |
|---|---|
| `range(1, self.max_tentativas + 1)` | `range(1, 2)` → **`[1]`**, uma iteração |
| `if tentativa < self.max_tentativas` | `1 < 1` → **`False`**, nunca retenta |

O script também abortava se `cliente.max_tentativas != 1`, verificado **antes** da
chamada. E imprimiu o valor efetivo (`1`) na saída.

**Uma requisição `POST /emails`.** Nenhuma segunda.

Além disso, `forcar=True` foi usado para ignorar a deduplicação local em memória —
o processo era novo, mas explicitá-lo elimina a possibilidade de a mensagem ter
sido silenciosamente suprimida e eu ter interpretado isso como sucesso.

---

## 4. Precedente: o bloqueio anterior

O relatório anterior registrou `BLOQUEADO` por dois motivos objetivos:

1. **Remetente em domínio `.local`** — `.local` é reservado por RFC 6762 (mDNS),
   não resolve no DNS público. Medido: `flexcurtail.local`, `flexcurtail.com` e
   `flexcurtail.com.br` **não resolvem**. O Resend exige registros SPF/DKIM/DMARC
   para verificar domínio, o que é impossível para um domínio inexistente.

2. **Chave restrita** — `GET /domains` retornou `401` com
   `"This API key is restricted to only send emails"`. A chave é válida, mas tem
   escopo só-envio. Isso **não** impede enviar; impede ler.

A mudança autorizada para `onboarding@resend.dev` resolveu o motivo 1. O motivo 2
permanece — e é irrelevante para envio.

**O bloqueio anterior foi correto.** Enviar com `@flexcurtail.local` teria
consumido a autorização e produzido um erro de configuração, não um envio.

---

## 5. Alteração temporária da configuração

### Como foi feita

A primeira tentativa de alteração (via `Get-Content`/`WriteAllLines` do PowerShell)
**corrompeu um byte de uma linha de comentário com acento** — o `.env` não está em
UTF-8 limpo.

Detectado por diff antes de qualquer envio: 4 linhas diferentes, quando deveria
haver 2. Restaurei do backup e confirmei hash idêntico ao original.

A segunda tentativa usou operação **byte-level** em Node: localizou o prefixo ASCII
`FLEXCURTAIL_RESEND_FROM=`, substituiu apenas os bytes do valor, preservou todo o
resto.

### Prova de que só a variável autorizada mudou

| Verificação | Resultado |
|---|---|
| Delta de bytes | **−4** (exatamente `alertas@flexcurtail.local` → `onboarding@resend.dev`) |
| Prefixo (bytes 0–809) | **idêntico** |
| Sufixo após a troca (941 bytes) | **idêntico** |
| Total de variáveis | **20 → 20** |

Nenhuma outra variável foi tocada.

---

## 6. Restauração

Confirmada por hash criptográfico:

```
hash antes da alteração : AE06C0E0BDD0E30E5C10645E0B06F1388670B11276224C45DE10E3E339230AD6
hash após restauração   : AE06C0E0BDD0E30E5C10645E0B06F1388670B11276224C45DE10E3E339230AD6
IDÊNTICO                : True
```

| Verificação | Estado |
|---|---|
| `FLEXCURTAIL_RESEND_FROM` | `alertas@flexcurtail.local` — **restaurado** |
| Total de variáveis | **20** — inalterado |
| `FLEXCURTAIL_RESEND_API_KEY` | **presente, 36 caracteres, intacta** |
| Hash do arquivo | **idêntico ao original** |

O backup está preservado em `backups/env-antes-resend-20261128-200626.env.bak`
(protegido por `backups/env-*/` no `.gitignore`).

---

## 7. Integridade do ambiente

| Verificação | Estado |
|---|---|
| Banco ORIGINAL | **222.096 / 7.546 / 32** — idêntico ao baseline |
| Hash da cadeia de auditoria | `0f59ea1888091452` — **idêntico** |
| Código (`resend.py`) | **não modificado** (08:41, anterior à execução) |
| Migrations | **nenhuma nova** — original em `0013`, isolado em `0017` |
| Porta 8000 | **intacta** — responde 200 |
| Deploy | **nenhum** |
| Webhooks | **não configurados** |
| Chamadas Firecrawl / Devin / Gemini | **nenhuma** |
| Scripts auxiliares | **removidos** após uso |

---

## 8. Chamadas externas realizadas

| # | Momento | Método | Endpoint | HTTP | Propósito |
|---|---|---|---|---|---|
| 1 | turno anterior | `GET` | `api.resend.com/domains` | **401** | verificar domínio (leitura) |
| 2 | **nesta execução** | `POST` | `api.resend.com/emails` | **200** | **envio autorizado** |

**Exatamente um `POST /emails`.** Nenhuma chamada adicional de teste ou consulta.

---

## 9. Aceitação vs. entrega — a distinção

| Etapa | Estado | Como sei |
|---|---|---|
| Chave aceita | **SIM** | HTTP 200, não 401 |
| Remetente aceito | **SIM** | HTTP 200, não 422 |
| Destinatário aceito | **SIM** | HTTP 200, não 422 |
| Mensagem enfileirada | **SIM** | ID `01a22479-…` retornado |
| **Entregue na caixa** | **NÃO CONFIRMADO** | depende do destinatário |

O Resend retornar `200` com ID significa que **aceitou processar**. Não significa
que o Gmail entregou, nem que caiu na caixa de entrada em vez do spam.

**Não declaro entrega confirmada.** Isso exige verificação humana.

### Confirmação necessária

Verificar em `jmolima2000@gmail.com`:

1. Caixa de entrada — assunto `Validação de integração — FlexCurtail + Resend`
2. **Pasta de spam** — remetentes novos (`onboarding@resend.dev`) frequentemente
   caem lá na primeira mensagem
3. Cabeçalho do e-mail deve conter o ID `01a22479-bb79-7a22-a10e-91abb3bddccc`

Se não chegar em nenhuma das duas, o problema provavelmente é reputação do
domínio de teste, não a integração — a API já provou aceitar a mensagem.

---

## 10. O que esta validação prova

| # | Prova | Estado |
|---|---|---|
| 1 | Cliente monta payload correto | **SIM** |
| 2 | Autenticação com a chave real funciona | **SIM** |
| 3 | Contrato `POST /emails` compatível | **SIM** |
| 4 | Remetente de teste aceito pelo Resend | **SIM** |
| 5 | Resposta interpretada (`id`, `estado`) | **SIM** |
| 6 | Retry desabilitado funciona | **SIM** — 1 requisição |
| 7 | Configuração restaurável sem resíduo | **SIM** — hash idêntico |
| 8 | Entrega efetiva | **PENDENTE** — confirmação humana |

### O que continua não validado

- **Envio com domínio próprio.** `alertas@flexcurtail.local` segue inválido. O
  caminho de produção exige registrar e verificar um domínio real.
- **Webhooks de entrega.** Implementados e testados offline, nunca recebidos de
  verdade — exigem endpoint público.
- **Outros tipos de alerta.** Só `RECONCILIACAO_CONCLUIDA` foi exercitado.

---

## 11. Situação da integração Resend

| Aspecto | Estado |
|---|---|
| Código de envio | **implementado** |
| Testes offline | **passando** |
| Chave | **válida** |
| Envio real (domínio de teste) | **validado** |
| Envio real (domínio próprio) | **não configurado** |
| Webhooks reais | **nunca recebidos** |

# `APROVADO` para envio transacional via domínio de teste.

**`PENDENTE` para produção** — exige domínio verificado.

---

## 12. Confirmações finais

- **Exatamente um e-mail enviado.** Nenhum segundo envio, em nenhuma
  circunstância.
- **Uma requisição `POST /emails`.** Nenhuma chamada adicional de teste.
- **Retry desabilitado** (`max_tentativas=1`), verificado antes da chamada.
- **`.env` restaurado** com hash SHA256 idêntico ao original.
- **Nenhuma outra variável alterada** — 20 antes, 20 depois.
- **API Key intacta.**
- **Nenhuma alteração em produção** — bancos, código, migrations e porta 8000
  intocados.
- **Nenhuma credencial exposta** — chave tratada por presença e tamanho.

---

## 13. Próximos passos sugeridos (não executados)

| # | Ação | Requer |
|---|---|---|
| 1 | Confirmar recebimento (caixa + spam) | ação do destinatário |
| 2 | Registrar domínio próprio e verificar no Resend | autorização + DNS |
| 3 | Validar webhooks com endpoint público | autorização + túnel/HTTPS |
| 4 | Validar Devin | autorização + GitHub conectado |

Nenhuma foi executada. Aguardo autorização separada.
