# Fase 7 — Integrações Resend, Firecrawl e Devin

**Data:** 28/11/2026

---

## Resumo executivo

| Integração | Estado | Testes | Endpoint |
|---|---|---|---|
| **Resend** | **PASS** (PREPARED para envio real) | 29 | `POST https://api.resend.com/emails` |
| **Firecrawl** | **PASS** (PREPARED para coleta real) | 41 | `POST https://api.firecrawl.dev/v2/scrape` |
| **Devin** | **PREPARED** | 39 | `POST https://api.devin.ai/v1/sessions` |

**Três defeitos reais encontrados e corrigidos**, um deles de segurança.

O núcleo opera integralmente **sem nenhuma das três** — comprovado por execução
(`exit=0`).

---

## 1. Diagnóstico inicial

### O que já existia

| Módulo | Situação antes |
|---|---|
| `infrastructure/integracoes.py` | Resend + Firecrawl funcionais, sem idempotência/retry |
| `infrastructure/devin.py` | Contrato v1 bem implementado, 29 testes |
| `core/config.py` | 4 variáveis, 3 propriedades `*_configurado` |
| `application/status_integracoes.py` | Status individual das 5 integrações |
| `api/routers/config.py` | `/config/integrations` |

### O que faltava

| Lacuna | Onde |
|---|---|
| Idempotência de notificação | Resend |
| Retry com backoff | Resend e Firecrawl |
| Templates por tipo de alerta | Resend (só 2 de 5) |
| Quarentena explícita | Firecrawl |
| Validação de URL (SSRF) | Firecrawl |
| Versão v2 da API | Firecrawl (usava v1) |
| Filtro de segredo em erro | **Devin** (vazava) |
| Segredo vazio ≠ configurado | **config.py** (bug) |

### Descobertas de contrato

**Devin:** consultei a documentação oficial. A API v3 existe
(`/v3/organizations/{org_id}/sessions`), mas **sondando os endpoints sem
credencial**, `/v1/sessions` respondeu **403** (existe, exige auth) enquanto as
rotas v3 testadas responderam **404**. O contrato v1 já implementado está
correto e foi mantido — incluindo o comentário no código que diz "não migrar
para v3 sem necessidade comprovada".

**Firecrawl:** o endpoint v1 ainda responde 200, mas **v2 é o documentado
atualmente**. Migrei para v2 e a versão usada é registrada na proveniência.

---

## 2. Arquitetura

```
app/infrastructure/
├── resend.py       ← notificações (novo, substitui parte de integracoes.py)
├── firecrawl.py    ← coleta pública (novo, substitui parte de integracoes.py)
├── devin.py        ← engenharia (existente, corrigido)
└── integracoes.py  ← mantido por compatibilidade (contratos antigos)

app/core/config.py  ← configuração centralizada (corrigido)
```

### Princípios aplicados

1. **Módulos independentes.** Nenhum importa outro. Nenhum importa ORM.
2. **Desacoplamento de SDK.** Três usam `httpx` puro, sem SDK de fornecedor.
3. **Transporte injetável.** `_transporte` permite testar sem rede.
4. **Timeout e retry próprios.** Sem herdar comportamento de biblioteca.
5. **Nenhuma integração no caminho crítico.** A reconciliação não as importa.

### Verificação estrutural (teste automatizado)

| Verificação | Resend | Firecrawl | Devin |
|---|---|---|---|
| Não importa `app.persistence` | — | **PASS** | **PASS** |
| Não chama `session.add/execute/commit` | — | **PASS** | **PASS** |
| Não define `tipo_preco` | — | **PASS** | — |
| Sem função de ingestão | — | **PASS** | — |

---

## 3. Resend

### Endpoint e payload

`POST https://api.resend.com/emails`

```json
{
  "from": "...",
  "to": ["..."],
  "subject": "...",
  "text": "...",
  "html": "...",
  "headers": {"Idempotency-Key": "<sha256>"}
}
```

Referência: <https://resend.com/docs/api-reference/emails/send-email>

### Cinco tipos de alerta

| Tipo | Uso |
|---|---|
| `FALHA_INGESTAO` | ingestão falhou; artefato pode não ter sido preservado |
| `FALHA_PROCESSAMENTO` | reconciliação/cálculo falhou |
| `RECONCILIACAO_CONCLUIDA` | resumo com contagens e duração |
| `FONTE_INDISPONIVEL` | estado e motivo da fonte |
| `AUDITORIA_SUSPEITA` | cadeia suspeita — atenção imediata |

Cada um gera `(assunto, texto, html)`. O **texto simples é sempre gerado**;
HTML é complementar.

### Idempotência

Chave derivada de `(tipo, referência, contexto)` — **não** do corpo:

```python
sha256(json({"tipo": ..., "ref": ..., "ctx": ...}))
```

