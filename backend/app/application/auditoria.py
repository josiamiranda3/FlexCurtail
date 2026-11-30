"""Registro de auditoria a partir dos casos de uso.

Por que este módulo existe: `persistence.audit_chain.registrar_evento` estava
implementado e testado, mas **nenhum caso de uso o chamava**. O resultado era uma
cadeia permanentemente vazia — e `/audit/verify` respondia "válida" sobre zero
eventos, o que não comprova nada.

Este módulo centraliza a emissão de eventos para que as operações mutáveis
(reconciliação, cálculo, ingestão) sempre deixem trilha, com o mesmo formato de
payload e o mesmo vocabulário de ações.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.persistence.audit_chain import garantir_estado_inicial, registrar_evento

__all__ = [
    "ACOES",
    "auditar_reconciliacao",
    "auditar_calculo",
    "auditar_ingestao",
    "auditar_cenario",
]

#: Vocabulário fechado de ações. Alterar exige migração de dados históricos.
ACOES = {
    "RECONCILIACAO_EXECUTADA": "Reconciliação executada",
    "CALCULO_EXECUTADO": "Cálculo executado",
    "CENARIO_CRIADO": "Cenário criado",
    "INGESTAO_CONCLUIDA": "Ingestão concluída",
    "INGESTAO_FALHOU": "Ingestão falhou",
}


def _registrar(
    session: Session,
    *,
    acao: str,
    entidade_tipo: str,
    entidade_id: str,
    depois: dict[str, Any],
    usuario_id: str | None,
    execution_id: str | None,
) -> None:
    """Emite um evento. Não faz commit — herda a transação do chamador."""
    if acao not in ACOES:  # pragma: no cover - salvaguarda de vocabulário
        raise ValueError(f"acao desconhecida: {acao}")

    # A linha de estado da cadeia (`audit_chain_state`) é pré-requisito do
    # registro. Garanti-la aqui evita que a emissão dependa de o chamador
    # lembrar de inicializá-la — a falha anterior era exatamente essa.
    garantir_estado_inicial(session)

    registrar_evento(
        session,
        evento_id=f"AUD-{uuid4().hex[:20]}",
        ocorrido_em=datetime.now(UTC),
        acao=acao,
        entidade_tipo=entidade_tipo,
        entidade_id=entidade_id,
        usuario_id=usuario_id,
        antes=None,
        depois=depois,
        execution_id=execution_id,
    )


def auditar_reconciliacao(
    session: Session,
    *,
    execution_id: str,
    eventos_avaliados: int,
    por_veredito: dict[str, int],
    escopo: dict[str, Any],
    usuario_id: str | None,
) -> None:
    """Audita uma execução de reconciliação."""
    _registrar(
        session,
        acao="RECONCILIACAO_EXECUTADA",
        entidade_tipo="execution",
        entidade_id=execution_id,
        depois={
            "eventosAvaliados": eventos_avaliados,
            "porVeredito": dict(por_veredito),
            "escopo": escopo,
            "regraVersao": "2026.1",
        },
        usuario_id=usuario_id,
        execution_id=execution_id,
    )


def auditar_calculo(
    session: Session,
    *,
    calculo_id: str,
    cenario_id: str,
    status: str,
    valor_referencia: str | None,
    valor_alocado: str | None,
    hash_memoria: str,
    versao_regras: str,
    usuario_id: str | None,
    execution_id: str | None = None,
) -> None:
    """Audita a execução de um cálculo, registrando o hash da memória.

    O hash na trilha é o que permite provar, depois, que a memória exibida é a
    mesma que foi calculada.
    """
    _registrar(
        session,
        acao="CALCULO_EXECUTADO",
        entidade_tipo="calculation",
        entidade_id=calculo_id,
        depois={
            "cenarioId": cenario_id,
            "status": status,
            "valorReferencia": valor_referencia,
            "valorAlocado": valor_alocado,
            "hashMemoria": hash_memoria,
            "versaoRegras": versao_regras,
        },
        usuario_id=usuario_id,
        execution_id=execution_id,
    )


def auditar_cenario(
    session: Session,
    *,
    cenario_id: str,
    nome: str,
    associacao_id: str,
    percentual: str,
    valor_referencia: str | None,
    usuario_id: str | None,
) -> None:
    """Audita a criação de um cenário, com a premissa declarada."""
    _registrar(
        session,
        acao="CENARIO_CRIADO",
        entidade_tipo="scenario",
        entidade_id=cenario_id,
        depois={
            "nome": nome,
            "associacaoId": associacao_id,
            "percentual": percentual,
            "valorReferencia": valor_referencia,
        },
        usuario_id=usuario_id,
        execution_id=None,
    )


def auditar_ingestao(
    session: Session,
    *,
    ingestion_id: str,
    dataset: str,
    estado: str,
    hash_artefato: str | None,
    registros_validos: int,
    registros_rejeitados: int,
    usuario_id: str | None = None,
) -> None:
    """Audita o desfecho de uma ingestão."""
    acao = (
        "INGESTAO_FALHOU"
        if estado == "FAILED"
        else "INGESTAO_CONCLUIDA"
    )
    _registrar(
        session,
        acao=acao,
        entidade_tipo="ingestion",
        entidade_id=ingestion_id,
        depois={
            "dataset": dataset,
            "estado": estado,
            "hashArtefato": hash_artefato,
            "registrosValidos": registros_validos,
            "registrosRejeitados": registros_rejeitados,
        },
        usuario_id=usuario_id,
        execution_id=None,
    )
