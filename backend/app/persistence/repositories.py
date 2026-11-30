"""Repositórios SQLAlchemy.

Traduzem entre as entidades de domínio (dataclasses imutáveis) e as tabelas.
Nenhuma regra de negócio vive aqui: só persistência, filtros e mapeamento.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.domain.enums import (
    AssociationVerdict,
    DataOrigin,
    EnergyUnit,
    PriceKind,
    PriceUnit,
    RestrictionReason,
    SubsistemaCodigo,
)
from app.domain.models import (
    AssociacaoEventoPreco,
    EvidenciaAssociacao,
    ObservacaoPreco,
    RegistroEvento,
)
from app.persistence.schema import (
    Event,
    EvidenceAssociation,
    PriceObservation,
    Reconciliation,
)

__all__ = [
    "EventoRepository",
    "EvidenciaRepository",
    "PrecoRepository",
    "ReconciliacaoRepository",
]

#: Mapeamento inverso dos enums de domínio.
_SUBSISTEMA_DE_CODIGO = {c.value: c for c in SubsistemaCodigo}
_MOTIVO_DE_CODIGO = {r.value: r for r in RestrictionReason}
_ORIGEM_DE_CODIGO = {o.value: o for o in DataOrigin}
_TIPO_PRECO_DE_CODIGO = {p.value: p for p in PriceKind}


def event_para_dominio(linha: Event) -> RegistroEvento:
    """ORM -> entidade de domínio."""
    subsistema = (
        _SUBSISTEMA_DE_CODIGO.get(linha.subsistema_codigo or "")
        if linha.subsistema_codigo
        else None
    )
    return RegistroEvento(
        evento_id=linha.id,
        fonte_id=linha.source_id,
        identificador_ativo=linha.ons_id,
        inicio=linha.inicio,
        fim=linha.fim,
        energia_restringida=linha.energia_restringida_mwh,
        unidade_energia=EnergyUnit.MWH,
        motivo=linha.motivo,
        origem=_ORIGEM_DE_CODIGO[linha.origem],
        subsistema_codigo=subsistema,
        subsistema_nome=linha.subsistema_nome,
        ons_id=linha.ons_id,
        ceg=linha.ceg,
        usina_nome=linha.usina_nome,
        potencia_geracao_mwmed=linha.potencia_geracao_mwmed,
        potencia_referencia_mwmed=linha.potencia_referencia_mwmed,
        potencia_limitada_mwmed=linha.potencia_limitada_mwmed,
        gnra_fonte_mwh=linha.gnra_fonte_mwh,
        gnra_calculada_mwh=linha.gnra_calculada_mwh,
        razao_restricao=_MOTIVO_DE_CODIGO.get(
            linha.motivo, RestrictionReason.UNKNOWN
        ),
        versao_registro=linha.versao_registro,
        hash_artefato=linha.hash_artefato,
        ingestion_id=linha.ingestion_id,
    )


def preco_para_dominio(linha: PriceObservation) -> ObservacaoPreco:
    subsistema = (
        _SUBSISTEMA_DE_CODIGO.get(linha.subsistema_codigo or "")
        if linha.subsistema_codigo
        else None
    )
    return ObservacaoPreco(
        observacao_id=linha.id,
        fonte_id=linha.source_id,
        submercado=linha.subsistema_codigo or "",
        inicio=linha.inicio,
        fim=linha.fim,
        preco=linha.preco,
        unidade_preco=PriceUnit.BRL_PER_MWH,
        origem=_ORIGEM_DE_CODIGO[linha.origem],
        tipo_preco=_TIPO_PRECO_DE_CODIGO.get(linha.tipo_preco, PriceKind.OTHER),
        subsistema_codigo=subsistema,
        valor_bruto=linha.valor_bruto,
        versao_registro=linha.versao_registro,
        hash_artefato=linha.hash_artefato,
        ingestion_id=linha.ingestion_id,
    )


class EventoRepository:
    """Consulta de eventos de restrição."""

    def __init__(self, session: Session) -> None:
        self.s = session

    def _filtros(
        self,
        *,
        de: datetime | None,
        ate: datetime | None,
        subsistema: str | None,
        motivo: str | None,
        origem: str | None,
        q: str | None,
        energia_minima: Decimal | None,
    ) -> list[Any]:
        cond: list[Any] = []
        if de is not None:
            cond.append(Event.inicio >= de)
        if ate is not None:
            # Semiaberto: `ate` e limite superior EXCLUSIVO.
            cond.append(Event.inicio < ate)
        if subsistema:
            cond.append(Event.subsistema_codigo == subsistema)
        if motivo:
            cond.append(Event.motivo == motivo)
        if origem:
            cond.append(Event.origem == origem)
        if energia_minima is not None:
            cond.append(Event.energia_restringida_mwh >= energia_minima)
        if q:
            termo = f"%{q.strip()}%"
            cond.append(
                or_(
                    Event.ons_id.ilike(termo),
                    Event.usina_nome.ilike(termo),
                    Event.ceg.ilike(termo),
                )
            )
        return cond

    def listar(
        self,
        *,
        de: datetime | None = None,
        ate: datetime | None = None,
        subsistema: str | None = None,
        motivo: str | None = None,
        origem: str | None = None,
        q: str | None = None,
        energia_minima: Decimal | None = None,
        ordenar: str = "inicio",
        desc: bool = True,
        offset: int = 0,
        limite: int = 50,
    ) -> tuple[list[RegistroEvento], int]:
        cond = self._filtros(
            de=de, ate=ate, subsistema=subsistema, motivo=motivo,
            origem=origem, q=q, energia_minima=energia_minima,
        )
        base = select(Event)
        if cond:
            base = base.where(*cond)

        total = self.s.execute(
            select(func.count()).select_from(base.subquery())
        ).scalar_one()

        coluna = {
            "inicio": Event.inicio,
            "energia": Event.energia_restringida_mwh,
            "usina": Event.usina_nome,
        }.get(ordenar, Event.inicio)
        ordenada: Select[Any] = base.order_by(coluna.desc() if desc else coluna.asc())
        linhas = (
            self.s.execute(ordenada.offset(offset).limit(limite)).scalars().all()
        )
        return [event_para_dominio(x) for x in linhas], int(total)

    def obter(self, evento_id: str) -> RegistroEvento | None:
        linha = self.s.get(Event, evento_id)
        return event_para_dominio(linha) if linha else None

    def agregado_por_dia(
        self, *, de: datetime, ate: datetime, subsistema: str | None = None
    ) -> list[dict[str, Any]]:
        dia = func.date_trunc("day", Event.inicio).label("dia")
        consulta = (
            select(
                dia,
                Event.subsistema_codigo,
                func.count().label("intervalos"),
                func.coalesce(func.sum(Event.energia_restringida_mwh), 0).label("energia"),
            )
            .where(Event.inicio >= de, Event.inicio < ate)
            .group_by(dia, Event.subsistema_codigo)
            .order_by(dia)
        )
        if subsistema:
            consulta = consulta.where(Event.subsistema_codigo == subsistema)
        return [
            {
                "dia": r.dia,
                "subsistema": r.subsistema_codigo,
                "intervalos": int(r.intervalos),
                "energia_mwh": Decimal(r.energia),
            }
            for r in self.s.execute(consulta).all()
        ]


class PrecoRepository:
    """Consulta de observações de preço."""

    def __init__(self, session: Session) -> None:
        self.s = session

    def listar(
        self,
        *,
        de: datetime | None = None,
        ate: datetime | None = None,
        subsistema: str | None = None,
        tipo_preco: str | None = None,
        offset: int = 0,
        limite: int = 50,
    ) -> tuple[list[ObservacaoPreco], int]:
        cond: list[Any] = []
        if de is not None:
            cond.append(PriceObservation.inicio >= de)
        if ate is not None:
            # Semiaberto: `ate` e limite superior EXCLUSIVO.
            cond.append(PriceObservation.inicio < ate)
        if subsistema:
            cond.append(PriceObservation.subsistema_codigo == subsistema)
        if tipo_preco:
            cond.append(PriceObservation.tipo_preco == tipo_preco)

        base = select(PriceObservation)
        if cond:
            base = base.where(*cond)
        total = self.s.execute(
            select(func.count()).select_from(base.subquery())
        ).scalar_one()
        linhas = (
            self.s.execute(
                base.order_by(PriceObservation.inicio.desc())
                .offset(offset)
                .limit(limite)
            )
            .scalars()
            .all()
        )
        return [preco_para_dominio(x) for x in linhas], int(total)

    def obter(self, preco_id: str) -> ObservacaoPreco | None:
        linha = self.s.get(PriceObservation, preco_id)
        return preco_para_dominio(linha) if linha else None

    def candidatos(
        self, *, subsistema: str, inicio: datetime, fim: datetime
    ) -> list[ObservacaoPreco]:
        """Observações do mesmo subsistema e intervalo."""
        linhas = (
            self.s.execute(
                select(PriceObservation).where(
                    PriceObservation.subsistema_codigo == subsistema,
                    PriceObservation.inicio == inicio,
                    PriceObservation.fim == fim,
                )
            )
            .scalars()
            .all()
        )
        return [preco_para_dominio(x) for x in linhas]

    def candidatos_em_lote(
        self,
        *,
        de: datetime,
        ate: datetime,
        subsistema: str | None = None,
    ) -> dict[tuple[str, datetime, datetime], list[ObservacaoPreco]]:
        """Pre-carrega os candidatos do escopo numa unica consulta.

        Existe para eliminar o N+1: antes, o motor chamava `candidatos()` uma vez
        por evento (1 consulta por evento, medido em 4,02 consultas/evento no
        total). Aqui e uma consulta por escopo.

        A chave e `(subsistema, inicio, fim)` — exatamente o que o motor usa para
        casar evento e preco. Nenhuma regra de compatibilidade muda: o motor
        continua exigindo os tres campos iguais.
        """
        consulta = select(PriceObservation).where(
            PriceObservation.inicio >= de,
            PriceObservation.inicio < ate,
        )
        if subsistema:
            consulta = consulta.where(
                PriceObservation.subsistema_codigo == subsistema
            )

        indice: dict[tuple[str, datetime, datetime], list[ObservacaoPreco]] = {}
        for linha in self.s.execute(consulta).scalars():
            chave = (
                linha.subsistema_codigo or "",
                linha.inicio,
                linha.fim,
            )
            indice.setdefault(chave, []).append(preco_para_dominio(linha))
        return indice

    def serie(
        self, *, de: datetime, ate: datetime, subsistema: str | None = None
    ) -> list[dict[str, Any]]:
        consulta = (
            select(
                PriceObservation.inicio,
                PriceObservation.subsistema_codigo,
                PriceObservation.tipo_preco,
                PriceObservation.preco,
            )
            .where(PriceObservation.inicio >= de, PriceObservation.inicio < ate)
            .order_by(PriceObservation.inicio)
        )
        if subsistema:
            consulta = consulta.where(PriceObservation.subsistema_codigo == subsistema)
        return [
            {
                "inicio": r.inicio,
                "subsistema": r.subsistema_codigo,
                "tipo_preco": r.tipo_preco,
                "preco": r.preco,
            }
            for r in self.s.execute(consulta).all()
        ]


class ReconciliacaoRepository:
    """Associações evento x preço e suas evidências."""

    def __init__(self, session: Session) -> None:
        self.s = session

    def listar(
        self,
        *,
        veredito: str | None = None,
        de: datetime | None = None,
        ate: datetime | None = None,
        subsistema: str | None = None,
        execution_id: str | None = None,
        offset: int = 0,
        limite: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        consulta = select(Reconciliation, Event).join(
            Event, Event.id == Reconciliation.event_id
        )
        cond: list[Any] = []
        if veredito:
            cond.append(Reconciliation.veredito == veredito)
        if de is not None:
            cond.append(Event.inicio >= de)
        if ate is not None:
            # Semiaberto: `ate` e limite superior EXCLUSIVO.
            cond.append(Event.inicio < ate)
        if subsistema:
            cond.append(Event.subsistema_codigo == subsistema)
        if execution_id:
            cond.append(Reconciliation.execution_id == execution_id)
        if cond:
            consulta = consulta.where(*cond)

        total = self.s.execute(
            select(func.count()).select_from(consulta.subquery())
        ).scalar_one()
        linhas = self.s.execute(
            consulta.order_by(Event.inicio.desc()).offset(offset).limit(limite)
        ).all()

        return [
            {
                "associacao_id": r.id,
                "evento_id": r.event_id,
                "observacao_id": r.price_observation_id,
                "veredito": r.veredito,
                "confianca": r.confianca,
                "regra": r.regra,
                "regra_versao": r.regra_versao,
                "justificativa": r.justificativa,
                "origem": r.origem,
                "execution_id": r.execution_id,
                "criado_em": r.criado_em,
                "evento_inicio": e.inicio,
                "evento_fim": e.fim,
                "subsistema": e.subsistema_codigo,
                "usina": e.usina_nome,
                "ons_id": e.ons_id,
                "energia_mwh": e.energia_restringida_mwh,
            }
            for r, e in linhas
        ], int(total)

    def resumo_de(self, associacao_id: str) -> dict[str, Any] | None:
        """Resumo de UMA associacao, por consulta direta.

        Existe para o detalhe por id nao depender de listagem paginada. O
        handler antes procurava o resumo numa pagina de 500 ordenada por
        inicio; qualquer associacao fora dessa pagina virava 404 indevido
        (93,4% dos casos, medido).
        """
        linha = self.s.execute(
            select(Reconciliation, Event)
            .join(Event, Event.id == Reconciliation.event_id)
            .where(Reconciliation.id == associacao_id)
        ).first()
        if linha is None:
            return None

        r, e = linha
        return {
            "associacao_id": r.id,
            "evento_id": r.event_id,
            "observacao_id": r.price_observation_id,
            "veredito": r.veredito,
            "confianca": r.confianca,
            "regra": r.regra,
            "regra_versao": r.regra_versao,
            "justificativa": r.justificativa,
            "origem": r.origem,
            "execution_id": r.execution_id,
            "criado_em": r.criado_em,
            "evento_inicio": e.inicio,
            "evento_fim": e.fim,
            "subsistema": e.subsistema_codigo,
            "usina": e.usina_nome,
            "ons_id": e.ons_id,
            "energia_mwh": e.energia_restringida_mwh,
        }

    def obter(self, associacao_id: str) -> AssociacaoEventoPreco | None:
        linha = self.s.get(Reconciliation, associacao_id)
        if linha is None:
            return None
        evidencias = [
            EvidenciaAssociacao(
                tipo=__import__(
                    "app.domain.enums", fromlist=["EvidenceType"]
                ).EvidenceType(ev.tipo),
                resultado=__import__(
                    "app.domain.enums", fromlist=["EvidenceResult"]
                ).EvidenceResult(ev.resultado),
                obrigatoria=ev.obrigatoria,
                mensagem=ev.mensagem,
                campo_evento=ev.campo_evento,
                valor_evento=ev.valor_evento,
                campo_preco=ev.campo_preco,
                valor_preco=ev.valor_preco,
                ordem=ev.ordem,
            )
            for ev in linha.evidencias
        ]
        return AssociacaoEventoPreco(
            associacao_id=linha.id,
            evento_id=linha.event_id,
            observacao_id=linha.price_observation_id,
            regra=linha.regra,
            origem=_ORIGEM_DE_CODIGO[linha.origem],
            veredito=AssociationVerdict(linha.veredito),
            confianca=__import__(
                "app.domain.enums", fromlist=["Confidence"]
            ).Confidence(linha.confianca),
            regra_versao=linha.regra_versao,
            justificativa=linha.justificativa,
            evidencias=tuple(evidencias),
            execution_id=linha.execution_id,
        )

    def evidencias(self, associacao_id: str) -> list[EvidenceAssociation]:
        return list(
            self.s.execute(
                select(EvidenceAssociation)
                .where(EvidenceAssociation.reconciliation_id == associacao_id)
                .order_by(EvidenceAssociation.ordem)
            )
            .scalars()
            .all()
        )

    def resumo(self) -> dict[str, int]:
        linhas = self.s.execute(
            select(Reconciliation.veredito, func.count()).group_by(
                Reconciliation.veredito
            )
        ).all()
        return {veredito: int(qtd) for veredito, qtd in linhas}


class EvidenciaRepository:
    """Persistência de evidências de uma associação."""

    def __init__(self, session: Session) -> None:
        self.s = session

    def adicionar(self, associacao_id: str, evidencia: EvidenciaAssociacao) -> None:
        self.s.add(
            EvidenceAssociation(
                id=f"{associacao_id}:{evidencia.tipo.value}",
                reconciliation_id=associacao_id,
                tipo=evidencia.tipo.value,
                resultado=evidencia.resultado.value,
                obrigatoria=evidencia.obrigatoria,
                campo_evento=evidencia.campo_evento,
                valor_evento=evidencia.valor_evento,
                campo_preco=evidencia.campo_preco,
                valor_preco=evidencia.valor_preco,
                mensagem=evidencia.mensagem,
                ordem=evidencia.ordem,
            )
        )
