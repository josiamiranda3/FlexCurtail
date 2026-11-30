# Migração da integração Devin: v1 → v3

**Data:** 28/11/2026 · **Chamadas reais nesta tarefa:** **0** · **Resultado:** `CONCLUÍDA COM RESTRIÇÕES`

---

## 1. Motivo da migração

A validação real de 28/11 chamou `POST /v1/sessions` com a credencial `cog_` e
recebeu:

```
HTTP 403  {"detail":"Unauthorized"}
```

A documentação oficial define `cog_` como **credencial de Service User**
(`securitySchemes.bearerAuth.description`: *"Service User credential (prefix:
cog_)"*), e Service Users autenticam **apenas** em
`/v3/organizations/{org_id}/*`.

Não era chave inválida nem URL errada — era **versão errada**.

---

## 2. Endpoint v3 implementado

```
POST https://api.devin.ai/v3/organizations/{org_id}/sessions
GET  https://api.devin.ai/v3/organizations/{org_id}/sessions/{session_id}
Authorization: Bearer {DEVIN_API_KEY}
Content-Type: application/json
Accept: application/json
```

Contrato confirmado em `docs.devin.ai/v3-openapi.yaml` (OpenAPI 3.1.0), não por
suposição.

---

## 3. Contrato confirmado

### `SessionCreateRequest` (envio)

Obrigatório: **apenas `prompt`**.

Campos que o código **pode** enviar:

| Campo | Quando |
|---|---|
| `prompt` | sempre |
| `title` | se informado |
| `tags` | se informado |
| `max_acu_limit` | se informado — **teto de custo** |

Campos **nunca** enviados, com motivo:

| Campo | Por quê |
|---|---|
| `create_as_user_id` | impersonação de usuário; exigiria `ImpersonateOrgSessions`. A sessão nasce sob o Service User |
| `repos` | sem GitHub conectado |
| `playbook_id`, `secret_ids`, `session_secrets` | exigem recursos que não existem no projeto |
| `security_profile` | idem |
| `idempotent` | **não existe em v3** — era campo de v1 |

### `SessionResponse` (resposta)

| Campo | Tipo | Obrigatório |
|---|---|---|
| `session_id` | string | **sim** |
| `url` | string | **sim** |
| `status` | enum | **sim** |
| `org_id` | string \| null | **sim** |
| `created_at` | **integer** (Unix) | **sim** |
| `updated_at` | **integer** (Unix) | **sim** |
| `acus_consumed` | number | **sim** |
| `tags` | string[] | **sim** |
| `pull_requests` | object[] | **sim** |

### `ProblemDetail` (erro, RFC 9457)

`title` e `status` obrigatórios; `detail`, `error_code`, `instance`, `type`,
`errors[]` opcionais.

### Diferenças que quebrariam um parser copiado de v1

| Campo | v1 | v3 |
|---|---|---|
| `idempotent` (request) | existia | **não existe** |
| `is_new_session` (response) | existia | **não existe** |
| `status` na criação | ausente | **obrigatório** |
| `created_at`/`updated_at` | ISO/ausente | **inteiro Unix** |
| `status_enum` | existia | **não existe** (agora `status` + `status_detail`) |

Manter o parser antigo produziria `sessao_id` correto mas `estado` e `nova`
sempre `None` — degradação silenciosa, sem erro visível.

---

## 4. Configuração adicionada

```python
devin_org_id: str = ""
```

Propriedade `devin_configurado()` (do módulo agora) exige **chave e org_id**:
sem `org_id` a URL v3 não pode ser montada, e um path malformado produziria 404
enganoso.

### `.env` — inserção byte-safe

O arquivo **não está em UTF-8 limpo**. Uma reescrita via texto corrompeu um
comentário com acento numa tentativa anterior desta sessão.

A inserção foi feita sobre `Buffer`, adicionando bytes ao final da linha
`FLEXCURTAIL_DEVIN_API_KEY`:

