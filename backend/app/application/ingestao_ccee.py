"""Serviço de ingestão PLD da CCEE — reutiliza o pipeline existente.

Por que não duplicar o pipeline: `application/ingestao.py` já faz preservação de
artefato, hash, diagnóstico, idempotência por hash e upsert. Este módulo
**adiciona** apenas o que é específico do PLD: qual resource consultar, como
normalizar o preço e como gravar em `PriceObservation` com `tipo_preco='PLD'`.

Regra preservada: **CMO não é PLD**. `source_id='CCEE'` + `tipo_preco='PLD'`
nunca se mistura com `source_id='ONS'` + `tipo_preco='CMO'`. A chave natural
`(source_id, subsistema_codigo, tipo_preco, inicio)` garante coexistência sem
colisão.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import medir_transacao
from app.infrastructure.ccee_ckan import (
    ClienteCceeCkan,
    PldHorario,
    parse_pld_csv,
    parse_registros_pld,
)
from app.persistence.schema import (
    Ingestion,
    PriceObservation,
    RawArtifact,
    Source,
    SourceResource,
    ValidationDiagnostic,
)

__all__ = ["ingerir_pld", "ResultadoIngestaoPld"]

FONTE_CCEE = "CCEE"
TIPO_PRECO = "PLD"
UNIDADE = "BRL/MWh"


@dataclass(frozen=True)
class ResultadoIngestaoPld:
    """Resumo auditável de uma ingestão PLD."""

    ingestion_id: str
    dataset: str
    resource_id: str
    resource_nome: str | None
    caminho: str  # "datastore" | "csv"
    estado: str
    registros_lidos: int
    registros_validos: int
    registros_rejeitados: int
    registros_inseridos: int
    registros_atualizados: int
    periodo_inicio: datetime | None
    periodo_fim: datetime | None
    preco_min: Decimal | None
    preco_max: Decimal | None
    submercados: list[str]
    hash_artefato: str
    url_origem: str
    diagnosticos: list[dict[str, Any]]


def _fonte(session: Session) -> Source:
    fonte = session.get(Source, FONTE_CCEE)
    if fonte is None:
        raise RuntimeError(
            "fonte CCEE ausente: aplique a migration 0009_seed_reference_data"
        )
    return fonte


def _registrar_ingestao(
    session: Session, *, dataset: str, origem: str, modo: str
) -> Ingestion:
    ingestao = Ingestion(
        id=f"ING-{uuid4().hex[:16]}",
        source_id=FONTE_CCEE,
        dataset=dataset,
        modo=modo,
        estado="RUNNING",
        iniciado_em=datetime.now(UTC),
    )
    session.add(ingestao)
    session.flush()
    _ = origem
    return ingestao


def _preservar_artefato(
    session: Session,
    ingestao: Ingestion,
    *,
    nome: str,
    url: str,
    conteudo: bytes,
    content_type: str | None,
) -> tuple[RawArtifact, str]:
    """Guarda o artefato bruto com SHA-256. Devolve (registro, hash)."""
    digest = hashlib.sha256(conteudo).hexdigest()

    # raw_artifact tem UNIQUE(hash_sha256): o mesmo conteudo e o mesmo artefato.
    # Reingestao reutiliza a linha existente em vez de criar uma segunda — que
    # violaria a constraint. E o comportamento idempotente correto.
    existente = session.execute(
        select(RawArtifact).where(RawArtifact.hash_sha256 == digest)
    ).scalar_one_or_none()
    if existente is not None:
        existente.ingestion_id = ingestao.id
        session.flush()
        return existente, digest

    registro = RawArtifact(
        id=f"ART-{uuid4().hex[:16]}",
        ingestion_id=ingestao.id,
        nome_arquivo=nome,
        url_origem=url,
        tamanho_bytes=len(conteudo),
        hash_sha256=digest,
        content_type=content_type or "application/octet-stream",
        storage_key=f"ccee/{digest}/{nome}",
        coletado_em=datetime.now(UTC),
    )
    session.add(registro)
    session.flush()
    return registro, digest


def _diagnostico(
    session: Session,
    ingestao: Ingestion,
    *,
    codigo: str,
    mensagem: str,
    linha: int | None = None,
    campo: str | None = None,
    valor_bruto: str | None = None,
    severidade: str = "WARNING",
) -> None:
    session.add(
        ValidationDiagnostic(
            id=f"DIA-{uuid4().hex[:16]}",
            ingestion_id=ingestao.id,
            entidade="PRICE",
            linha=linha,
            campo=campo,
            codigo=codigo,
            severidade=severidade,
            mensagem=mensagem,
            valor_bruto=valor_bruto,
        )
    )


def _upsert_pld(
    session: Session, registros: list[PldHorario], *, ingestao_id: str, hash_art: str
) -> tuple[int, int]:
    """Upsert por chave natural. Devolve (inseridos, atualizados).

    Republicação atualiza `preco` e incrementa `versao_registro` — não apaga
    histórico de artefato.
    """
    inseridos = 0
    atualizados = 0

    for reg in registros:
        existente = session.execute(
            select(PriceObservation).where(
                PriceObservation.source_id == FONTE_CCEE,
                PriceObservation.subsistema_codigo == reg.submercado,
                PriceObservation.tipo_preco == TIPO_PRECO,
                PriceObservation.inicio == reg.dia,
            )
        ).scalar_one_or_none()

        if existente is not None:
            if existente.preco != reg.preco:
                existente.preco = reg.preco
                existente.valor_bruto = reg.valor_bruto
                existente.versao_registro = existente.versao_registro + 1
            existente.hash_artefato = hash_art
            existente.ingestion_id = ingestao_id
            atualizados += 1
            continue

        session.add(
            PriceObservation(
                id=f"PRC-{uuid4().hex[:20]}",
                source_id=FONTE_CCEE,
                submercado=reg.submercado,
                subsistema_codigo=reg.submercado,
                tipo_preco=TIPO_PRECO,
                inicio=reg.dia,
                fim=reg.fim,
                duracao_horas=Decimal("1"),
                preco=reg.preco,
                valor_bruto=reg.valor_bruto,
                unidade_preco=UNIDADE,
                origem="REAL",
                versao_registro=1,
                hash_artefato=hash_art,
                ingestion_id=ingestao_id,
                criado_em=datetime.now(UTC),
            )
        )
        inseridos += 1

    return inseridos, atualizados


def ingerir_pld(
    session: Session,
    *,
    ano: int | None = None,
    recurso: SourceResource | None = None,
    preferir_datastore: bool = True,
    limite: int | None = None,
) -> ResultadoIngestaoPld:
    """Ingere PLD horário de um ano.

    Args:
        ano: ano do resource (`pld_horario_<ano>`). Obrigatório se `recurso` for None.
        recurso: linha de `source_resource` já descoberta.
        preferir_datastore: usa `datastore_search` primeiro; cai para CSV.
        limite: corta o número de registros (apenas para amostragem/teste).
    """
    cliente = ClienteCceeCkan()
    try:
        if recurso is None:
            if ano is None:
                raise ValueError("informe `ano` ou `recurso`")
            descobertos = cliente.descobrir()
            alvo = next(
                (
                    r
                    for r in descobertos
                    if r.dataset == "pld_horario"
                    and f"_{ano}" in (r.nome or "")
                ),
                None,
            )
            if alvo is None:
                raise RuntimeError(
                    f"resource de PLD horario para {ano} nao encontrado na descoberta"
                )
            resource_id = alvo.resource_id
            resource_nome = alvo.nome
            url = alvo.url
            datastore = alvo.datastore_ativo
            dataset = alvo.dataset
        else:
            resource_id = recurso.resource_id
            resource_nome = recurso.nome
            url = recurso.url
            datastore = recurso.datastore_ativo
            dataset = recurso.dataset

        if not resource_id:
            raise RuntimeError("resource_id ausente: nao e possivel consultar")

        ingestao = _registrar_ingestao(
            session,
            dataset=dataset,
            origem=url or "",
            # `modo` aceita apenas IDEMPOTENT/REPROCESS/FORCE (constraint da 0001).
            # O caminho (datastore vs csv) vai no relatorio, nao no modo.
            modo="IDEMPOTENT",
        )

        caminho = "datastore"
        conteudo = b""
        content_type: str | None = None
        diagnosticos: list[dict[str, Any]] = []

        # --- Caminho 1: Datastore ---
        registros_brutos: list[dict[str, Any]] = []
        if datastore and preferir_datastore:
            try:
                registros_brutos = cliente.datastore_tudo(
                    resource_id, limite_pagina=1000, max_paginas=200
                )
                # Serializa como artefato derivado (o Datastore nao entrega bytes).
                conteudo = json.dumps(
                    registros_brutos, ensure_ascii=False, default=str
                ).encode("utf-8")
                content_type = "application/json"
            except Exception as exc:  # noqa: BLE001
                diagnosticos.append(
                    {
                        "codigo": "DATASTORE_INDISPONIVEL",
                        "mensagem": f"{type(exc).__name__}: {exc}. Tentando CSV.",
                    }
                )
                registros_brutos = []
                caminho = "csv"

        # --- Caminho 2: fallback CSV ---
        meta: dict[str, Any] = {}
        if not registros_brutos:
            if not url:
                ingestao.estado = "FAILED"
                ingestao.mensagem = "sem datastore e sem url de resource"
                ingestao.concluido_em = datetime.now(UTC)
                session.flush()
                raise RuntimeError(ingestao.mensagem)
            caminho = "csv"
            texto, meta = cliente.baixar_csv(url)
            conteudo = texto.encode("utf-8")
            content_type = meta.get("content_type")
            normalizados, diag = parse_pld_csv(
                texto, delimitador=meta.get("delimitador", ";")
            )
        else:
            normalizados, diag = parse_registros_pld(registros_brutos)

        diagnosticos.extend(diag)

        if limite is not None:
            normalizados = normalizados[:limite]

        # --- Preservação do artefato ---
        nome_artefato = (
            f"{resource_nome or resource_id}.{'json' if caminho == 'datastore' else 'csv'}"
        )
        _, hash_art = _preservar_artefato(
            session,
            ingestao,
            nome=nome_artefato,
            url=url or f"ckan://{resource_id}",
            conteudo=conteudo,
            content_type=content_type,
        )

        # --- Upsert ---
        with medir_transacao(f"ccee-upsert-{ano or resource_id[:8]}"):
            inseridos, atualizados = _upsert_pld(
                session, normalizados, ingestao_id=ingestao.id, hash_art=hash_art
            )

        # --- Diagnósticos ---
        for d in diagnosticos:
            _diagnostico(
                session,
                ingestao,
                codigo=str(d.get("codigo", "DESCONHECIDO")),
                mensagem=str(d.get("mensagem", "")),
                linha=d.get("linha"),
                campo=d.get("campo"),
                valor_bruto=d.get("valor_bruto"),
            )

        # --- Fecha ingestão ---
        datas = [r.dia for r in normalizados]
        precos = [r.preco for r in normalizados]
        rejeitados = len([d for d in diagnosticos if d.get("linha") is not None])

        ingestao.estado = "COMPLETED_WITH_ERRORS" if rejeitados else "COMPLETED"
        ingestao.registros_lidos = len(normalizados) + rejeitados
        ingestao.registros_validos = len(normalizados)
        ingestao.registros_rejeitados = rejeitados
        ingestao.concluido_em = datetime.now(UTC)
        ingestao.periodo_inicio = min(datas) if datas else None
        ingestao.periodo_fim = max(datas) if datas else None
        session.flush()

        # --- Atualiza estado da fonte com dados medidos ---
        fonte = _fonte(session)
        fonte.dados_ate = max(datas) if datas else fonte.dados_ate
        fonte.ultima_coleta_em = datetime.now(UTC)
        session.flush()

        return ResultadoIngestaoPld(
            ingestion_id=ingestao.id,
            dataset=dataset,
            resource_id=resource_id,
            resource_nome=resource_nome,
            caminho=caminho,
            estado=ingestao.estado,
            registros_lidos=ingestao.registros_lidos,
            registros_validos=len(normalizados),
            registros_rejeitados=rejeitados,
            registros_inseridos=inseridos,
            registros_atualizados=atualizados,
            periodo_inicio=min(datas) if datas else None,
            periodo_fim=max(datas) if datas else None,
            preco_min=min(precos) if precos else None,
            preco_max=max(precos) if precos else None,
            submercados=sorted({r.submercado for r in normalizados}),
            hash_artefato=hash_art,
            url_origem=url or f"ckan://{resource_id}",
            diagnosticos=diagnosticos,
        )
    finally:
        cliente.fechar()


def frescor(session: Session, *, hash_artefato: str | None = None) -> dict[str, Any]:
    """Mede freshness pelo MÁXIMO do dado, não pelo `metadata_modified`.

    Args:
        hash_artefato: quando informado, restringe a medição a este artefato.
            Usado em teste para isolar o fixture de dados reais de demonstração.

    O portal CCEE anunciava atualização em 26/11/2026 enquanto o resource 2026
    tinha dados até 09/06/2026. Confundir os dois é o erro que este função evita.
    """
    condicoes = [
        PriceObservation.source_id == FONTE_CCEE,
        PriceObservation.tipo_preco == TIPO_PRECO,
    ]
    if hash_artefato is not None:
        condicoes.append(PriceObservation.hash_artefato == hash_artefato)

    max_ini = session.execute(
        select(func.max(PriceObservation.inicio)).where(*condicoes)
    ).scalar_one_or_none()
    total = session.execute(
        select(func.count()).select_from(PriceObservation).where(*condicoes)
    ).scalar_one()

    atraso_horas: float | None = None
    if max_ini is not None:
        agora = datetime.now(UTC)
        atraso_horas = (agora - max_ini).total_seconds() / 3600

    return {
        "dados_ate": max_ini,
        "total_observacoes": int(total),
        "atraso_horas": atraso_horas,
    }
