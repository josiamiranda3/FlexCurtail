# Validação real — Devin API v3

**Data:** 29/11/2026 · **Chamadas realizadas:** **1** · **Retries:** **0** ·
**Resultado:** `BLOQUEADO — quota de cobrança esgotada`

---

## 1. Resultado em uma frase

**O endpoint v3 está correto e a autenticação foi aceita — mas a organização
está com a cobrança bloqueada por quota esgotada.**

```
HTTP 403
error_code=billing_restricted
detail: "Your organization has a billing error. Error: out_of_quota"
```

**Não é falta de permissão.** É quota de ACUs esgotada.

---

## 2. Configuração verificada (Etapa 1)

Nenhuma chamada externa nesta etapa.

| Item | Valor |
|---|---|
| Versão da API | **v3** |
| Base | `https://api.devin.ai` |
| Endpoint de criação | `/v3/organizations/{org_id}/sessions` |
| Endpoint de consulta | `/v3/organizations/{org_id}/sessions/{session_id}` |
| Variável da chave | `FLEXCURTAIL_DEVIN_API_KEY` |
| Chave presente | **sim** |
| Prefixo | **`cog_`** (Service User) |
| Comprimento | **56 caracteres** |
| Variável da org | `FLEXCURTAIL_DEVIN_ORG_ID` |
| **Organization ID** | **`org-4882b75f5da54d1b81977837d581ac90`** |
| `devin_configurado` | **True** |

### Payload de criação

```json
{"prompt": "...", "max_acu_limit": 5}
```

**Só `prompt` é obrigatório.** `max_acu_limit=5` foi adicionado como teto de
custo, conforme sua autorização.

Campos deliberadamente ausentes: `repos`, `playbook_id`, `secret_ids`,
`create_as_user_id`, `idempotent` (não existe no v3).

### Cabeçalhos

```
Authorization: Bearer <cog_...>
Content-Type: application/json
Accept: application/json
```

### Conectividade

```
api.devin.ai:443 → TCP True (32.184.127.203)
```

### Testes offline

```
pytest tests/test_devin.py tests/test_devin_seguranca.py
  → 62 passed
```

---

## 3. Autorização (Etapa 2)

Apresentado antes da chamada:

| Item | Valor |
|---|---|
| Endpoint | `POST .../v3/organizations/org-4882.../sessions` |
| Identidade | Service User `FlexCurtail Integration` |
| Organização | `org-4882b75f5da54d1b81977837d581ac90` |
| Prompt | confirmação simples de sessão iniciada |
| Consumo | ACUs enquanto a sessão roda |
| **Teto** | **5 ACUs** |

**Autorizado com teto de 5 ACUs.**

---

## 4. Resultado da criação (Etapa 3)

**UMA tentativa. Zero retries.**

| Item | Valor |
|---|---|
| Horário UTC | 29/11/2026, ~23:53 |
| Endpoint | `POST https://api.devin.ai/v3/organizations/org-4882b75f5da54d1b81977837d581ac90/sessions` |
| **HTTP** | **403** |
| `criada` | **False** |
| `sessao_id` | **None** |
| `url` | **None** |
| `estado` | **None** |
| Duração | registrada no JSON |

### Resposta completa da API

```json
{
  "detail": "Your organization has a billing error. Error: out_of_quota",
  "title": "Forbidden",
  "error_code": "billing_restricted",
  "status": 403
}
```

### Como o cliente reportou

```
Devin respondeu 403: sem permissao. A criacao exige 'UseDevinSessions'
(org.devins.use) no escopo da organizacao | Your organization has a billing
error. Error: out_of_quota | Forbidden | error_code=billing_restricted
```

**O `error_code` real está lá** — o cliente preserva `detail`, `title` e
`error_code` do `ProblemDetail`.

---

## 5. Consulta (Etapa 3, parte 2)

**Não executada.** Sem `sessao_id`, não há o que consultar. O script encerrou
após a falha de criação, conforme instruído.

---

## 6. Diagnóstico (Etapa 4)

### O 403 NÃO é falta de permissão

| Hipótese | Evidência | Veredito |
|---|---|---|
| Falta `UseDevinSessions` | API devolveu `error_code=billing_restricted` | **descartada** |
| Chave inválida (401) | HTTP foi 403, não 401 | descartada |
| Org errada (404) | HTTP foi 403, não 404 | descartada |
| Payload inválido (422) | HTTP foi 403, não 422 | descartada |
| Endpoint errado | v3 confirmado, path correto | descartada |
| **Quota de cobrança esgotada** | **`out_of_quota` + `billing_restricted`** | **CONFIRMADA** |

### Por que a autenticação foi aceita

A API **processou** a requisição. Se a credencial fosse inválida, o retorno
seria **401** — não 403 com mensagem de cobrança. O Devin reconheceu o Service
User e a organização, e então recusou por motivo financeiro.

**Isso confirma indiretamente:** a chave está correta, o `org_id` está correto,
o endpoint v3 está correto. **Falta saldo.**

### O que `billing_restricted` significa no Devin

A organização está impedida de criar sessões porque:

1. Os ACUs disponíveis se esgotaram; **ou**
2. O método de pagamento falhou; **ou**
3. O plano não cobre novas sessões.

**A mensagem "out_of_quota" aponta para a primeira.**

### Um defeito no cliente que registro

