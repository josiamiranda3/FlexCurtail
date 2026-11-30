"""Adaptador Devin — API v3 (Service User, escopo de organização).

## Migração de v1 para v3 — motivo

A credencial provisionada tem prefixo `cog_`, que a documentação oficial define
como **credencial de Service User** (`securitySchemes.bearerAuth.description`:
"Service User credential (prefix: cog_)"). Ela autentica apenas em
`/v3/organizations/{org_id}/*`.

A validação real de 28/11 contra `/v1/sessions` devolveu **HTTP 403
Unauthorized**: a credencial foi reconhecida como credencial, mas sem permissão
para aquela rota legada. Não era erro de chave nem de URL — era versão errada.

## Contrato v3 (verificado em `docs.devin.ai/v3-openapi.yaml`)

    POST /v3/organizations/{org_id}/sessions
        Body: SessionCreateRequest
            prompt  string  OBRIGATÓRIO
            (demais campos opcionais; ver _montar_payload)
        Response 200: SessionResponse
            session_id   string   obrigatório
            url          string   obrigatório
            status       enum     obrigatório   (new|claimed|running|exit|error|suspended|resuming)
            org_id       string|null  obrigatório
            created_at   integer  obrigatório   (Unix segundos)
            updated_at   integer  obrigatório   (Unix segundos)
            acus_consumed number  obrigatório
            tags         string[]  obrigatório
            pull_requests SessionPullRequest[]  obrigatório

    GET /v3/organizations/{org_id}/sessions/{session_id}
        Response 200: SessionResponse (mesma forma)

    Erro: ProblemDetail (RFC 9457)
        title (obrigatório), status (obrigatório), detail, error_code,
        instance, type, errors[]

## Diferenças que quebrariam um parser copiado de v1

| Campo | v1 | v3 |
|---|---|---|
| `idempotent` no request | existia (bool) | **não existe** |
| `is_new_session` na resposta | existia (bool) | **não existe** |
| `status` na resposta de criação | ausente | **obrigatório** |
| `created_at` / `updated_at` | ausência/ISO | **inteiro Unix** |
| `status_enum` | existia | **não existe** (agora é `status` + `status_detail`) |

Manter o parser antigo produziria `sessao_id` correto mas `estado` sempre
`None` e `nova` sempre `None` — silenciosamente degradado, sem erro visível.

## Permissão necessária — CORREÇÃO da premissa do pedido

A especificação da tarefa afirmava que a criação exige `ManageOrgSessions`.
**A documentação oficial diz outra coisa** (`/api-reference/v3/overview`):

| Permissão | O que controla |
|---|---|
| **`UseDevinSessions`** (`org.devins.use`) | **Criar sessões**; listar/obter knowledge, pastas e playbooks |
| `ManageOrgSessions` | Enviar mensagens, terminar, arquivar sessões |

A própria página do endpoint confirma: *"Requires a service user or personal
access token with the `UseDevinSessions` (`org.devins.use`) permission at the
organization level."*

Portanto `ManageOrgSessions` **não é** a permissão de criação. Se o Service User
tem apenas `org_admin` e `org_admin` não inclui `UseDevinSessions`, a criação
falhará com 403 mesmo com endpoint e versão corretos.

**Não afirmo que `org_admin` possui `UseDevinSessions`.** Não há evidência
disponível no código ou na documentação consultada. Isso é pendência de
validação real.

Enquadramento: Devin é plataforma de engenharia autônoma. Não participa da
reconciliação, do cálculo nem da auditoria. Nenhuma funcionalidade do produto
depende dela.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import get_settings

__all__ = [
    "DESCRICAO_INTEGRACAO",
    "VERSAO_API",
    "PERMISSAO_CRIACAO",
    "ResultadoDevin",
    "EstadoSessaoDevin",
    "criar_sessao",
    "consultar_sessao",
    "devin_configurado",
]

#: Versão da API. v3 é a que aceita credencial de Service User (`cog_`).
VERSAO_API = "v3"

DEVIN_BASE = "https://api.devin.ai"

#: Permissão documentada para CRIAR sessão (não é `ManageOrgSessions`).
PERMISSAO_CRIACAO = "UseDevinSessions"

DESCRICAO_INTEGRACAO = (
    "Apoio de engenharia: cria sessoes autonomas para investigar mudancas de "
    "esquema e falhas de ingestao. Nao participa da reconciliacao."
)

#: Status que indicam sessão encerrada (contrato `SessionResponse.status`).
STATUS_TERMINAIS = frozenset({"exit", "error"})

#: Códigos HTTP que o contrato v3 documenta para criação de sessão.
#: Mapeados explicitamente: cada um significa uma coisa diferente.
_CODIGOS_DOCUMENTADOS = {200, 401, 403, 404, 409, 410, 422, 429}


def devin_configurado() -> bool:
    """A integração tem chave **e** organização?

    Sem `org_id` a URL v3 não pode ser montada. Exigir os dois evita uma
    requisição que falharia com 404 por path malformado.
    """
    s = get_settings()
    return s.devin_configurado and bool(s.devin_org_id.strip())


def _limpar_segredo(texto: str, segredo: str) -> str:
    """Remove a credencial de qualquer texto antes de devolver ou logar."""
    if segredo and segredo in texto:
        return texto.replace(segredo, "[REDACTED]")
    return texto


def _cabecalhos(chave: str) -> dict[str, str]:
    """Cabeçalhos de autenticação. `Bearer` conforme o contrato v3."""
    return {
        "Authorization": f"Bearer {chave}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _url_sessoes(org_id: str) -> str:
    """URL de criação/listagem no escopo da organização."""
    return f"{DEVIN_BASE}/{VERSAO_API}/organizations/{org_id}/sessions"


def _url_sessao(org_id: str, sessao_id: str) -> str:
    """URL de uma sessão específica."""
    return f"{_url_sessoes(org_id)}/{sessao_id}"


def _montar_payload(
    *,
    prompt: str,
    titulo: str | None,
    tags: list[str] | None,
    max_acu_limit: int | None,
) -> dict[str, Any]:
    """Monta `SessionCreateRequest` com apenas campos documentados.

    Só `prompt` é obrigatório. Os demais entram quando informados.

    ## Campos deliberadamente NUNCA enviados

    - `create_as_user_id` — impersonação de usuário. A sessão deve nascer sob a
      identidade do Service User. Enviá-lo exigiria `ImpersonateOrgSessions`,
      que não temos nem queremos.
    - `repos` — repositório. Não há GitHub conectado e a integração é conceitual.
    - `playbook_id`, `secret_ids`, `session_secrets`, `security_profile` —
      exigiriam recursos provisionados que não existem no projeto.
    - `idempotent` — **não existe no contrato v3** (era campo de v1). Enviá-lo
      seria campo não documentado, o mesmo erro que a v1 tinha com
      `idempotent_id`.

    `resumable` fica no default (`true`): não há motivo para sessão descartável
    neste caso de uso.
    """
    payload: dict[str, Any] = {"prompt": prompt}

    if titulo:
        payload["title"] = titulo
    if tags:
        payload["tags"] = list(tags)
    if max_acu_limit is not None:
        # Teto de custo explícito. Sem ele, uma sessão pode consumir ACUs sem
        # limite — e ACU é dinheiro.
        payload["max_acu_limit"] = int(max_acu_limit)
    return payload


def _extrair_problema(corpo: Any) -> str:
    """Extrai mensagem útil de um `ProblemDetail` (RFC 9457).

    Preserva `detail`, `title` e `error_code` quando existem: são exatamente os
    campos que diagnosticam 403 de permissão e 422 de validação.
    """
    if not isinstance(corpo, dict):
        return ""
    partes: list[str] = []
    detalhe = corpo.get("detail")
    if isinstance(detalhe, str) and detalhe.strip():
        partes.append(detalhe.strip())
    titulo = corpo.get("title")
    if isinstance(titulo, str) and titulo.strip() and titulo.strip() != detalhe:
        partes.append(titulo.strip())
    codigo = corpo.get("error_code")
    if isinstance(codigo, str) and codigo.strip():
        partes.append(f"error_code={codigo.strip()}")
    return " | ".join(partes)


@dataclass(frozen=True)
class ResultadoDevin:
    """Resultado de uma tentativa de criação de sessão."""

    configurada: bool
    criada: bool
    detalhe: str
    sessao_id: str | None = None
    url: str | None = None
    estado: str | None = None
    #: v3 não devolve `is_new_session`. Mantido por compatibilidade de contrato
    #: interno, sempre `None` — não inventamos o dado.
    nova: bool | None = None
    http_status: int | None = None


@dataclass(frozen=True)
class EstadoSessaoDevin:
    """Estado de uma sessão existente."""

    configurada: bool
    encontrada: bool
    detalhe: str
    sessao_id: str
    estado: str | None = None
    #: `status_detail` do contrato v3 (working, finished, waiting_for_user...).
    estado_enum: str | None = None
    atualizado_em: datetime | None = None
    http_status: int | None = None


def criar_sessao(
    *,
    prompt: str,
    titulo: str | None = None,
    tags: list[str] | None = None,
    max_acu_limit: int | None = None,
    timeout: float = 30.0,
) -> ResultadoDevin:
    """Cria uma sessão via `POST /v3/organizations/{org_id}/sessions`.

    **Uma única tentativa.** Não há loop de retry: 429 e 5xx devolvem resultado
    com o código, e cabe ao chamador decidir. Retentar automaticamente em 429
    pioraria o limite; em 5xx, criaria sessões duplicadas.

    Sem credencial ou sem `org_id`, devolve `configurada=False` **sem tocar a
    rede**.
    """
    s = get_settings()

    if not s.devin_configurado:
        return ResultadoDevin(
            configurada=False,
            criada=False,
            detalhe="FLEXCURTAIL_DEVIN_API_KEY ausente: nenhuma sessao criada.",
        )

    if not s.devin_org_id.strip():
        return ResultadoDevin(
            configurada=False,
            criada=False,
            detalhe=(
                "FLEXCURTAIL_DEVIN_ORG_ID ausente: a API v3 exige o escopo de "
                "organizacao na URL. Nenhuma sessao criada."
            ),
        )

    if not prompt.strip():
        return ResultadoDevin(
            configurada=True,
            criada=False,
            detalhe="prompt vazio: a API exige uma instrucao.",
        )

    chave = s.devin_api_key
    assert chave is not None  # garantido por devin_configurado
    segredo = chave.get_secret_value()
    org_id = s.devin_org_id.strip()
    payload = _montar_payload(
        prompt=prompt,
        titulo=titulo,
        tags=tags,
        max_acu_limit=max_acu_limit,
    )

    try:
        with httpx.Client(timeout=timeout) as cliente:
            resposta = cliente.post(
                _url_sessoes(org_id),
                headers=_cabecalhos(segredo),
                json=payload,
            )
    except httpx.TimeoutException:
        return ResultadoDevin(
            configurada=True,
            criada=False,
            detalhe=(
                f"timeout apos {timeout}s: a sessao PODE ter sido criada. "
                "Consulte a lista de sessoes antes de repetir."
            ),
        )
    except httpx.RequestError as exc:
        return ResultadoDevin(
            configurada=True,
            criada=False,
            detalhe=_limpar_segredo(f"falha de rede: {exc}", segredo),
        )

    status = int(resposta.status_code)

    # ---- Sucesso: 200 no contrato v3 (não 201)
    if status == 200:
        return _interpretar_criacao(resposta, segredo, status)

    # ---- Erros: mensagem específica por código, nunca genérica
    corpo: Any
    try:
        corpo = resposta.json()
    except ValueError:
        corpo = None

    detalhe = _limpar_segredo(_extrair_problema(corpo), segredo)
    if not detalhe:
        detalhe = _limpar_segredo((resposta.text or "")[:300], segredo)

    explicacao = _explicar_status(status)
    return ResultadoDevin(
        configurada=True,
        criada=False,
        detalhe=(
            f"Devin respondeu {status}: {explicacao}"
            + (f" | {detalhe}" if detalhe else "")
        ),
        http_status=status,
    )


def _explicar_status(status: int) -> str:
    """Traduz o código para a ação que ele implica."""
    return {
        400: "requisicao malformada",
        401: "credencial invalida ou ausente",
        403: (
            f"sem permissao. A criacao exige '{PERMISSAO_CRIACAO}' "
            "(org.devins.use) no escopo da organizacao"
        ),
        404: "organizacao ou endpoint nao encontrado",
        409: "conflito de estado",
        410: "recurso removido",
        422: "validacao de campo falhou",
        429: "limite de requisicoes excedido (sem retry automatico)",
    }.get(status, "falha do provedor" if status >= 500 else "erro nao documentado")


def _interpretar_criacao(
    resposta: httpx.Response, segredo: str, status: int
) -> ResultadoDevin:
    """Valida a resposta de criação contra `SessionResponse`."""
    try:
        dados = resposta.json()
    except ValueError:
        return ResultadoDevin(
            configurada=True,
            criada=False,
            detalhe="resposta nao e JSON valido: criacao nao confirmada.",
            http_status=status,
        )

    if not isinstance(dados, dict):
        return ResultadoDevin(
            configurada=True,
            criada=False,
            detalhe="resposta com formato inesperado: criacao nao confirmada.",
            http_status=status,
        )

    # `session_id` é obrigatório: sem ele não há criação válida, mesmo com 200.
    sessao_id = dados.get("session_id")
    if not isinstance(sessao_id, str) or not sessao_id.strip():
        return ResultadoDevin(
            configurada=True,
            criada=False,
            detalhe="resposta sem session_id valido: sessao NAO confirmada.",
            http_status=status,
        )

    # `url` também é obrigatório no contrato. Sem ela não há como abrir a sessão.
    url = dados.get("url")
    # `status` é obrigatório em v3 (ausente em v1).
    estado = dados.get("status")

    return ResultadoDevin(
        configurada=True,
        criada=True,
        detalhe="sessao criada.",
        sessao_id=sessao_id.strip(),
        url=url if isinstance(url, str) else None,
        estado=estado if isinstance(estado, str) else None,
        nova=None,  # v3 nao devolve is_new_session
        http_status=status,
    )


def _timestamp(bruto: Any) -> datetime | None:
    """Converte `created_at`/`updated_at` de v3 (Unix segundos) em datetime."""
    if isinstance(bruto, bool):
        return None
    if isinstance(bruto, (int, float)) and bruto > 0:
        try:
            return datetime.fromtimestamp(float(bruto), tz=UTC)
        except (ValueError, OSError, OverflowError):
            return None
    # Compatibilidade defensiva: se algum dia vier ISO, aceitamos.
    if isinstance(bruto, str):
        try:
            return datetime.fromisoformat(bruto.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def consultar_sessao(sessao_id: str, *, timeout: float = 30.0) -> EstadoSessaoDevin:
    """Consulta o estado via `GET /v3/organizations/{org_id}/sessions/{id}`."""
    s = get_settings()

    if not devin_configurado():
        faltando = (
            "FLEXCURTAIL_DEVIN_API_KEY"
            if not s.devin_configurado
            else "FLEXCURTAIL_DEVIN_ORG_ID"
        )
        return EstadoSessaoDevin(
            configurada=False,
            encontrada=False,
            detalhe=f"{faltando} ausente: nenhuma consulta realizada.",
            sessao_id=sessao_id,
        )

    if not sessao_id.strip():
        return EstadoSessaoDevin(
            configurada=True,
            encontrada=False,
            detalhe="session_id vazio.",
            sessao_id=sessao_id,
        )

    chave = s.devin_api_key
    assert chave is not None
    segredo = chave.get_secret_value()
    org_id = s.devin_org_id.strip()

    try:
        with httpx.Client(timeout=timeout) as cliente:
            resposta = cliente.get(
                _url_sessao(org_id, sessao_id.strip()),
                headers=_cabecalhos(segredo),
            )
    except httpx.TimeoutException:
        return EstadoSessaoDevin(
            configurada=True,
            encontrada=False,
            detalhe=f"timeout apos {timeout}s.",
            sessao_id=sessao_id,
        )
    except httpx.RequestError as exc:
        return EstadoSessaoDevin(
            configurada=True,
            encontrada=False,
            detalhe=_limpar_segredo(f"falha de rede: {exc}", segredo),
            sessao_id=sessao_id,
        )

    status = int(resposta.status_code)

    if status == 404:
        return EstadoSessaoDevin(
            configurada=True,
            encontrada=False,
            detalhe="sessao inexistente.",
            sessao_id=sessao_id,
            http_status=status,
        )

    if status >= 400:
        corpo: Any
        try:
            corpo = resposta.json()
        except ValueError:
            corpo = None
        detalhe = _limpar_segredo(_extrair_problema(corpo), segredo)
        return EstadoSessaoDevin(
            configurada=True,
            encontrada=False,
            detalhe=(
                f"Devin respondeu {status}: {_explicar_status(status)}"
                + (f" | {detalhe}" if detalhe else "")
            ),
            sessao_id=sessao_id,
            http_status=status,
        )

    try:
        dados = resposta.json()
    except ValueError:
        return EstadoSessaoDevin(
            configurada=True,
            encontrada=False,
            detalhe="resposta nao e JSON valido.",
            sessao_id=sessao_id,
            http_status=status,
        )

    if not isinstance(dados, dict):
        return EstadoSessaoDevin(
            configurada=True,
            encontrada=False,
            detalhe="resposta com formato inesperado.",
            sessao_id=sessao_id,
            http_status=status,
        )

    estado = dados.get("status")
    if not isinstance(estado, str):
        return EstadoSessaoDevin(
            configurada=True,
            encontrada=False,
            detalhe="resposta sem campo `status` obrigatorio.",
            sessao_id=sessao_id,
            http_status=status,
        )

    detalhe_status = dados.get("status_detail")
    return EstadoSessaoDevin(
        configurada=True,
        encontrada=True,
        detalhe="sessao encontrada.",
        sessao_id=sessao_id,
        estado=estado,
        estado_enum=(
            detalhe_status if isinstance(detalhe_status, str) else None
        ),
        atualizado_em=_timestamp(dados.get("updated_at")) or datetime.now(UTC),
        http_status=status,
    )
