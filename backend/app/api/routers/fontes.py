"""Endpoints de fontes: estado dinâmico, verificação e descoberta.

Nenhuma ingestão é disparada aqui: verificação é leve (sem baixar volume) e
descoberta só lê catálogo. Ingestão fica na CLI, por decisão explícita.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import Sessao, UsuarioAtual, requer_papel
from app.application.fontes import (
    descobrir_recursos,
    estado_das_fontes,
    verificar_fonte,
)
from app.domain.enums import Role

router = APIRouter(tags=["fontes"])

__all__ = ["router"]


@router.get("/sources/integrations", summary="Status individual das integracoes")
def status_integracoes_endpoint(_: UsuarioAtual) -> dict[str, Any]:
    """Status de cada integracao, separado e transparente.

    Nucleo (ONS, CCEE) e extras (Resend, Firecrawl, Devin) sao reportados
    individualmente: ausencia de credencial de um extra nao e falha do nucleo.
    """
    from app.application.status_integracoes import resumo, status_integracoes

    itens = status_integracoes()
    return {
        "integracoes": [
            {
                "id": i.id,
                "nome": i.nome,
                "finalidade": i.finalidade,
                "requerCredencial": i.requer_credencial,
                "configurada": i.configurada,
                "estado": i.estado,
                "motivo": i.motivo,
                "criticaParaNucleo": i.critica_para_nucleo,
                "detalhe": i.detalhe,
            }
            for i in itens
        ],
        "resumo": resumo(itens),
    }


@router.get("/sources/health", summary="Estado dinamico de cada fonte")
def saude_fontes(session: Sessao, _: UsuarioAtual) -> list[dict[str, Any]]:
    """Estado medido, com motivo verificavel e data da ultima checagem.

    Substitui a leitura de um booleano fixo no seed.
    """
    return estado_das_fontes(session)


@router.post(
    "/sources/check",
    summary="Executa verificacao de conectividade",
    dependencies=[Depends(requer_papel(Role.ANALYST))],
)
def executar_check(
    session: Sessao, _: UsuarioAtual, fonte: str | None = None
) -> list[dict[str, Any]]:
    """Health check leve. Não ingere dados.

    Ação mutável (grava `source_check`), por isso exige ANALYST.
    """
    alvos = [fonte] if fonte else ["CCEE", "ONS"]
    saida: list[dict[str, Any]] = []

    for alvo in alvos:
        r = verificar_fonte(session, alvo)
        saida.append(
            {
                "fonte": r.fonte,
                "estado": r.estado.value,
                "motivo": r.motivo,
                "endpoint": r.endpoint,
                "httpStatus": r.http_status,
                "duracaoMs": r.duracao_ms,
                "operacional": r.operacional,
                "detalhe": r.detalhe,
            }
        )
    session.commit()
    return saida


@router.post(
    "/sources/discover",
    summary="Descobre catalogos por API",
    dependencies=[Depends(requer_papel(Role.ANALYST))],
)
def executar_descoberta(
    session: Sessao, _: UsuarioAtual, fonte: str | None = None
) -> list[dict[str, Any]]:
    """Descobre resources por API e persiste em `source_resource`."""
    alvos = [fonte] if fonte else ["CCEE", "ONS"]
    saida: list[dict[str, Any]] = []

    for alvo in alvos:
        try:
            recs = descobrir_recursos(session, alvo)
            saida.append(
                {
                    "fonte": alvo,
                    "total": len(recs),
                    "recursos": [
                        {
                            "dataset": r.dataset,
                            "nome": r.nome,
                            "resourceId": r.resource_id,
                            "formato": r.formato,
                            "datastoreAtivo": r.datastore_ativo,
                            "url": r.url,
                        }
                        for r in recs
                    ],
                }
            )
        except Exception as exc:  # noqa: BLE001
            saida.append(
                {
                    "fonte": alvo,
                    "total": 0,
                    "erro": f"{type(exc).__name__}: {exc}",
                }
            )
    session.commit()
    return saida


@router.get("/sources/{fonte}/resources", summary="Recursos descobertos")
def listar_recursos(
    fonte: str, session: Sessao, _: UsuarioAtual
) -> list[dict[str, Any]]:
    """Recursos já descobertos, sem tocar a rede."""
    from sqlalchemy import select

    from app.persistence.schema import SourceResource

    linhas = session.execute(
        select(SourceResource)
        .where(SourceResource.source_id == fonte)
        .order_by(SourceResource.dataset, SourceResource.nome)
    ).scalars().all()

    return [
        {
            "dataset": r.dataset,
            "nome": r.nome,
            "resourceId": r.resource_id,
            "formato": r.formato,
            "datastoreAtivo": r.datastore_ativo,
            "url": r.url,
            "licenca": r.licenca,
            "descobertoEm": r.descoberto_em.isoformat(),
        }
        for r in linhas
    ]