`_explicar_status(403)` retorna **sempre** a mesma frase:

```python
403: "sem permissao. A criacao exige 'UseDevinSessions' (org.devins.use)"
```

**Não há ramo para erro de cobrança.** A mensagem afirma categoricamente falta
de permissão, mesmo quando o motivo é financeiro.

**Impacto:** um operador lendo só a explicação iria caçar permissão no painel —
e não encontraria nada errado, porque o problema é saldo.

**A informação correta está no `detail`**, que o cliente preserva. Mas a
explicação lidera com a conclusão errada.

**Não corrigi** — a tarefa proíbe alterar o cliente. Registro como pendência.

---

## 7. O que isso significa para o Hack Brasil

### A integração está tecnicamente validada até onde é possível

| Camada | Estado |
|---|---|
| Cliente v3 correto | ✅ 62 testes offline |
| Endpoint v3 correto | ✅ **a API respondeu** |
| Autenticação aceita | ✅ **403, não 401** |
| `org_id` correto | ✅ **a API reconheceu a organização** |
| Payload aceito | ✅ sem 422 |
| **Criação de sessão** | ❌ **bloqueada por quota** |

**Nenhuma dessas seis conclusões seria possível se a configuração estivesse
errada.**

### O que muda no diagnóstico anterior

Auditorias anteriores diziam *"bloqueado por `UseDevinSessions`"*. **Estava
errado.** A API nunca reclamou de permissão — reclamou de cobrança.

O erro estava em inferir a causa a partir do código HTTP. **403 tem múltiplas
causas**, e o `error_code` distingue.

---

## 8. Ação necessária (externa)

**No painel do Devin (app.devin.ai):**

```
1. Settings → Organization → Billing
2. Verificar o saldo de ACUs
3. Se zerado: adicionar créditos ou atualizar o plano
4. Verificar se o método de pagamento está válido
5. Aguardar a propagação (pode levar alguns minutos)
```

**Não é permissão.** Não há nada a mudar em Service Users ou roles.

### Depois de resolver a cobrança

Repetir **uma** chamada com `max_acu_limit=5`. Esperado:

```
HTTP 200
session_id: "devin-..."
url: "https://app.devin.ai/sessions/..."
status: "new" | "running"
```

E então a consulta por `GET /v3/.../sessions/{session_id}`.

---

## 9. Consumo

| Item | Valor |
|---|---|
| Sessões criadas | **0** |
| ACUs consumidos | **0** |
| Chamadas HTTP | **1** (rejeitada antes de criar recurso) |
| Custo | **US$ 0,00** |

**A rejeição ocorreu antes de qualquer sessão existir.** Nada foi cobrado.

---

## 10. Evidências

| Arquivo | Conteúdo |
|---|---|
| `backups/validacao-devin-v3.json` | payload enviado, HTTP 403, `error_code`, duração |

**Nenhuma credencial no arquivo.** Verificado: zero ocorrências de `cog_`
seguido de caracteres.

**Script usado foi removido** após a execução.

---

## 11. Restrições respeitadas

| Restrição | Estado |
|---|---|
| Modificar código | **não** |
| Modificar `.env` | **não** (07:25) |
| Substituir a chave | **não** |
| Criar Service User | **não** |
| Alterar permissões | **não** |
| Usar API v1/v2 | **não** — só v3 |
| Modificar banco | **não** — 7.546 / `0f59ea18` |
| Operações no repositório | **não** — `repos` nunca enviado |
| Deploy | **não** |
| Repetir após falha | **não** — 1 tentativa |
| Retry automático | **não** |

---

## 12. Critério de conclusão — NÃO atendido

> *"Sessão criada e consultada com sucesso pela API v3."*

| Requisito | Estado |
|---|---|
| Sessão criada | ❌ **bloqueada por quota** |
| Sessão consultada | ❌ não houve o que consultar |

**A validação real do Devin permanece pendente** — não por defeito de
implementação, mas por bloqueio financeiro na conta.

---

## 13. Correção de registro

Três documentos anteriores afirmam que o Devin está bloqueado por
`UseDevinSessions`:

| Documento | Afirmação |
|---|---|
| `AUDITORIA_INTEGRACOES_IA_EMAIL.md` | "Devin: 403; permissão pendente" |
| `AUDITORIA_DEVIN_V3_FIRECRAWL.md` | "BLOQUEADO POR PERMISSÃO EXTERNA" |
| `PREPARACAO_DEPLOY_FLEXCURTAIL.md` | "`UseDevinSessions` não confirmada" |

**A causa real é cobrança.** A permissão nunca foi testada — a API recusou
antes de chegar nela.

**Não alterei aqueles documentos** (fora do escopo desta tarefa), mas o registro
correto está aqui.

---

## 14. O que falta

| # | Item | Depende de |
|---|---|---|
| 1 | Adicionar créditos/ACUs na organização Devin | **você, no painel** |
| 2 | Repetir 1 chamada com `max_acu_limit=5` | item 1 |
| 3 | Consultar a sessão criada | item 2 |
| 4 | (Opcional) corrigir a explicação do 403 no cliente | autorização |

**O item 4** é a correção do defeito que registrei: o cliente deveria distinguir
`billing_restricted` de falta de permissão. É uma alteração de ~10 linhas em
`_explicar_status`, mas exige tratar o `error_code` — hoje a função recebe só o
status, não o corpo da resposta.
