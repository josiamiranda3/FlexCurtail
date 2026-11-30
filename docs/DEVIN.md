# Devin — adaptador de apoio de engenharia

## Enquadramento

Devin é **plataforma de engenharia autônoma**, não serviço de domínio. Não
participa da reconciliação, do cálculo nem da auditoria. **Nenhuma
funcionalidade do produto depende dela.** Um teste garante que o adaptador não
importa `app.domain`, `reconciliation` nem `calculation`.

## Versão implementada: v1

| Item | Valor |
|---|---|
| Versão | **v1** (legada, ainda suportada) |
| Base URL | `https://api.devin.ai` |
| Criar sessão | `POST /v1/sessions` |
| Consultar sessão | `GET /v1/sessions/{session_id}` |
| Autenticação | `Authorization: Bearer <chave>` |
| Campos usados | `prompt`, `idempotent`, `title`, `tags` |

Contrato verificado na especificação OpenAPI oficial
(`https://docs.devin.ai/v1-openapi.yaml`), não em suposição.

## Correção registrada: `idempotent_id` → `idempotent`

**O que estava errado.** A implementação anterior enviava:

```python
corpo["idempotent_id"] = idempotent_id   # string
```

e afirmava que isso garantia idempotência.

**O que o contrato diz.** `CreateSessionParams` define:

```yaml
idempotent:
  default: false
  title: Idempotent
  type: boolean
```

**Não existe `idempotent_id`.** O campo é `idempotent`, booleano. Enviar um nome
não documentado não garantia nada — a alegação anterior era falsa.

**Semântica real.** `idempotent: true` faz a API reaproveitar uma sessão já
existente para o mesmo **prompt**, em vez de criar outra. A chave de correlação
é o prompt, não um identificador nosso. Por isso a função expõe `idempotent:
bool` e **não** promete deduplicação por id próprio, que a API não oferece.

### Schema de criação (extrato autoritativo)

```
POST /v1/sessions
  prompt        string    OBRIGATÓRIO
  idempotent    boolean   default false
  title         string|null
  tags          string[]|null   (max 50)
  max_acu_limit integer|null
  playbook_id   string|null
  snapshot_id   string|null
  knowledge_ids string[]|null
  secret_ids    string[]|null
  session_secrets object[]|null
  structured_output_schema object|null
  unlisted      boolean   default false

200 -> CreateSessionResponse
  session_id   string   OBRIGATÓRIO
  url          string   OBRIGATÓRIO
  is_new_session boolean|null
```

### Schema de consulta

```
GET /v1/sessions/{session_id}

200 -> GetSessionResponse
  session_id   string   OBRIGATÓRIO
  status       string   OBRIGATÓRIO
  created_at   string   OBRIGATÓRIO
  updated_at   string   OBRIGATÓRIO
  status_enum  enum|null  (working|blocked|expired|finished|...)
  title, tags, messages, pull_request, ...
```

## API

### `criar_sessao(...) -> ResultadoDevin`

```python
criar_sessao(
    prompt: str,
    titulo: str | None = None,
    idempotent: bool = False,
    tags: list[str] | None = None,
    timeout: float = 30.0,
) -> ResultadoDevin
```

`ResultadoDevin` carrega `configurada`, `criada`, `detalhe`, `sessao_id`, `url`,
`nova`.

Regras de decisão:

| Situação | `criada` |
|---|---|
| Sem `DEVIN_API_KEY` | `False` — **sem chamada de rede** |
| `prompt` vazio | `False` — sem chamada de rede |
| HTTP 200 com `session_id` válido | **`True`** |
| HTTP 200 **sem** `session_id` | `False` |
| HTTP 200 com `session_id` vazio/não-string | `False` |
| HTTP ≥ 400 | `False` |
| JSON inválido | `False` |
| Timeout | `False` — detalhe avisa que a sessão **pode** ter sido criada |
| Falha de rede | `False` |

### `consultar_sessao(...) -> EstadoSessaoDevin`

Devolve `encontrada=True` apenas quando a resposta traz `status` (obrigatório no
contrato). Sem `status`, é tratada como não localizada.

## Operações suportadas — e não suportadas

| Operação | Status |
|---|---|
| Criar sessão | **implementada** (`POST /v1/sessions`) |
| Consultar sessão | **implementada** (`GET /v1/sessions/{session_id}`) |
| Enviar mensagem | **não implementada** — sem necessidade no escopo |
| Arquivar/terminar | **não implementada** — sem necessidade no escopo |
| Listar sessões | **não implementada** — sem necessidade no escopo |

Operações não implementadas **não foram inventadas**.

## Migração futura para v3

A v3 existe e é a recomendada para projetos novos. **Não migramos por
preferência**: a v1 continua suportada durante a depreciação, e a v3 exigiria
credencial diferente (`cog_` service user) e `org_id`, que não temos.

| Aspecto | v1 (implementada) | v3 (futura) |
|---|---|---|
| Auth | chave `apk_*` | service user `cog_*` |
| Criar | `POST /v1/sessions` | `POST /v3/organizations/{org_id}/sessions` |
| Consultar | `GET /v1/sessions/{id}` | `GET /v3/organizations/{org_id}/sessions/{devin_id}` |
| Paginação | offset | cursor |
| Erros | `{detail}` | RFC 9457 (`application/problem+json`) |

Migrar exige: provisionar service user, obter `org_id`, trocar as três constantes
de caminho e ajustar o parsing de erro. O adaptador está isolado em um único
módulo, então a mudança fica contida.

## Testes — 29 casos

| Grupo | Cobertura |
|---|---|
| Sem credencial | configurada=False; `httpx.Client` **nunca instanciado** |
| Payload | prompt obrigatório; `idempotent` booleano; `idempotent_id` **ausente**; `idempotent=false` omitido; title; tags truncadas em 50; endpoint v1; Bearer |
| Respostas | 200 com `session_id`; 200 sem; `session_id` vazio; não-string; HTTP 401; HTTP 422; JSON inválido; timeout; falha de rede |
| Segredo | chave nunca aparece no `detalhe` |
| Consulta | endpoint correto; encontrada com status; 404; sem `status` obrigatório |
| Isolamento | não importa domínio; descrição declara escopo; versão = v1 |

## Configuração

```bash
FLEXCURTAIL_DEVIN_API_KEY=...
```

Nunca versionada. `.env.example` lista a variável com valor vazio.

## Estado nesta execução

| Item | Estado |
|---|---|
| Implementação | **PASS** — 29 testes |
| Execução remota | **NOT TESTED** — sem `DEVIN_API_KEY` |

**Não há alegação de sessão criada.** O que existe é um adaptador conforme a
especificação OpenAPI oficial, com todos os caminhos de falha verificados.
