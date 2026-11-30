"""Ingestão real com preservação de artefato e idempotência.

Fluxo:
  1. baixar (hash calculado durante a leitura)
  2. verificar idempotência por hash
  3. preservar artefato bruto
  4. interpretar/normalizar
  5. upsert por chave natural
  6. registrar diagnósticos
  7. fechar execução

Nada é apagado. Republicação atualiza a linha e incrementa `versao_registro`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.auditoria import auditar_ingestao
from app.infrastructure.ons import (
    ArtefatoBaixado,
    baixar_artefato,
    interpretar_eventos,
    interpretar_precos,
    url_eventos,
    url_precos,
)
from app.persistence.schema import (
    Event,
    Ingestion,
    PriceObservation,
    RawArtifact,
    Source,
    ValidationDiagnostic,
)

__all__ = ["ingerir_eventos", "ingerir_precos"]

FONTE_ONS = "ONS"


def _fonte(session: Session) -> Source:
    fonte = session.get(Source, FONTE_ONS)
    if fonte is None:
        raise RuntimeError(
            "fonte ONS ausente: aplique as migrations (0009_seed_reference_data)"
        )
    return fonte


def _registrar_execucao(
    session: Session, *, dataset: str, origem: str
) -> Ingestion:
    ingestao = Ingestion(
        id=f"ING-{uuid4().hex[:16]}",
        source_id=FONTE_ONS,
        dataset=dataset,
        modo="IDEMPOTENT",
        estado="RUNNING",
        iniciado_em=datetime.now(UTC),
    )
    session.add(ingestao)
    session.flush()
    return ingestao


def _preservar_artefato(
    session: Session, ingestao: Ingestion, artefato: ArtefatoBaixado
) -> RawArtifact:
    """Guarda o original. O hash tem UNIQUE, então reingestão é detectável."""
    registro = RawArtifact(
        id=f"ART-{uuid4().hex[:16]}",
        ingestion_id=ingestao.id,
        nome_arquivo=artefato.nome_arquivo,
        url_origem=artefato.url_origem,
        tamanho_bytes=artefato.tamanho_bytes,
        hash_sha256=artefato.hash_sha256,
        content_type=artefato.content_type,
        # O conteúdo não é gravado no banco: o artefato vive no storage. Aqui
        # guardamos a chave que o identifica, mais o hash que prova a integridade.
        storage_key=f"ons/{artefato.hash_sha256}/{artefato.nome_arquivo}",
        coletado_em=artefato.coletado_em,
    )
    session.add(registro)
    session.flush()
    return registro


def _diagnostico(
    session: Session,
    ingestao: Ingestion,
    *,
    entidade: str,
    codigo: str,
    severidade: str,
    mensagem: str,
    linha: int | None = None,
    campo: str | None = None,
    valor_bruto: str | None = None,
) -> None:
    session.add(
        ValidationDiagnostic(
            id=f"DIA-{uuid4().hex[:16]}",
            ingestion_id=ingestao.id,
            entidade=entidade,
            linha=linha,
            campo=campo,
            codigo=codigo,
            severidade=severidade,
            mensagem=mensagem,
            valor_bruto=valor_bruto,
        )
    )


def ingerir_eventos(
    session: Session, *, ano: int, mes: int
) -> dict[str, Any]:
    """Ingere um mês de constrained-off eólico."""
    url = url_eventos(ano, mes)
    ingestao = _registrar_execucao(
        session, dataset="restricao_coff_eolica_usi", origem=url
    )

    try:
        artefato = baixar_artefato(url)
    except RuntimeError as exc:
        ingestao.estado = "FAILED"
        ingestao.mensagem = str(exc)
        ingestao.concluido_em = datetime.now(UTC)
        session.flush()
        auditar_ingestao(
            session,
            ingestion_id=ingestao.id,
            dataset=ingestao.dataset,
            estado="FAILED",
            hash_artefato=None,
            registros_validos=0,
            registros_rejeitados=0,
        )
        return {
            "ingestionId": ingestao.id,
            "estado": "FAILED",
            "mensagem": str(exc),
            "url": url,
        }

    # Idempotência: mesmo hash => não reprocessa.
    existente = session.execute(
        select(RawArtifact).where(RawArtifact.hash_sha256 == artefato.hash_sha256)
    ).scalar_one_or_none()
    if existente is not None:
        ingestao.estado = "DUPLICATE"
        ingestao.mensagem = (
            f"artefato ja ingerido (hash {artefato.hash_sha256[:12]}…)"
        )
        ingestao.concluido_em = datetime.now(UTC)
        ingestao.artefato_id = existente.id
        session.flush()
        return {
            "ingestionId": ingestao.id,
            "estado": "DUPLICATE",
            "artefatoId": existente.id,
            "hash": artefato.hash_sha256,
            "registrosLidos": 0,
        }

    _preservar_artefato(session, ingestao, artefato)
    registros, diagnosticos = interpretar_eventos(artefato.texto)

    validos = 0
    for bruto in registros:
        natural = (FONTE_ONS, bruto["ons_id"], bruto["inicio"])
        existente_evento = session.execute(
            select(Event).where(
                Event.source_id == natural[0],
                Event.ons_id == natural[1],
                Event.inicio == natural[2],
            )
        ).scalar_one_or_none()

        energia = None
        if bruto["gnra_fonte_mwh"] is not None:
            # GNRa publicada já está em MWh-equivalente do intervalo; o valor
            # autoritativo é preservado como veio.
            energia = bruto["gnra_fonte_mwh"]
        elif (
            bruto["potencia_referencia_mwmed"] is not None
            and bruto["potencia_geracao_mwmed"] is not None
        ):
            diferenca = (
                bruto["potencia_referencia_mwmed"] - bruto["potencia_geracao_mwmed"]
            )
            energia = max(diferenca, 0) * bruto["duracao_horas"]

        if energia is not None and energia < 0:
            energia = None

        campos = {
            "subsistema_codigo": bruto["subsistema_codigo"],
            "subsistema_nome": bruto["subsistema_nome"],
            "estado_sigla": bruto["estado_sigla"],
            "usina_nome": bruto["usina_nome"],
            "ceg": bruto["ceg"],
            "ponto_conexao_id": bruto["ponto_conexao_id"],
            "agente_operador": bruto["agente_operador"],
            "fim": bruto["fim"],
            "duracao_horas": bruto["duracao_horas"],
            "potencia_geracao_mwmed": bruto["potencia_geracao_mwmed"],
            "potencia_limitada_mwmed": bruto["potencia_limitada_mwmed"],
            "potencia_disponibilidade_mwmed": bruto["potencia_disponibilidade_mwmed"],
            "potencia_referencia_mwmed": bruto["potencia_referencia_mwmed"],
            "potencia_referencia_final_mwmed": bruto[
                "potencia_referencia_final_mwmed"
            ],
            "energia_restringida_mwh": energia,
            "gnra_fonte_mwh": bruto["gnra_fonte_mwh"],
            "motivo": bruto["motivo"],
            "origem_restricao": bruto["origem_restricao"],
            "descricao_restricao": bruto["descricao_restricao"],
            "minutos_rel": bruto["minutos_rel"],
            "minutos_cnf": bruto["minutos_cnf"],
            "minutos_ene": bruto["minutos_ene"],
            "minutos_total": bruto["minutos_total"],
            "hash_artefato": artefato.hash_sha256,
            "ingestion_id": ingestao.id,
        }

        if existente_evento is not None:
            for chave, valor in campos.items():
                setattr(existente_evento, chave, valor)
            existente_evento.versao_registro = existente_evento.versao_registro + 1
            existente_evento.atualizado_em = datetime.now(UTC)
        else:
            session.add(
                Event(
                    id=f"EVT-{uuid4().hex[:20]}",
                    source_id=FONTE_ONS,
                    ons_id=bruto["ons_id"],
                    inicio=bruto["inicio"],
                    unidade_energia="MWh",
                    origem="REAL",
                    versao_registro=1,
                    criado_em=datetime.now(UTC),
                    atualizado_em=datetime.now(UTC),
                    **campos,
                )
            )
        validos += 1

    for d in diagnosticos:
        _diagnostico(
            session,
            ingestao,
            entidade="EVENT",
            codigo=d.get("codigo", "DESCONHECIDO"),
            severidade="WARNING",
            mensagem=d.get("mensagem", ""),
            linha=d.get("linha"),
            campo=d.get("campo"),
            valor_bruto=d.get("valor_bruto"),
        )

    rejeitados = len(diagnosticos)
    ingestao.estado = "COMPLETED_WITH_ERRORS" if rejeitados else "COMPLETED"
    ingestao.registros_lidos = len(registros) + rejeitados
    ingestao.registros_validos = validos
    ingestao.registros_rejeitados = rejeitados
    ingestao.concluido_em = datetime.now(UTC)
    ingestao.periodo_inicio = min((r["inicio"] for r in registros), default=None)
    ingestao.periodo_fim = max((r["fim"] for r in registros), default=None)
    session.flush()

    auditar_ingestao(
        session,
        ingestion_id=ingestao.id,
        dataset=ingestao.dataset,
        estado=ingestao.estado,
        hash_artefato=artefato.hash_sha256,
        registros_validos=validos,
        registros_rejeitados=rejeitados,
    )

    return {
        "ingestionId": ingestao.id,
        "estado": ingestao.estado,
        "hash": artefato.hash_sha256,
        "registrosLidos": ingestao.registros_lidos,
        "registrosValidos": validos,
        "registrosRejeitados": rejeitados,
        "url": url,
    }


def ingerir_precos(session: Session, *, ano: int) -> dict[str, Any]:
    """Ingere o CMO anual."""
    url = url_precos(ano)
    ingestao = _registrar_execucao(session, dataset="cmo-semi-horario", origem=url)

    try:
        artefato = baixar_artefato(url)
    except RuntimeError as exc:
        ingestao.estado = "FAILED"
        ingestao.mensagem = str(exc)
        ingestao.concluido_em = datetime.now(UTC)
        session.flush()
        auditar_ingestao(
            session,
            ingestion_id=ingestao.id,
            dataset=ingestao.dataset,
            estado="FAILED",
            hash_artefato=None,
            registros_validos=0,
            registros_rejeitados=0,
        )
        return {
            "ingestionId": ingestao.id,
            "estado": "FAILED",
            "mensagem": str(exc),
            "url": url,
        }

    existente = session.execute(
        select(RawArtifact).where(RawArtifact.hash_sha256 == artefato.hash_sha256)
    ).scalar_one_or_none()
    if existente is not None:
        ingestao.estado = "DUPLICATE"
        ingestao.mensagem = f"artefato ja ingerido (hash {artefato.hash_sha256[:12]}…)"
        ingestao.concluido_em = datetime.now(UTC)
        ingestao.artefato_id = existente.id
        session.flush()
        return {
            "ingestionId": ingestao.id,
            "estado": "DUPLICATE",
            "artefatoId": existente.id,
            "hash": artefato.hash_sha256,
        }

    _preservar_artefato(session, ingestao, artefato)
    registros, diagnosticos = interpretar_precos(artefato.texto)

    validos = 0
    for bruto in registros:
        existente_preco = session.execute(
            select(PriceObservation).where(
                PriceObservation.source_id == FONTE_ONS,
                PriceObservation.subsistema_codigo == bruto["subsistema_codigo"],
                PriceObservation.tipo_preco == "CMO",
                PriceObservation.inicio == bruto["inicio"],
            )
        ).scalar_one_or_none()

        if existente_preco is not None:
            existente_preco.preco = bruto["preco"]
            existente_preco.valor_bruto = bruto["valor_bruto"]
            existente_preco.versao_registro = existente_preco.versao_registro + 1
            existente_preco.hash_artefato = artefato.hash_sha256
            existente_preco.ingestion_id = ingestao.id
        else:
            session.add(
                PriceObservation(
                    id=f"PRC-{uuid4().hex[:20]}",
                    source_id=FONTE_ONS,
                    submercado=bruto["subsistema_codigo"],
                    subsistema_codigo=bruto["subsistema_codigo"],
                    tipo_preco="CMO",
                    inicio=bruto["inicio"],
                    fim=bruto["fim"],
                    duracao_horas=bruto["duracao_horas"],
                    preco=bruto["preco"],
                    valor_bruto=bruto["valor_bruto"],
                    unidade_preco="BRL/MWh",
                    origem="REAL",
                    versao_registro=1,
                    hash_artefato=artefato.hash_sha256,
                    ingestion_id=ingestao.id,
                    criado_em=datetime.now(UTC),
                )
            )
        validos += 1

    for d in diagnosticos:
        _diagnostico(
            session,
            ingestao,
            entidade="PRICE",
            codigo=d.get("codigo", "DESCONHECIDO"),
            severidade="WARNING",
            mensagem=d.get("mensagem", ""),
            linha=d.get("linha"),
            campo=d.get("campo"),
            valor_bruto=d.get("valor_bruto"),
        )

    rejeitados = len(diagnosticos)
    ingestao.estado = "COMPLETED_WITH_ERRORS" if rejeitados else "COMPLETED"
    ingestao.registros_lidos = len(registros) + rejeitados
    ingestao.registros_validos = validos
    ingestao.registros_rejeitados = rejeitados
    ingestao.concluido_em = datetime.now(UTC)
    ingestao.periodo_inicio = min((r["inicio"] for r in registros), default=None)
    ingestao.periodo_fim = max((r["fim"] for r in registros), default=None)
    session.flush()

    auditar_ingestao(
        session,
        ingestion_id=ingestao.id,
        dataset=ingestao.dataset,
        estado=ingestao.estado,
        hash_artefato=artefato.hash_sha256,
        registros_validos=validos,
        registros_rejeitados=rejeitados,
    )

    return {
        "ingestionId": ingestao.id,
        "estado": ingestao.estado,
        "hash": artefato.hash_sha256,
        "registrosLidos": ingestao.registros_lidos,
        "registrosValidos": validos,
        "registrosRejeitados": rejeitados,
        "url": url,
    }
