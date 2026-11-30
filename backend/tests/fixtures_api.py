"""Fixture de dados determinísticos para os testes de API.

Motivo: os testes de migração executam `alembic downgrade base`, que apaga todas
as tabelas. Depender de dados ingeridos previamente torna os testes de API
sensíveis à ordem de execução — e um skip silencioso esconde cobertura perdida.

Esta fixture cria um conjunto mínimo e determinístico:
  - fonte ONS e fonte SYNTH-DEMO;
  - dois eventos REAIS e um SINTÉTICO;
  - preços, incluindo um negativo (valor válido);
  - associações ASSOCIATED (com as cinco evidências) e SYNTHETIC.

É idempotente: pode ser chamada em toda execução sem duplicar.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.persistence.schema import (
    Event,
    EvidenceAssociation,
    Execution,
    PriceObservation,
    Reconciliation,
    Source,
)

BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)
FONTE_TESTE = "ONS"
FONTE_SINTETICA = "SYNTH-DEMO"

TIPOS_EVIDENCIA = ("IDENTIFIER", "PERIOD", "UNIT", "SEMANTICS", "DATA")


def _adicionar_evidencias(session: Session, associacao_id: str) -> None:
    """Cria as cinco evidências obrigatórias em PASS (exigência do domínio)."""
    existentes = {
        e.tipo
        for e in session.execute(
            select(EvidenceAssociation).where(
                EvidenceAssociation.reconciliation_id == associacao_id
            )
        ).scalars()
    }
    for ordem, tipo in enumerate(TIPOS_EVIDENCIA):
        if tipo in existentes:
            continue
        session.add(
            EvidenceAssociation(
                id=f"{associacao_id}:{tipo}",
                reconciliation_id=associacao_id,
                tipo=tipo,
                resultado="PASS",
                obrigatoria=True,
                mensagem="Evidencia de teste",
                ordem=ordem,
            )
        )
    session.flush()


def _associacao_completa(session: Session) -> Reconciliation | None:
    """Devolve uma associação ASSOCIATED com as cinco evidências garantidas."""
    for assoc in session.execute(
        select(Reconciliation).where(Reconciliation.veredito == "ASSOCIATED")
    ).scalars():
        total = session.execute(
            select(func.count())
            .select_from(EvidenceAssociation)
            .where(EvidenceAssociation.reconciliation_id == assoc.id)
        ).scalar_one()
        if int(total) != 5:
            _adicionar_evidencias(session, assoc.id)
        return assoc
    return None


def _garantir_fontes(session: Session) -> None:
    if session.get(Source, FONTE_TESTE) is None:
        session.add(
            Source(
                id=FONTE_TESTE,
                nome="ONS Dados Abertos",
                tipo="CKAN",
                url="https://dados.ons.org.br",
                versao="2026.1",
                data_coleta=BASE,
                origem="REAL",
                disponivel=True,
            )
        )
    if session.get(Source, FONTE_SINTETICA) is None:
        session.add(
            Source(
                id=FONTE_SINTETICA,
                nome="Gerador sintetico de teste",
                tipo="GENERATOR",
                url="internal://synthetic",
                versao="1.0",
                data_coleta=BASE,
                origem="SYNTHETIC",
                disponivel=False,
            )
        )
    session.flush()


def _garantir_execucao(session: Session) -> None:
    if session.get(Execution, "EXEC-API-TEST") is None:
        session.add(
            Execution(
                id="EXEC-API-TEST",
                tipo="RECONCILIATION",
                estado="COMPLETED",
                iniciado_em=BASE,
                concluido_em=BASE,
                parametros={},
                resultado={},
                reprocessavel=False,
            )
        )
        session.flush()


def _criar_par_real(session: Session, indice: int, subsistema: str) -> str:
    inicio = BASE + timedelta(minutes=30 * indice)

    preco = PriceObservation(
        id=f"PRC-TEST-{uuid4().hex[:12]}",
        source_id=FONTE_TESTE,
        submercado=subsistema,
        subsistema_codigo=subsistema,
        tipo_preco="CMO",
        inicio=inicio,
        fim=inicio + timedelta(minutes=30),
        duracao_horas=Decimal("0.5"),
        # Preço negativo no segundo par: valor válido, deve ser preservado.
        preco=Decimal("-12.40") if indice == 1 else Decimal("194.82"),
        valor_bruto="-12.40" if indice == 1 else "194.82",
        unidade_preco="BRL/MWh",
        origem="REAL",
        versao_registro=1,
        criado_em=BASE,
    )
    session.add(preco)

    evento = Event(
        id=f"EVT-TEST-{uuid4().hex[:12]}",
        source_id=FONTE_TESTE,
        unidade_energia="MWh",
        ons_id=f"CJU_TEST_{subsistema}",
        usina_nome=f"Conj. Teste {subsistema}",
        subsistema_codigo=subsistema,
        subsistema_nome=subsistema,
        inicio=inicio,
        fim=inicio + timedelta(minutes=30),
        duracao_horas=Decimal("0.5"),
        potencia_geracao_mwmed=Decimal("80.0"),
        potencia_referencia_mwmed=Decimal("86.4"),
        energia_restringida_mwh=Decimal("3.2"),
        gnra_fonte_mwh=Decimal("3.2"),
        gnra_calculada_mwh=Decimal("3.2"),
        motivo="CNF",
        origem="REAL",
        versao_registro=1,
        criado_em=BASE,
        atualizado_em=BASE,
    )
    session.add(evento)
    session.flush()

    assoc = Reconciliation(
        id=f"AS-TEST-{uuid4().hex[:12]}",
        event_id=evento.id,
        price_observation_id=preco.id,
        veredito="ASSOCIATED",
        confianca="HIGH",
        regra="R1-R5",
        regra_versao="2026.1",
        justificativa="Todas as evidências obrigatórias são compatíveis.",
        ambiguidade=False,
        origem="REAL",
        execution_id="EXEC-API-TEST",
    )
    session.add(assoc)
    session.flush()
    _adicionar_evidencias(session, assoc.id)
    return assoc.id


def _garantir_sintetica(session: Session) -> None:
    """Cria evento e associação SYNTHETIC, se ainda não existirem."""
    ja = session.execute(
        select(Reconciliation).where(Reconciliation.veredito == "SYNTHETIC").limit(1)
    ).scalar_one_or_none()
    if ja is not None:
        return

    evento = Event(
        id=f"EVT-SYN-{uuid4().hex[:12]}",
        source_id=FONTE_SINTETICA,
        unidade_energia="MWh",
        ons_id="CJU_SYN_TEST",
        usina_nome="Conj. Sintetico Teste",
        subsistema_codigo="NE",
        subsistema_nome="NE",
        inicio=BASE,
        fim=BASE + timedelta(minutes=30),
        duracao_horas=Decimal("0.5"),
        energia_restringida_mwh=Decimal("5.0"),
        motivo="CNF",
        origem="SYNTHETIC",
        versao_registro=1,
        criado_em=BASE,
        atualizado_em=BASE,
    )
    session.add(evento)
    session.flush()

    session.add(
        Reconciliation(
            id=f"AS-SYN-{uuid4().hex[:12]}",
            event_id=evento.id,
            price_observation_id=None,
            veredito="SYNTHETIC",
            confianca="LOW",
            regra="R1-R5",
            regra_versao="2026.1",
            justificativa="Sintetico: nao associado a dados reais.",
            ambiguidade=False,
            origem="SYNTHETIC",
            execution_id="EXEC-API-TEST",
        )
    )
    session.flush()


def garantir_dados_api(session: Session) -> dict[str, str]:
    """Garante o conjunto mínimo. Devolve ids de evento e associação."""
    _garantir_fontes(session)
    _garantir_execucao(session)

    existente = session.execute(
        select(Event).where(Event.source_id == FONTE_TESTE).limit(1)
    ).scalar_one_or_none()

    if existente is not None:
        assoc = _associacao_completa(session)
        assoc_id = assoc.id if assoc is not None else _criar_par_real(session, 0, "NE")
        _garantir_sintetica(session)
        session.commit()
        return {"evento_id": existente.id, "associacao_id": assoc_id}

    assoc_id = ""
    for indice, subsistema in enumerate(("NE", "S")):
        assoc_id = _criar_par_real(session, indice, subsistema)

    evento = session.execute(
        select(Event).where(Event.source_id == FONTE_TESTE).limit(1)
    ).scalar_one()

    _garantir_sintetica(session)
    session.commit()
    return {"evento_id": evento.id, "associacao_id": assoc_id}
