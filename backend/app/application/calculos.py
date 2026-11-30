"""Casos de uso de cálculo e cenários.

Encapsula: criação de cenário com snapshot imutável, execução do cálculo
determinístico e persistência da memória com hash verificável.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.application.auditoria import auditar_calculo, auditar_cenario
from app.domain.calculation import (
    RULES_VERSION,
    calcular_valor_alocado,
    calcular_valor_referencia,
    hash_memoria,
    resultado_insuficiente,
)
from app.domain.enums import CalculationStatus
from app.persistence.repositories import ReconciliacaoRepository
from app.persistence.schema import Calculation, CalculationMemory, Event, Scenario
from app.persistence.serialization import descongelar

__all__ = ["criar_cenario", "executar_calculo"]


def criar_cenario(
    session: Session,
    *,
    nome: str,
    associacao_id: str,
    percentual: Decimal,
    descricao: str = "",
    criado_por: str | None = None,
) -> Scenario:
    """Cria cenário com snapshot imutável do evento e do preço.

    O percentual é premissa declarada; o snapshot garante que republicações da
    fonte não alterem o histórico.
    """
    repo = ReconciliacaoRepository(session)
    associacao = repo.obter(associacao_id)
    if associacao is None:
        raise ValueError(f"associacao inexistente: {associacao_id}")

    evento = session.get(Event, associacao.evento_id)
    if evento is None:
        raise ValueError(f"evento inexistente: {associacao.evento_id}")

    from app.persistence.schema import PriceObservation

    preco = (
        session.get(PriceObservation, associacao.observacao_id)
        if associacao.observacao_id
        else None
    )

    energia = evento.energia_restringida_mwh
    preco_valor = preco.preco if preco is not None else None

    valor_referencia: Decimal | None = None
    if energia is not None and preco_valor is not None:
        valor_referencia = calcular_valor_referencia(
            energia,
            preco_valor,
            origem=associacao.origem,
            fonte_evento=evento.source_id,
            versao_fonte_evento=str(evento.versao_registro),
            fonte_preco=preco.source_id if preco is not None else "N/D",
            versao_fonte_preco=str(preco.versao_registro) if preco is not None else "N/D",
            evento_id=evento.id,
            associacao_id=associacao_id,
        ).valor_referencia

    cenario = Scenario(
        id=f"SC-{uuid4().hex[:16]}",
        nome=nome,
        descricao=descricao or None,
        reconciliation_id=associacao_id,
        percentual_alocado=percentual,
        snapshot_energia_mwh=energia,
        snapshot_preco_brl_mwh=preco_valor,
        snapshot_valor_referencia=valor_referencia,
        snapshot_evento_versao=evento.versao_registro,
        snapshot_preco_versao=preco.versao_registro if preco is not None else None,
        snapshot_em=datetime.now(UTC),
        versao=1,
        origem=associacao.origem.value,
        criado_por=criado_por,
    )
    session.add(cenario)
    session.flush()

    auditar_cenario(
        session,
        cenario_id=cenario.id,
        nome=cenario.nome,
        associacao_id=associacao_id,
        percentual=str(percentual),
        valor_referencia=(
            str(valor_referencia) if valor_referencia is not None else None
        ),
        usuario_id=criado_por,
    )
    return cenario


def executar_calculo(
    session: Session,
    *,
    cenario_id: str,
    executado_por: str | None = None,
) -> dict[str, Any]:
    """Executa o motor determinístico sobre o snapshot do cenário."""
    cenario = session.get(Scenario, cenario_id)
    if cenario is None:
        raise ValueError(f"cenario inexistente: {cenario_id}")

    from app.domain.enums import DataOrigin

    origem = DataOrigin(cenario.origem)
    evento = None
    if cenario.reconciliation_id:
        repo = ReconciliacaoRepository(session)
        associacao = repo.obter(cenario.reconciliation_id)
        if associacao is not None:
            evento = session.get(Event, associacao.evento_id)

    if cenario.snapshot_energia_mwh is None or cenario.snapshot_preco_brl_mwh is None:
        resultado = resultado_insuficiente(
            evento.id if evento is not None else cenario.id,
            "snapshot de energia ou preco ausente",
            origem=origem,
        )
    else:
        referencia = calcular_valor_referencia(
            cenario.snapshot_energia_mwh,
            cenario.snapshot_preco_brl_mwh,
            origem=origem,
            fonte_evento=evento.source_id if evento is not None else "N/D",
            versao_fonte_evento=str(cenario.snapshot_evento_versao or "N/D"),
            fonte_preco=evento.source_id if evento is not None else "N/D",
            versao_fonte_preco=str(cenario.snapshot_preco_versao or "N/D"),
            evento_id=evento.id if evento is not None else cenario.id,
            associacao_id=cenario.reconciliation_id,
        )
        resultado = calcular_valor_alocado(
            referencia,
            cenario.percentual_alocado,
            premissa_id=cenario.id,
            origem=origem,
        )

    calculo_id = f"CALC-{uuid4().hex[:16]}"
    session.add(
        Calculation(
            id=calculo_id,
            event_id=evento.id if evento is not None else None,
            reconciliation_id=cenario.reconciliation_id,
            scenario_id=cenario.id,
            status=resultado.status.value,
            valor_referencia=resultado.valor_referencia,
            valor_alocado=resultado.valor_alocado,
            unidade_resultado="BRL",
            versao_regras=RULES_VERSION,
            origem=origem.value,
            # `criado_em` explícito: o `server_default` só vale para INSERTs que
            # omitem a coluna, e o ORM a inclui.
            criado_em=datetime.now(UTC),
            # `descongelar` devolve dict/list comuns, que o SQLAlchemy serializa
            # nativamente em JSONB. Não embrulhar em `Jsonb` aqui: o ORM já
            # aplica o dumper da coluna, e um `Jsonb` explícito seria aninhado.
            entradas=descongelar(resultado.memoria.get("entradas", {})),
            limitacoes=descongelar(resultado.memoria.get("limitacoes", [])),
        )
    )
    session.add(
        CalculationMemory(
            id=f"MEM-{calculo_id}",
            calculation_id=calculo_id,
            formula=str(resultado.memoria.get("formula", "")),
            # `descongelar` produz dict/list comuns; o ORM aplica o dumper da
            # coluna JSONB. Embrulhar em `Jsonb` aqui causaria duplo embrulho.
            entradas=descongelar(resultado.memoria.get("entradas", {})),
            intermediarios=descongelar(resultado.memoria.get("intermediarios", {})),
            unidades=descongelar(resultado.memoria.get("unidades", {})),
            fontes=descongelar(resultado.memoria.get("fontes", {})),
            limitacoes=descongelar(resultado.memoria.get("limitacoes", [])),
            versao_regras=RULES_VERSION,
            hash_memoria=hash_memoria(resultado.memoria),
        )
    )
    session.flush()

    auditar_calculo(
        session,
        calculo_id=calculo_id,
        cenario_id=cenario.id,
        status=resultado.status.value,
        valor_referencia=(
            str(resultado.valor_referencia)
            if resultado.valor_referencia is not None
            else None
        ),
        valor_alocado=(
            str(resultado.valor_alocado)
            if resultado.valor_alocado is not None
            else None
        ),
        hash_memoria=hash_memoria(resultado.memoria),
        versao_regras=RULES_VERSION,
        usuario_id=executado_por,
    )

    return {
        "calculoId": calculo_id,
        "cenarioId": cenario.id,
        "status": resultado.status.value,
        "valorReferencia": (
            str(resultado.valor_referencia)
            if resultado.valor_referencia is not None
            else None
        ),
        "valorAlocado": (
            str(resultado.valor_alocado)
            if resultado.valor_alocado is not None
            else None
        ),
        "unidade": "BRL",
        "versaoRegras": RULES_VERSION,
        "hashMemoria": hash_memoria(resultado.memoria),
        "memoria": resultado.memoria,
        "executadoPor": executado_por,
        "statusEsperado": CalculationStatus.HYPOTHETICAL.value,
    }