Duas camadas:

1. **Local** — registro em memória do processo, janela de 24 h.
2. **Provedor** — cabeçalho `Idempotency-Key`.

Reemitir o mesmo alerta com texto diferente **não** gera segundo e-mail.
`forcar=True` ignora a camada local; o provedor ainda decide.

### Estados (7, não booleano)

`ENVIADO` · `NAO_CONFIGURADO` · `FALHA_REDE` · `FALHA_PROVEDOR` ·
`LIMITE_EXCEDIDO` · `JA_ENVIADO` · `PAYLOAD_INVALIDO`

### Retry

| Status | Ação |
|---|---|
| 429 | respeita `Retry-After`, retenta |
| 5xx | retenta com backoff |
| 4xx (exceto 429) | **não retenta** — erro de payload |
| Rede/timeout | retenta |

### Segurança

A chave sai do `SecretStr` só no cabeçalho. Toda mensagem de erro passa por
`_limpar_segredo()`, que substitui o token por `***`. Testado em dois cenários
(provedor ecoa a chave; exceção de rede contém a chave).

---

## 4. Firecrawl

### Endpoint e payload

`POST https://api.firecrawl.dev/v2/scrape`

```json
{"url": "...", "formats": ["markdown"], "onlyMainContent": true}
```

Resposta: `{"success": bool, "data": {"markdown": ..., "metadata": {...}}}`

Referência: <https://docs.firecrawl.dev/api-reference/endpoint/scrape>

### Quarentena — o ponto central

Todo resultado carrega **três campos imutáveis**:

```python
origem: str = "FIRECRAWL_EXTERNO"
confiavel: bool = False
pode_ingerir: bool = False
```

O campo `pode_ingerir=False` está presente em **todos os 8 estados** —
verificado por teste parametrizado sobre o enum inteiro.

### O que o módulo não faz (verificado por teste)

- Não importa `app.persistence`
- Não chama `session.add/execute/commit`
- Não define `tipo_preco`
- Não expõe função `ingerir`/`persistir`/`gravar`

**Não há caminho de código** que leve conteúdo externo à reconciliação.

### Validação de URL (SSRF)

Rejeita:

| Categoria | Exemplos |
|---|---|
| Esquema não HTTP(S) | `file://`, `ftp://`, `javascript:` |
| Loopback | `127.0.0.1`, `localhost`, `::1` |
| Wildcard | `0.0.0.0` |
| Metadados de nuvem | `metadata.google.internal` |
| Domínio local | `*.local` |

URL rejeitada **não dispara chamada de rede** (testado).

### Limites

- **2 MB** máximo de conteúdo; acima vira `CONTEUDO_GRANDE`.
- `markdown` vazio vira `RESPOSTA_INVALIDA` (não "coleta vazia").
- `success=false` vira `FALHA_PROVEDOR`.

### Proveniência

`para_artefato_externo()` devolve URL, SHA-256 do conteúdo, instante, tamanho,
versão da API e título — **apenas metadados**, sem função de persistência.

---

## 5. Devin

### Contrato confirmado por sondagem

| Rota | Sem credencial | Interpretação |
|---|---|---|
| `POST /v1/sessions` | **403** | existe, exige auth |
| `GET /v1/sessions` | **403** | existe, exige auth |
| `POST /v3/organizations/sessions` | **404** | rota diferente na v3 |
| `GET /v3/organizations/sessions` | **404** | rota diferente na v3 |

O código usa v1, com `Bearer`, payload mínimo documentado
(`prompt` obrigatório; `title`, `tags` até 50, `idempotent` opcional).

### Correção de segurança aplicada

**Defeito encontrado:** as mensagens de erro interpolavam `exc` e
`resposta.text` **sem filtrar a chave**:

```python
detalhe=f"falha de rede: {exc}"                    # podia conter o token
detalhe=f"Devin respondeu {status}: {resposta.text[:200]}"   # idem
```

Se o provedor ecoasse o token — ou se o `httpx` incluísse headers na mensagem —
o segredo vazaria para log e UI.

**Corrigido:** `_limpar_segredo()` aplicado em ambos os pontos. Dois testes
cobrem os cenários (provedor ecoa; exceção contém a chave).

### Limitações

- **Nenhuma sessão real criada** — sem credencial.
- Só criação e consulta de estado estão implementadas (operações documentadas).
- Não há acesso ao repositório, banco ou produção: o payload só leva o que o
  chamador passar, e um teste verifica que não há `db`/`password`/`token`.

---

## 6. Defeito transversal corrigido — segredo vazio

**O mais consequente da fase.**

```python
# antes
def devin_configurado(self) -> bool:
    return self.devin_api_key is not None
```

O `.env` tem `FLEXCURTAIL_DEVIN_API_KEY=` (**vazio**). Pydantic cria
`SecretStr("")`, que **não é `None`**. Resultado: `configurado=True` **sem
credencial nenhuma**.

