"""Aplicação FastAPI do FlexCurtail.

Orquestra middlewares (correlation id, CORS, rate limit), handlers de erro e o
registro dos routers. Nenhuma regra de negócio aqui.
"""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routers import config, copilot, dados, fontes, operacao, relatorios, webhooks
from app.core.config import get_settings
from app.core.db import verificar_conexao
from app.core.errors import (
    ErroApp,
    envelope,
    handler_erro_app,
    handler_generico,
)
from app.core.logging import (
    CORRELATION_HEADER,
    configurar_logging,
    novo_correlation_id,
)

#: Janela simples de rate limit por IP (em memória; suficiente para 1 instância).
_JANELA: dict[str, list[float]] = {}
_log = logging.getLogger(__name__)


def _validar_configuracao_de_producao() -> None:
    """Recusa iniciar em producao com configuracao insegura.

    ## Por que falhar no startup

    Uma SECRET_KEY previsivel permite forjar sessao de ADMIN; SameSite=None
    sem Secure faz o navegador descartar o cookie. Nos dois casos o servico
    subiria parecendo saudavel e a falha seria silenciosa.

    **Falhar antes de aceitar a primeira requisicao e mais seguro que servir
    com autenticacao quebrada.**

    Fora de producao nao faz nada.
    """
    s = get_settings()
    problemas = s.validar_producao()
    if not problemas:
        return

    linhas = ["", "=" * 70, "  CONFIGURACAO DE PRODUCAO INSEGURA — NAO INICIANDO", "=" * 70]
    linhas.extend(f"  - {p}" for p in problemas)
    linhas.extend(
        [
            "",
            "  Defina as variaveis no painel do provedor e reinicie.",
            "  Nenhum dado foi alterado. O servico nao aceitou requisicoes.",
            "=" * 70,
            "",
        ]
    )
    mensagem = "\n".join(linhas)
    _log.error(mensagem)
    print(mensagem, file=sys.stderr)
    raise RuntimeError(
        "Configuracao de producao invalida: " + "; ".join(problemas)
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configurar_logging()
    _validar_configuracao_de_producao()
    yield


def criar_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="FlexCurtail Reconciliation API",
        version="0.4.0",
        description=(
            "Reconciliacao rastreavel entre eventos de restricao de geracao e "
            "precos de referencia. Valores de referencia nao representam prejuizo, "
            "ressarcimento ou elegibilidade regulatoria."
        ),
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=[CORRELATION_HEADER],
    )

    @app.middleware("http")
    async def correlacao_e_limite(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        cid = request.headers.get(CORRELATION_HEADER) or novo_correlation_id()
        request.state.correlation_id = cid
        inicio = time.monotonic()

        # Rate limit por IP (janela deslizante de 60s).
        if request.url.path.startswith("/api/"):
            ip = request.client.host if request.client else "desconhecido"
            agora = time.monotonic()
            marcas = [t for t in _JANELA.get(ip, []) if agora - t < 60]
            if len(marcas) >= s.rate_limit_por_minuto:
                _JANELA[ip] = marcas
                return JSONResponse(
                    status_code=429,
                    content=envelope(
                        "RATE_LIMITED",
                        "Limite de requisicoes excedido.",
                        correlation_id=cid,
                    ),
                    headers={CORRELATION_HEADER: cid},
                )
            marcas.append(agora)
            _JANELA[ip] = marcas

        resposta = await call_next(request)
        resposta.headers[CORRELATION_HEADER] = cid
        resposta.headers["X-Response-Time-Ms"] = str(
            int((time.monotonic() - inicio) * 1000)
        )
        return resposta

    app.add_exception_handler(ErroApp, handler_erro_app)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, handler_generico)  # type: ignore[arg-type]

    @app.get("/health", tags=["infra"], summary="Liveness")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": "0.4.0"}

    @app.get("/health/ready", tags=["infra"], summary="Readiness (banco)")
    def ready() -> JSONResponse:
        banco_ok = verificar_conexao()
        return JSONResponse(
            status_code=200 if banco_ok else 503,
            content={"status": "ready" if banco_ok else "degraded", "banco": banco_ok},
        )

    app.include_router(dados.router, prefix=s.api_prefix)
    app.include_router(config.router, prefix=s.api_prefix)
    app.include_router(fontes.router, prefix=s.api_prefix)
    app.include_router(operacao.router, prefix=s.api_prefix)
    app.include_router(copilot.router, prefix=s.api_prefix)
    app.include_router(relatorios.router, prefix=s.api_prefix)
    # Webhooks ficam FORA do prefixo versionado: a URL e configurada no painel
    # do provedor e nao deve mudar quando a versao da API mudar.
    app.include_router(webhooks.router)
    return app


app = criar_app()