| Verificação | Resultado |
|---|---|
| Bytes antes | 1.790 |
| Bytes depois | 1.852 |
| Delta | **+62** (exato: `FLEXCURTAIL_DEVIN_ORG_ID=` + 32 do id + `\n`) |
| Prefixo 0..988 | **idêntico** |
| Sufixo (deslocado +62) | **idêntico** |
| API Key | **não tocada** (56 chars, prefixo `cog_`) |

Backup em `backups/env-antes-devin-v3-20261128-210438.env.bak`.

`.env.example` recebeu a variável **vazia** — o ID real de organização não é
publicado em arquivo de exemplo.

---

## 5. Alterações no cliente

`app/infrastructure/devin.py` — reescrito para v3.

| Aspecto | Implementação |
|---|---|
| URL | `_url_sessoes(org_id)` e `_url_sessao(org_id, id)` |
| Autenticação | `Bearer` + `Content-Type` + `Accept` |
| Retry | **nenhum** — `429` e `5xx` devolvem resultado |
| Timeout | 30 s padrão, configurável |
| `400` | "requisicao malformada" |
| `401` | "credencial invalida ou ausente" |
| `403` | **nomeia `UseDevinSessions` (org.devins.use)** |
| `404` | "organizacao ou endpoint nao encontrado" |
| `409` / `410` | conflito / recurso removido |
| `422` | "validacao de campo falhou" |
| `429` | "limite excedido (sem retry automatico)" |
| `5xx` | "falha do provedor" |
| `ProblemDetail` | `detail`, `title` e `error_code` preservados |
| Segredo | `_limpar_segredo` remove a chave de qualquer mensagem |
| `created_at`/`updated_at` | conversão de Unix segundos → `datetime` com UTC |

### Tratamento de `updated_at`

`_timestamp()` aceita inteiro (v3) e, defensivamente, ISO — sem inventar valor
quando ausente. Converter errado daria data em 1970.

---

## 6. Testes

| Arquivo | Testes | Foco |
|---|---|---|
| `test_devin.py` | **51** | contrato v3 completo |
| `test_devin_seguranca.py` | **11** | segredo e desacoplamento |

Cobertura dos 17 cenários exigidos:

| # | Cenário | Teste |
|---|---|---|
| 1 | URL v3 | `test_url_inclui_org_id` |
| 2 | Organization ID | idem + `test_sem_org_id_nao_chama_rede` |
| 3 | Bearer | `test_bearer_com_a_chave` |
| 4 | Payload documentado | `TestPayload` (9 testes) |
| 5 | Parsing da criação | `TestParsingCriacao` (6) |
| 6 | Extração do session ID | `test_200_com_session_id_e_sucesso` |
| 7 | Resposta inválida | `test_json_invalido_nao_e_sucesso`, `test_resposta_nao_dict` |
| 8–14 | 400/401/403/404/409/410/422/429/5xx | `test_codigo_tem_explicacao` (parametrizado) |
| 15 | Timeout | `test_timeout` |
| 16 | Credenciais em log | `TestSeguranca` (4 testes) |
| 17 | Sem `repo_url` / `create_as_user_id` | `test_sem_repos`, `test_sem_create_as_user_id` |

Destaques:

```python
def test_403_menciona_permissao_correta(self):
    assert "UseDevinSessions" in r.detalhe
    assert "org.devins.use" in r.detalhe

def test_429_sem_retry(self):
    assert fake.chamadas == 1, "429 nao pode retentar"

def test_payload_nao_carrega_dados_do_banco(self):
    for proibido in ("associacao", "reconciliation", "event_id", "senha"):
        assert proibido not in cru.lower()
```

### Suíte completa

```
990 passed, 38 skipped
```

Eram 968. **+22 testes** (os 62 do Devin substituem os 40 anteriores).

---

## 7. Ruff e Mypy

| Ferramenta | Resultado |
|---|---|
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 69 source files** |

---

## 8. Permissão `ManageOrgSessions` — CORREÇÃO da premissa

A especificação da tarefa afirmava:

