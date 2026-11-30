"""Erros da aplicação e envelope único de resposta.

Cada erro da API tem a mesma forma, com `code`, `message`, `details`,
`correlationId` e `timestamp`. Isso permite ao frontend tratar erro por código,
não por texto.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse


class ErroApp(Exception):
    """Erro de aplicação com código estável e status HTTP."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = 400,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or []


class NaoEncontrado(ErroApp):
    def __init__(self, recurso: str, identificador: str) -> None:
        super().__init__(
            "NOT_FOUND",
            f"{recurso} nao encontrado: {identificador}",
            status=404,
        )


class NaoAutenticado(ErroApp):
    def __init__(self, mensagem: str = "Sessao ausente ou expirada.") -> None:
        super().__init__("UNAUTHENTICATED", mensagem, status=401)


class SemPermissao(ErroApp):
    def __init__(self, papel_necessario: str) -> None:
        super().__init__(
            "INSUFFICIENT_ROLE",
            f"Permissao insuficiente. Requer papel {papel_necessario}.",
            status=403,
        )


class Conflito(ErroApp):
    def __init__(self, mensagem: str, *, code: str = "CONFLICT") -> None:
        super().__init__(code, mensagem, status=409)


class NaoProcessavel(ErroApp):
    def __init__(self, mensagem: str, *, code: str = "UNPROCESSABLE") -> None:
        super().__init__(code, mensagem, status=422)


class FonteIndisponivel(ErroApp):
    def __init__(self, fonte: str, motivo: str) -> None:
        super().__init__(
            "SOURCE_NOT_VALIDATED" if fonte == "CCEE" else "UPSTREAM_UNAVAILABLE",
            f"Fonte {fonte} indisponivel: {motivo}",
            status=503 if fonte == "CCEE" else 502,
        )


class LimiteExcedido(ErroApp):
    def __init__(self) -> None:
        super().__init__(
            "RATE_LIMITED", "Limite de requisicoes excedido. Tente novamente.", status=429
        )


def envelope(
    code: str,
    message: str,
    *,
    correlation_id: str | None = None,
    details: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "correlationId": correlation_id or str(uuid4()),
            "timestamp": datetime.now(UTC).isoformat(),
        }
    }


async def handler_erro_app(request: Request, exc: ErroApp) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content=envelope(
            exc.code,
            exc.message,
            correlation_id=getattr(request.state, "correlation_id", None),
            details=exc.details,
        ),
    )


async def handler_generico(request: Request, exc: Exception) -> JSONResponse:
    """Rede de segurança: nunca devolve stack trace ao cliente."""
    return JSONResponse(
        status_code=500,
        content=envelope(
            "INTERNAL_ERROR",
            "Erro interno. Informe o codigo de correlacao.",
            correlation_id=getattr(request.state, "correlation_id", None),
        ),
    )
