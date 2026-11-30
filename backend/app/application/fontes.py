"""Serviço de verificação e descoberta de fontes.

Orquestra os adaptadores e **persiste** o resultado: `source.estado`,
`source_check` (histórico) e `source_resource` (catálogo descoberto).

Substitui o estado hardcoded do seed. A CCEE deixa de ser "indisponível por
constante" e passa a ter o estado medido na última verificação.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.ccee_ckan import ClienteCceeCkan
from app.infrastructure.fontes_contrato import (
    EstadoFonte,
    RecursoDescoberto,
    ResultadoCheck,
)
from app.infrastructure.ons_mcp import ClienteOnsMcp
from app.persistence.schema import Source, SourceCheck, SourceResource

__all__ = [
    "verificar_fonte",
    "descobrir_recursos",
    "estado_das_fontes",
    "clientes_disponiveis",
]


def _cliente(fonte: str) -> Any:
    """Instancia o adaptador da fonte. `None` se não houver adaptador externo."""
    if fonte == "CCEE":
        return ClienteCceeCkan()
    if fonte == "ONS":
        return ClienteOnsMcp()
    return None


def clientes_disponiveis() -> list[str]:
    return ["CCEE", "ONS"]


def _persistir_check(session: Session, resultado: ResultadoCheck) -> None:
    """Grava o check no histórico e atualiza o estado da fonte."""
    session.add(
        SourceCheck(
            id=f"CHK-{uuid4().hex[:20]}",
            source_id=resultado.fonte,
            estado=resultado.estado.value,
            motivo=resultado.motivo,
            endpoint=resultado.endpoint,
            http_status=resultado.http_status,
            content_type=resultado.content_type,
            bytes_recebidos=resultado.bytes_recebidos,
            schema_hash=resultado.schema_hash,
            dados_ate=resultado.dados_ate,
            executado_em=datetime.now(UTC),
            duracao_ms=resultado.duracao_ms,
            detalhe=resultado.detalhe or None,
        )
    )

    fonte = session.get(Source, resultado.fonte)
    if fonte is None:
        return

    fonte.estado = resultado.estado.value
    fonte.estado_motivo = resultado.motivo
    fonte.verificado_em = datetime.now(UTC)
    fonte.endpoint_efetivo = resultado.endpoint
    if resultado.schema_hash:
        fonte.schema_hash = resultado.schema_hash
    if resultado.dados_ate:
        fonte.dados_ate = resultado.dados_ate
    # `disponivel` legado passa a refletir o estado medido.
    fonte.disponivel = resultado.operacional


def verificar_fonte(session: Session, fonte: str) -> ResultadoCheck:
    """Executa o health check e persiste. Não ingere dados."""
    cliente = _cliente(fonte)

    resultado: ResultadoCheck
    if cliente is None:
        resultado = ResultadoCheck(
            fonte=fonte,
            estado=EstadoFonte.UNAVAILABLE,
            motivo="fonte sem adaptador externo (gerador sintetico)",
        )
        _persistir_check(session, resultado)
        session.flush()
        return resultado

    try:
        resultado = cliente.verificar()
    finally:
        fechar = getattr(cliente, "fechar", None)
        if callable(fechar):
            fechar()

    _persistir_check(session, resultado)
    session.flush()
    return resultado


def descobrir_recursos(session: Session, fonte: str) -> list[RecursoDescoberto]:
    """Descobre o catálogo e persiste em `source_resource` (upsert por id).

    Um ano novo publicado pela fonte aparece aqui sem mudança de código.
    """
    cliente = _cliente(fonte)
    if cliente is None:
        return []

    try:
        descobertos = cliente.descobrir()
    finally:
        fechar = getattr(cliente, "fechar", None)
        if callable(fechar):
            fechar()

    agora = datetime.now(UTC)
    for rec in descobertos:
        chave_id = f"SRC-{uuid4().hex[:20]}"
        existente: SourceResource | None = None
        if rec.resource_id:
            existente = session.execute(
                select(SourceResource).where(
                    SourceResource.source_id == fonte,
                    SourceResource.resource_id == rec.resource_id,
                )
            ).scalar_one_or_none()
        else:
            existente = session.execute(
                select(SourceResource).where(
                    SourceResource.source_id == fonte,
                    SourceResource.dataset == rec.dataset,
                    SourceResource.resource_id.is_(None),
                )
            ).scalar_one_or_none()

        if existente is not None:
            existente.dataset = rec.dataset
            existente.nome = rec.nome
            existente.formato = rec.formato
            existente.url = rec.url
            existente.datastore_ativo = rec.datastore_ativo
            existente.licenca = rec.licenca
            existente.package_id = rec.package_id
            existente.metadados_modificados_em = rec.metadados_modificados_em
            existente.schema_hash = rec.schema_hash
            existente.descoberto_em = agora
            existente.detalhe = rec.detalhe or None
            continue

        session.add(
            SourceResource(
                id=chave_id,
                source_id=fonte,
                dataset=rec.dataset,
                resource_id=rec.resource_id,
                nome=rec.nome,
                formato=rec.formato,
                url=rec.url,
                datastore_ativo=rec.datastore_ativo,
                schema_hash=rec.schema_hash,
                licenca=rec.licenca,
                package_id=rec.package_id,
                metadados_modificados_em=rec.metadados_modificados_em,
                descoberto_em=agora,
                detalhe=rec.detalhe or None,
            )
        )

    session.flush()
    return list(descobertos)  # type: ignore[no-any-return]


def estado_das_fontes(session: Session) -> list[dict[str, Any]]:
    """Estado atual de cada fonte, com motivo verificável e histórico recente."""
    fontes = session.execute(select(Source).order_by(Source.id)).scalars().all()
    saida: list[dict[str, Any]] = []

    for f in fontes:
        ultimo = session.execute(
            select(SourceCheck)
            .where(SourceCheck.source_id == f.id)
            .order_by(SourceCheck.executado_em.desc())
            .limit(1)
        ).scalar_one_or_none()

        recursos = session.execute(
            select(SourceResource).where(SourceResource.source_id == f.id)
        ).scalars().all()

        saida.append(
            {
                "fonte": f.id,
                "nome": f.nome,
                "estado": f.estado,
                "motivo": f.estado_motivo,
                "disponivel": f.disponivel,
                "verificadoEm": f.verificado_em.isoformat() if f.verificado_em else None,
                "dadosAte": f.dados_ate.isoformat() if f.dados_ate else None,
                "endpoint": f.endpoint_efetivo,
                "versao": f.versao,
                "schemaHash": f.schema_hash,
                "ultimaColeta": (
                    f.ultima_coleta_em.isoformat() if f.ultima_coleta_em else None
                ),
                "recursosDescobertos": len(recursos),
                "ultimoCheck": (
                    {
                        "estado": ultimo.estado,
                        "motivo": ultimo.motivo,
                        "httpStatus": ultimo.http_status,
                        "executadoEm": ultimo.executado_em.isoformat(),
                        "duracaoMs": ultimo.duracao_ms,
                    }
                    if ultimo is not None
                    else None
                ),
            }
        )

    return saida