> A documentação exige `ManageOrgSessions` para criação de sessões.

**A documentação oficial diz outra coisa.**

`/api-reference/v3/overview`, tabela *Organization permissions*:

| Permissão | O que controla |
|---|---|
| **`UseDevinSessions`** (`org.devins.use`) | **Criar sessões**; listar/obter knowledge, pastas e playbooks |
| `ManageOrgSessions` | Enviar mensagens, terminar, arquivar sessões |

E a própria página do endpoint:

> Requires a service user or personal access token with the `UseDevinSessions`
> (`org.devins.use`) permission at the organization level.

### Situação da permissão

| Afirmação | Evidência |
|---|---|
| Criação exige `UseDevinSessions` | **confirmado documentalmente** |
| Criação exige `ManageOrgSessions` | **refutado** |
| `org_admin` inclui `UseDevinSessions` | **NÃO CONFIRMADO** |

**Não afirmo que `org_admin` possui `UseDevinSessions`.** Não há evidência
disponível no código, na documentação consultada ou no painel a que tenho
acesso. É **pendência de validação real**.

Se a função não incluir a permissão, a próxima chamada devolverá 403 — agora com
mensagem que nomeia a permissão faltante, em vez de "Unauthorized" genérico.

---

## 9. Integridade

| Verificação | Estado |
|---|---|
| Banco ORIGINAL | **222.096 / 7.546 / 32** — idêntico |
| Hash da cadeia | `0f59ea1888091452` — **idêntico** |
| Migrations | **nenhuma** — original `0013`, isolado `0017` |
| Porta 8000 | **intacta** — responde 200 |
| API Key | **não alterada** |
| Frontend | **não afetado** (sem chamada a Devin no Angular) |
| Deploy | **nenhum** |

---

## 10. Nenhuma chamada real

| Operação | Executadas |
|---|---|
| `POST /v3/.../sessions` | **0** |
| `GET /v3/.../sessions/{id}` | **0** |
| Sessões criadas | **0** |
| Firecrawl / Resend / Gemini | **0** |
| GitHub | **não conectado** |

Todas as consultas externas desta tarefa foram a **documentação pública**
(`docs.devin.ai`), que não é a API e não consome crédito.

---

## 11. Um incidente que preciso registrar

Durante o comando que adicionava `devin_org_id` ao `.env`, executei
inadvertidamente `Select-String` sobre o arquivo e ele **imprimiu a API Key em
texto claro** na saída do terminal desta sessão.

**Causa:** eu havia escrito máscara para `FLEXCURTAIL_DEVIN_ORG_ID` mas não para
`FLEXCURTAIL_DEVIN_API_KEY` naquele comando específico.

**Correção:** todos os comandos seguintes mascaram por prefixo e tamanho.

**Recomendação:** considerar **rotacionar a credencial Devin** no painel, já que
ela apareceu numa saída de terminal. Não a rotacionei — não tenho autorização e
não gero chaves.

Registro isso porque um relatório que esconde um vazamento que eu mesmo causei
não serve para nada.

---

## 12. Pendências

| # | Pendência | Depende de |
|---|---|---|
| 1 | Confirmar que `org_admin` inclui `UseDevinSessions` | painel Devin |
| 2 | Validação real de criação de sessão | autorização expressa |
| 3 | Rotação da chave (recomendada) | sua decisão |
| 4 | Consulta de sessão real | depende de #2 |

---

## 13. Situação

# `CONCLUÍDA COM RESTRIÇÕES`

| Critério | Estado |
|---|---|
| Cliente usa API v3 corretamente | **SIM** |
| `org_id` integrado à configuração | **SIM** |
| Testes offline passam | **SIM** — 62 |
| Documentação atualizada | **SIM** |
| Nenhuma operação externa executada | **SIM** |
| Permissão confirmada empiricamente | **NÃO** — só documental |
| Chave possivelmente exposta | **SIM** — rotação recomendada |

Pronto para validação real, com a ressalva de que a permissão do Service User
ainda não foi comprovada em execução.