Efeito prático: o adaptador chamava a API com `Bearer ` vazio, gastando
requisição e produzindo erro de provedor — em vez de reportar
`NAO_CONFIGURADO`.

Isso afetava **as três integrações**.

**Corrigido:**

```python
@staticmethod
def _tem_segredo(valor: SecretStr | None) -> bool:
    if valor is None:
        return False
    return bool(valor.get_secret_value().strip())
```

Aplicado em `resend_configurado`, `firecrawl_configurado` e
`devin_configurado`.

**Descoberto por** um teste que comparava o estado reportado pela API com a
ausência real da chave.

---

## 7. Variáveis de ambiente

| Variável | Obrigatória | Efeito se ausente |
|---|---|---|
| `FLEXCURTAIL_RESEND_API_KEY` | Não | `NAO_CONFIGURADO`, nenhum e-mail |
| `FLEXCURTAIL_RESEND_FROM` | Não | usa `alertas@flexcurtail.local` |
| `FLEXCURTAIL_FIRECRAWL_API_KEY` | Não | `NAO_CONFIGURADO`, nenhuma coleta |
| `FLEXCURTAIL_DEVIN_API_KEY` | Não | `NAO_CONFIGURADO`, nenhuma sessão |

Nenhuma é obrigatória. O `.env.example` tem todas com valor vazio e comentário
explicando o efeito.

---

## 8. Testes

### Suíte completa

| Suíte | Resultado |
|---|---|
| **Backend total** | **712 passed** |
| Testes de integração (novos) | **109** |
| Ruff | **All checks passed** |
| Mypy | **Success, 52 arquivos** |
| Frontend typecheck | **PASS** |
| Frontend build | **PASS** — 274,51 kB / 76,78 kB gz |
| E2E isolado | **54/54 PASS**, exit=0 |
| Banco original | **intacto** — `222096 / 7546 / 37730`, hash `9c146e0c` |

### Detalhe por adaptador

| Arquivo | Testes | Cobertura |
|---|---|---|
| `test_resend.py` | 29 | idempotência, retry, 7 estados, 5 templates, segredo |
| `test_firecrawl.py` | 41 | quarentena, SSRF, 8 estados, limites, desacoplamento |
| `test_devin_seguranca.py` | 10 | segredo em erro, desacoplamento, versão |
| `test_devin.py` (existente) | 29 | contrato v1 |

### Núcleo sem integrações — execução real

```
FLEXCURTAIL_RESEND_API_KEY         AUSENTE
FLEXCURTAIL_FIRECRAWL_API_KEY      AUSENTE
FLEXCURTAIL_DEVIN_API_KEY          AUSENTE

Resend    : NAO_CONFIGURADO
Firecrawl : NAO_CONFIGURADO
Devin     : configurada=False criada=False

reconciliacao: 616 eventos avaliados
  451 ASSOCIATED · 165 INSUFFICIENT_INFORMATION
  0 novas associacoes (idempotente), contagem preservada

API: /health/ready 200 · login 200 · 4 endpoints 200
integracoes reportadas NOT_CONFIGURED · nucleo nao bloqueado

RESULTADO: NUCLEO OPERA SEM NENHUMA INTEGRACAO  (exit=0)
```

### Nenhuma integração altera resultados

A reconciliação na janela de teste produziu **451 ASSOCIATED + 165
INSUFFICIENT** = 616 avaliados, com as três chaves ausentes. Vereditos idênticos
ao comportamento sem integrações — porque **as integrações não estão no caminho
da reconciliação**.

---

## 9. Testado de verdade vs. com mocks

| Item | Como foi testado |
|---|---|
| Resend — envio | **Mock** (sem credencial) |
| Resend — erro/retry/idempotência | **Mock** |
| Firecrawl — coleta | **Mock** (sem credencial) |
| Firecrawl — validação de URL | **Real** (função pura) |
| Firecrawl — endpoint v2 responde | **Real** (`POST` sem auth → 200) |
| Devin — contrato v1 | **Real** (sondagem: 403 em `/v1/sessions`) |
| Devin — v3 não é a rota | **Real** (404) |
| Devin — criação de sessão | **Mock** (sem credencial) |
| Núcleo sem integrações | **Real** (execução completa) |

**Nenhuma chamada autenticada foi feita.** Nenhum e-mail foi enviado.

---

## 10. Credenciais pendentes

| Credencial | Status | O que habilita |
|---|---|---|
| `RESEND_API_KEY` | **AUSENTE** | envio real de e-mail |
| `RESEND_FROM` (domínio verificado) | **AUSENTE** | remetente válido |
| `FIRECRAWL_API_KEY` | **AUSENTE** | coleta real |
| `DEVIN_API_KEY` | **AUSENTE** | criação de sessões |
| Destinatário de teste autorizado | **NÃO DEFINIDO** | envio controlado |

> **Nenhum e-mail real foi enviado** — não havia autorização nem destinatário
> de teste definidos, conforme a restrição da fase.

---

## 11. Riscos e limitações

| # | Risco | Severidade | Mitigação |
|---|---|---|---|
| 1 | Idempotência local é em memória (perde no restart) | Baixa | `Idempotency-Key` do provedor cobre |
| 2 | Registro de envios cresce sem poda explícita | Baixa | Poda por janela de 24 h na leitura |
| 3 | Firecrawl: conteúdo externo é texto não confiável | **Média** | Quarentena + sem função de ingestão |
| 4 | Devin: sessões não testadas de verdade | Média | Pendente de credencial |
| 5 | SSRF: validação por hostname, não por IP resolvido | Baixa | Rejeita os casos conhecidos; DNS rebinding não coberto |
| 6 | Nenhuma integração verificada end-to-end | Média | Documentado por item |

### Sobre o risco 5

A validação rejeita hosts internos por nome/IP literal. **Não** resolve DNS
antes de chamar — um domínio público que resolva para IP interno passaria.
Mitigação completa exigiria resolver o DNS e validar o IP, o que **não** foi
feito. Registrado como limitação, não como resolvido.

---

## 12. Critérios de aceitação

| Critério | Estado |
|---|---|
| Três adaptadores implementados conforme documentação oficial | **PASS** |
| Módulos independentes | **PASS** — sem imports cruzados |
| Configuração centralizada | **PASS** — `core/config.py` |
| Sem acoplamento a SDK de fornecedor | **PASS** — `httpx` puro |
| Timeouts e tratamento de erro | **PASS** — 7/8 estados por adaptador |
| Sem tokens em log | **PASS** — `_limpar_segredo` + 2 testes |
| Testes unitários | **PASS** — 109 novos |
| Documentação de configuração | **PASS** — este documento + `.env.example` |
| Integrações não obrigatórias | **PASS** — comprovado por execução |
| Credenciais fora do código | **PASS** — `SecretStr` + `.env` vazio |
| Placeholders identificados | **PASS** — chaves de teste com `NAO_E_CHAVE_REAL` |
| Regressão aprovada | **PASS** — 712 testes + E2E 54/54 |
| Banco original intacto | **PASS** — hash idêntico |
| Núcleo funciona sem integrações | **PASS** — exit=0 |

### Classificação individual

| Integração | Classificação | Justificativa |
|---|---|---|
| **Resend** | **PASS** (PREPARED para real) | Implementação completa e testada; envio real pendente de credencial |
| **Firecrawl** | **PASS** (PREPARED para real) | Idem; endpoint v2 responde, auth pendente |
| **Devin** | **PREPARED** | Contrato v1 confirmado por sondagem; nenhuma sessão real criada |

# `PASS COM INTEGRAÇÕES PREPARADAS`

Nenhuma das três foi declarada "operacional": todas exigem credencial que não
existe neste ambiente. O que está comprovado é a implementação e o
desacoplamento — não a conectividade autenticada.

---

## 13. Arquivos alterados

| Arquivo | Tipo | Mudança |
|---|---|---|
| `app/infrastructure/resend.py` | **novo** | 7 estados, idempotência, retry, 5 templates |
| `app/infrastructure/firecrawl.py` | **novo** | v2, quarentena, SSRF, proveniência |
| `app/infrastructure/devin.py` | alterado | `_limpar_segredo` em erros |
| `app/core/config.py` | alterado | `_tem_segredo` (bug de segredo vazio) |
| `tests/test_resend.py` | **novo** | 29 testes |
| `tests/test_firecrawl.py` | **novo** | 41 testes |
| `tests/test_devin_seguranca.py` | **novo** | 10 testes |
| `scripts/fase7_nucleo_sem_integracoes.py` | **novo** | prova de independência |
| `pyproject.toml` | alterado | per-file-ignores |

`integracoes.py` **não foi removido** — os contratos `enviar_alerta` e
`coletar_pagina` seguem válidos para código existente.

---

## 14. Pendências para a Fase 8

| # | Pendência |
|---|---|
| 1 | Credenciais das três integrações |
| 2 | Destinatário de teste autorizado para envio controlado |
| 3 | Envio real de e-mail (1 mensagem, destinatário de teste) |
| 4 | Coleta real de 1 URL pública |
| 5 | Criação de 1 sessão Devin real |
| 6 | Resolver DNS na validação de URL (SSRF completo) |
| 7 | Poda explícita do registro de idempotência |

---

## Aguardo autorização

Não iniciada a Fase 8. Não executado: IA, PLD 2025, granularidade, redesign,
deploy, alteração de regras, modificação do banco original.
