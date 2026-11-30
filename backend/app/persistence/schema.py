"""Metamodelo SQLAlchemy do FlexCurtail.

Define as tabelas que as migrations Alembic constroem. Em Fase 0 o metamodelo
existe para gerar o DDL e validar constraints; os repositorios SQLAlchemy completos
entram na Fase 2.

Convencoes:
  - Timestamps sempre TIMESTAMPTZ.
  - Dinheiro e energia sempre NUMERIC com precisao explicita.
  - `origem` em toda tabela de dados, para isolamento real/sintetico.
  - Nenhum CHECK de sinal em preco (correcao C1).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

__all__ = ["Base", "metadata", "tabelas_esperadas"]

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    # `ck` passa o nome adiante sem prefixar: todas as CheckConstraints do projeto
    # já são nomeadas explicitamente (ck_<tabela>_<regra>). Prefixar de novo
    # produziria nomes duplicados como `ck_x_ck_x_y` e quebraria drop_constraint.
    "ck": "%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _origem_col() -> Mapped[str]:
    return mapped_column(String(12), nullable=False)


class Source(Base):
    """Fonte de dados declarada (`fonte_base` na fundacao)."""

    __tablename__ = "source"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False, default="FILE")
    url: Mapped[str] = mapped_column(Text, nullable=False)
    versao: Mapped[str] = mapped_column(String(32), nullable=False)
    data_coleta: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    origem: Mapped[str] = _origem_col()
    disponivel: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ultima_coleta_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # --- Estado operacional MEDIDO (migration 0013) ---------------------
    # Substitui a suposicao fixa do seed. Preenchido por verificacao datada.
    estado: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default="UNAVAILABLE"
    )
    estado_motivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    verificado_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    schema_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dados_ate: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    metadados_modificados_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    endpoint_efetivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("origem IN ('REAL','SYNTHETIC')", name="origem_valida"),
        CheckConstraint(
            "estado IN ('AVAILABLE','DEGRADED','BLOCKED_AUTH','NETWORK_ERROR',"
            "'SCHEMA_CHANGED','STALE','NOT_CONFIGURED','UNAVAILABLE')",
            name="estado_valido",
        ),
    )


class SourceVersion(Base):
    """Versao de esquema detectada para uma fonte."""

    __tablename__ = "source_version"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("source.id", ondelete="CASCADE"), nullable=False
    )
    versao: Mapped[str] = mapped_column(String(32), nullable=False)
    schema_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    campos: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=list)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("source_id", "versao", name="uq_source_version_source_versao"),
        Index("ix_source_version_source", "source_id"),
    )


class Ingestion(Base):
    """Execucao de ingestao de um conjunto de dados."""

    __tablename__ = "ingestion"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("source.id"), nullable=False
    )
    dataset: Mapped[str] = mapped_column(String(120), nullable=False)
    modo: Mapped[str] = mapped_column(String(16), nullable=False, default="IDEMPOTENT")
    estado: Mapped[str] = mapped_column(String(28), nullable=False, default="QUEUED")
    periodo_inicio: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    periodo_fim: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    iniciado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    concluido_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duracao_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    registros_lidos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    registros_validos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    registros_rejeitados: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    registros_duplicados: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    artefato_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    execution_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mensagem: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "estado IN ('QUEUED','RUNNING','COMPLETED','COMPLETED_WITH_ERRORS',"
            "'DUPLICATE','FAILED','CANCELLED')",
            name="estado_valido",
        ),
        CheckConstraint(
            "modo IN ('IDEMPOTENT','REPROCESS','FORCE')", name="modo_valido"
        ),
        CheckConstraint("registros_lidos >= 0", name="lidos_nao_negativo"),
        CheckConstraint("registros_validos >= 0", name="validos_nao_negativo"),
        CheckConstraint("registros_rejeitados >= 0", name="rejeitados_nao_negativo"),
        Index("ix_ingestion_source_iniciado", "source_id", "iniciado_em"),
        Index("ix_ingestion_estado", "estado"),
    )


class RawArtifact(Base):
    """Artefato original preservado. Imutavel."""

    __tablename__ = "raw_artifact"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ingestion_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion.id"), nullable=False
    )
    nome_arquivo: Mapped[str] = mapped_column(String(255), nullable=False)
    url_origem: Mapped[str] = mapped_column(Text, nullable=False)
    tamanho_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    hash_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(
        String(100), nullable=False, default="application/octet-stream"
    )
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    etag: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_modified_origem: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    coletado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("tamanho_bytes >= 0", name="tamanho_nao_negativo"),
        Index("ix_raw_artifact_ingestion", "ingestion_id"),
    )


class Event(Base):
    """Registro de restricao de geracao (constrained-off)."""

    __tablename__ = "event"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("source.id"), nullable=False
    )
    # Coluna herdada da migration 0001 (NOT NULL, sem default). Sem ela no ORM,
    # todo INSERT falha com NotNullViolation.
    unidade_energia: Mapped[str] = mapped_column(
        String(16), nullable=False, default="MWh"
    )
    subsistema_codigo: Mapped[str | None] = mapped_column(String(2), nullable=True)
    subsistema_nome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    estado_sigla: Mapped[str | None] = mapped_column(String(2), nullable=True)
    usina_nome: Mapped[str | None] = mapped_column(String(160), nullable=True)
    ons_id: Mapped[str] = mapped_column(String(32), nullable=False)
    ceg: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ponto_conexao_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agente_operador: Mapped[str | None] = mapped_column(String(120), nullable=True)

    inicio: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fim: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duracao_horas: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)

    potencia_geracao_mwmed: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )
    potencia_limitada_mwmed: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )
    potencia_disponibilidade_mwmed: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )
    potencia_referencia_mwmed: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )
    potencia_referencia_final_mwmed: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )

    energia_restringida_mwh: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )
    gnra_fonte_mwh: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    gnra_calculada_mwh: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )

    motivo: Mapped[str] = mapped_column(String(8), nullable=False, default="UNKNOWN")
    origem_restricao: Mapped[str | None] = mapped_column(String(8), nullable=True)
    descricao_restricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    minutos_rel: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    minutos_cnf: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    minutos_ene: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    minutos_total: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    origem: Mapped[str] = _origem_col()
    versao_registro: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    hash_artefato: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ingestion_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("ingestion.id"), nullable=True
    )
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("fim > inicio", name="fim_apos_inicio"),
        CheckConstraint("duracao_horas > 0", name="duracao_positiva"),
        CheckConstraint(
            "energia_restringida_mwh IS NULL OR energia_restringida_mwh >= 0",
            name="energia_nao_negativa",
        ),
        CheckConstraint(
            "gnra_fonte_mwh IS NULL OR gnra_fonte_mwh >= 0", name="gnra_fonte_nao_negativa"
        ),
        CheckConstraint(
            "gnra_calculada_mwh IS NULL OR gnra_calculada_mwh >= 0",
            name="gnra_calculada_nao_negativa",
        ),
        CheckConstraint(
            "subsistema_codigo IS NULL OR subsistema_codigo IN ('N','NE','S','SE')",
            name="subsistema_valido",
        ),
        CheckConstraint(
            "motivo IN ('REL','CNF','ENE','PAR','UNKNOWN')", name="motivo_valido",
        ),
        CheckConstraint("origem IN ('REAL','SYNTHETIC')", name="origem_valida"),
        CheckConstraint("versao_registro >= 1", name="versao_positiva"),
        UniqueConstraint("source_id", "ons_id", "inicio", name="uq_event_natural"),
        Index("ix_event_subsistema_inicio", "subsistema_codigo", "inicio"),
        Index("ix_event_ons_inicio", "ons_id", "inicio"),
        Index("ix_event_inicio", "inicio"),
        Index("ix_event_keyset", "inicio", "id"),
    )


class PriceObservation(Base):
    """Observacao de preco de referencia.

    CORRECAO C1: nao existe CHECK de sinal em `preco`. CMO negativo e valido.
    """

    __tablename__ = "price_observation"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("source.id"), nullable=False
    )
    # `submercado` existe desde a migration 0001 (NOT NULL). É redundante com
    # `subsistema_codigo`, mas o schema histórico a exige; preenchemos com o
    # mesmo valor para não divergir.
    submercado: Mapped[str] = mapped_column(String(40), nullable=False)
    subsistema_codigo: Mapped[str | None] = mapped_column(String(2), nullable=True)
    tipo_preco: Mapped[str] = mapped_column(String(8), nullable=False, default="CMO")
    inicio: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fim: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duracao_horas: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    preco: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    valor_bruto: Mapped[str | None] = mapped_column(Text, nullable=True)
    unidade_preco: Mapped[str] = mapped_column(String(16), nullable=False)
    origem: Mapped[str] = _origem_col()
    versao_registro: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    hash_artefato: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ingestion_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("ingestion.id"), nullable=True
    )
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("fim > inicio", name="fim_apos_inicio"),
        CheckConstraint("duracao_horas > 0", name="duracao_positiva"),
        # NENHUM check de sinal em preco — correcao C1.
        CheckConstraint(
            "subsistema_codigo IS NULL OR subsistema_codigo IN ('N','NE','S','SE')",
            name="subsistema_valido",
        ),
        CheckConstraint("tipo_preco IN ('CMO','PLD','OTHER')", name="tipo_preco_valido"),
        CheckConstraint(
            "unidade_preco IN ('BRL/MWh')", name="unidade_preco_valida"
        ),
        CheckConstraint("origem IN ('REAL','SYNTHETIC')", name="origem_valida"),
        UniqueConstraint(
            "source_id",
            "subsistema_codigo",
            "tipo_preco",
            "inicio",
            name="uq_price_natural",
        ),
        Index("ix_price_subsistema_inicio", "subsistema_codigo", "tipo_preco", "inicio"),
        Index("ix_price_inicio", "inicio"),
    )


class Reconciliation(Base):
    """Associacao evento x preco com veredito."""

    __tablename__ = "reconciliation"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("event.id", ondelete="CASCADE"), nullable=False
    )
    price_observation_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("price_observation.id"), nullable=True
    )
    veredito: Mapped[str] = mapped_column(String(28), nullable=False)
    confianca: Mapped[str] = mapped_column(String(8), nullable=False)
    regra: Mapped[str] = mapped_column(String(16), nullable=False)
    regra_versao: Mapped[str] = mapped_column(String(16), nullable=False)
    justificativa: Mapped[str] = mapped_column(Text, nullable=False)
    ambiguidade: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    origem: Mapped[str] = _origem_col()
    execution_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # Relacionamento usável pelo repositório (`linha.evidencias`). `lazy="selectin"`
    # evita N+1 ao listar associações com suas evidências.
    evidencias: Mapped[list[EvidenceAssociation]] = relationship(
        back_populates="reconciliation",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="EvidenceAssociation.ordem",
    )

    __table_args__ = (
        CheckConstraint(
            "veredito IN ('ASSOCIATED','NO_MATCH','INCOMPATIBLE',"
            "'INSUFFICIENT_INFORMATION','SYNTHETIC')",
            name="veredito_valido",
        ),
        CheckConstraint("confianca IN ('HIGH','MEDIUM','LOW')", name="confianca_valida"),
        CheckConstraint("origem IN ('REAL','SYNTHETIC')", name="origem_valida"),
        # ASSOCIATED exige observacao de preco concreta.
        CheckConstraint(
            "veredito <> 'ASSOCIATED' OR price_observation_id IS NOT NULL",
            name="associated_exige_preco",
        ),
        UniqueConstraint(
            "event_id", "price_observation_id", "regra_versao", name="uq_reconciliation"
        ),
        Index("ix_reconciliation_veredito", "veredito"),
        Index("ix_reconciliation_execution", "execution_id"),
    )


class EvidenceAssociation(Base):
    """Evidencia individualizada e persistivel de uma associacao."""

    __tablename__ = "evidence_association"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    reconciliation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reconciliation.id", ondelete="CASCADE"), nullable=False
    )
    tipo: Mapped[str] = mapped_column(String(16), nullable=False)
    resultado: Mapped[str] = mapped_column(String(8), nullable=False)
    obrigatoria: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    campo_evento: Mapped[str | None] = mapped_column(String(64), nullable=True)
    valor_evento: Mapped[str | None] = mapped_column(Text, nullable=True)
    campo_preco: Mapped[str | None] = mapped_column(String(64), nullable=True)
    valor_preco: Mapped[str | None] = mapped_column(Text, nullable=True)
    mensagem: Mapped[str] = mapped_column(Text, nullable=False)
    ordem: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    reconciliation: Mapped[Reconciliation] = relationship(
        back_populates="evidencias"
    )

    __table_args__ = (
        CheckConstraint(
            "tipo IN ('IDENTIFIER','PERIOD','UNIT','SEMANTICS','DATA')",
            name="tipo_valido",
        ),
        CheckConstraint("resultado IN ('PASS','FAIL','WARN')", name="resultado_valido"),
        CheckConstraint("ordem >= 0", name="ordem_nao_negativa"),
        Index("ix_evidence_reconciliation", "reconciliation_id", "ordem"),
    )


class Scenario(Base):
    """Cenario parametrico com snapshot imutavel."""

    __tablename__ = "scenario"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nome: Mapped[str] = mapped_column(String(80), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    reconciliation_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("reconciliation.id"), nullable=True
    )
    percentual_alocado: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)

    snapshot_energia_mwh: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )
    snapshot_preco_brl_mwh: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6), nullable=True
    )
    snapshot_valor_referencia: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 2), nullable=True
    )
    snapshot_evento_versao: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_preco_versao: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    versao: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    origem: Mapped[str] = _origem_col()
    criado_por: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("user.id"), nullable=True
    )
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "percentual_alocado BETWEEN 0 AND 100", name="percentual_no_intervalo"
        ),
        CheckConstraint("origem IN ('REAL','SYNTHETIC')", name="origem_valida"),
        CheckConstraint("versao >= 1", name="versao_positiva"),
        Index("ix_scenario_reconciliation", "reconciliation_id"),
    )


class Calculation(Base):
    """Execucao do motor deterministico."""

    __tablename__ = "calculation"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("event.id"), nullable=False
    )
    reconciliation_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("reconciliation.id"), nullable=True
    )
    scenario_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("scenario.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(28), nullable=False)
    valor_referencia: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 2), nullable=True
    )
    valor_alocado: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), nullable=True)
    unidade_resultado: Mapped[str] = mapped_column(
        String(8), nullable=False, default="BRL"
    )
    versao_regras: Mapped[str] = mapped_column(String(16), nullable=False)
    # Colunas herdadas da migration 0001 (NOT NULL, sem default). A memória de
    # cálculo canônica vive em `calculation_memory`; estas guardam o snapshot
    # serializado que a 0001 exigia.
    entradas: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    limitacoes: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    origem: Mapped[str] = _origem_col()
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('OBSERVED','NORMALIZED','CALCULATED','HYPOTHETICAL',"
            "'INSUFFICIENT_DATA','EXTERNAL_VALIDATION_REQUIRED')",
            name="status_valido",
        ),
        CheckConstraint(
            "status <> 'CALCULATED' OR valor_referencia IS NOT NULL",
            name="calculated_exige_valor",
        ),
        CheckConstraint(
            "status <> 'INSUFFICIENT_DATA' OR valor_referencia IS NULL",
            name="insuficiente_sem_valor",
        ),
        CheckConstraint("origem IN ('REAL','SYNTHETIC')", name="origem_valida"),
        Index("ix_calculation_event", "event_id"),
        Index("ix_calculation_status", "status"),
    )


class CalculationMemory(Base):
    """Memoria de calculo com hash verificavel."""

    __tablename__ = "calculation_memory"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    calculation_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("calculation.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    formula: Mapped[str] = mapped_column(Text, nullable=False)
    entradas: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    intermediarios: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict[str, object])
    unidades: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict[str, object])
    fontes: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict[str, object])
    limitacoes: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=list)
    versao_regras: Mapped[str] = mapped_column(String(16), nullable=False)
    hash_memoria: Mapped[str] = mapped_column(String(64), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Execution(Base):
    """Execucao rastreavel (ingestao, reconciliacao, calculo, exportacao)."""

    __tablename__ = "execution"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    estado: Mapped[str] = mapped_column(String(28), nullable=False, default="QUEUED")
    iniciado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    concluido_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duracao_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    criado_por: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("user.id"), nullable=True
    )
    parametros: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict[str, object])
    resultado: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict[str, object])
    erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    reprocessavel: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (
        CheckConstraint(
            "tipo IN ('INGESTION','RECONCILIATION','CALCULATION','EXPORT')",
            name="tipo_valido",
        ),
        CheckConstraint(
            "estado IN ('QUEUED','RUNNING','COMPLETED','COMPLETED_WITH_ERRORS',"
            "'FAILED','CANCELLED')",
            name="estado_valido",
        ),
        Index("ix_execution_tipo_iniciado", "tipo", "iniciado_em"),
        Index("ix_execution_estado", "estado"),
    )


class ValidationDiagnostic(Base):
    """Diagnostico de validacao de uma ingestao."""

    __tablename__ = "validation_diagnostic"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ingestion_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion.id", ondelete="CASCADE"), nullable=False
    )
    entidade: Mapped[str] = mapped_column(String(16), nullable=False)
    linha: Mapped[int | None] = mapped_column(Integer, nullable=True)
    campo: Mapped[str | None] = mapped_column(String(64), nullable=True)
    codigo: Mapped[str] = mapped_column(String(48), nullable=False)
    severidade: Mapped[str] = mapped_column(String(8), nullable=False)
    mensagem: Mapped[str] = mapped_column(Text, nullable=False)
    valor_bruto: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "severidade IN ('ERROR','WARNING','INFO')", name="severidade_valida"
        ),
        CheckConstraint("linha IS NULL OR linha >= 1", name="linha_positiva"),
        Index("ix_diagnostic_ingestion", "ingestion_id", "severidade"),
    )


class User(Base):
    """Usuario da plataforma."""

    __tablename__ = "user"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    senha_hash: Mapped[str] = mapped_column(Text, nullable=False)
    papel: Mapped[str] = mapped_column(String(16), nullable=False, default="VIEWER")
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    ultimo_login_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "papel IN ('VIEWER','ANALYST','AUDITOR','ADMIN')", name="papel_valido"
        ),
    )


class AuditEvent(Base):
    """Trilha de auditoria append-only com hash encadeado.

    `sequencia` é a ordem persistente de registro, atribuída por SEQUENCE e
    autenticada pelo hash. Não se infere ordem por `ocorrido_em` nem por `id`.
    """

    __tablename__ = "audit_event"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sequencia: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        unique=True,
    )
    ocorrido_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    user_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("user.id"), nullable=True
    )
    acao: Mapped[str] = mapped_column(String(32), nullable=False)
    entidade_tipo: Mapped[str] = mapped_column(String(48), nullable=False)
    entidade_id: Mapped[str] = mapped_column(String(64), nullable=False)
    antes: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    depois: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    execution_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    hash_anterior: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hash_atual: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        CheckConstraint("sequencia >= 1", name="sequencia_positiva"),
        Index("ix_audit_ocorrido", "ocorrido_em"),
        Index("ix_audit_entidade", "entidade_tipo", "entidade_id"),
        Index("ix_audit_execution", "execution_id"),
        Index("ix_audit_event_sequencia", "sequencia"),
    )


class AuditChainState(Base):
    """Cabeça confirmada da hash chain — um registro por cadeia.

    Existe para serializar escritores: o registro de um evento faz
    `SELECT ... FOR UPDATE` nesta linha, de modo que duas transações concorrentes
    não leiam a mesma cabeça. Sem isso, SEQUENCE + UNIQUE não impediria bifurcação,
    porque `nextval()` não é transacional nem ordena commits.
    """

    __tablename__ = "audit_chain_state"

    chain_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_sequencia: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0
    )
    last_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("last_sequencia >= 0", name="ck_chain_state_sequencia"),
        CheckConstraint(
            "(last_sequencia = 0) = (last_hash IS NULL)",
            name="ck_chain_state_coerente",
        ),
    )


class SourceCheck(Base):
    """Resultado de uma verificacao de fonte, com evidencia datada.

    Append-only por natureza: cada linha e a prova de um check executado. A fonte
    guarda apenas o ultimo estado; esta tabela guarda o historico.
    """

    __tablename__ = "source_check"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("source.id", ondelete="CASCADE"), nullable=False
    )
    estado: Mapped[str] = mapped_column(String(24), nullable=False)
    motivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    endpoint: Mapped[str | None] = mapped_column(Text, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    bytes_recebidos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schema_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dados_ate: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    executado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    duracao_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detalhe: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "estado IN ('AVAILABLE','DEGRADED','BLOCKED_AUTH','NETWORK_ERROR',"
            "'SCHEMA_CHANGED','STALE','NOT_CONFIGURED','UNAVAILABLE')",
            name="estado_valido",
        ),
        Index("ix_source_check_fonte", "source_id", "executado_em"),
    )


class SourceResource(Base):
    """Recurso descoberto no catalogo da fonte.

    Para CKAN: um resource por dataset/ano. Para MCP: um dataset por contrato.
    A descoberta e automatizada por API — nenhum identificador fica em codigo.
    """

    __tablename__ = "source_resource"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("source.id", ondelete="CASCADE"), nullable=False
    )
    dataset: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    nome: Mapped[str | None] = mapped_column(String(240), nullable=True)
    formato: Mapped[str | None] = mapped_column(String(24), nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    datastore_ativo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    schema_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    licenca: Mapped[str | None] = mapped_column(String(120), nullable=True)
    package_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    metadados_modificados_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    descoberto_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    detalhe: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        Index("ix_source_resource_fonte_dataset", "source_id", "dataset"),
        Index("uq_source_resource_id", "source_id", "resource_id", unique=True),
    )


class GeminiAnalysis(Base):
    """Registro de uma análise do Gemini Analyst.

    ## Por que tabela própria

    Análise de IA é **interpretação**, não fato reconciliado. Misturá-la com
    `reconciliation` ou `audit_event` contaminaria a trilha de auditoria com
    conteúdo não determinístico — e a auditoria precisa continuar sendo prova
    de fatos.

    Esta tabela guarda o histórico de análises, o consumo de tokens e o
    resultado. Nada aqui altera os registros oficiais.

    ## Append-only na prática

    Uma análise nunca é sobrescrita: cada execução cria uma linha nova. O cache
    funciona por `assinatura` — o hash do conteúdo analisado. Se a associação
    ou as evidências mudarem, a assinatura muda e uma nova análise é gerada.
    """

    __tablename__ = "gemini_analysis"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    associacao_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reconciliation.id", ondelete="CASCADE"),
        nullable=False,
    )
    evento_id: Mapped[str] = mapped_column(String(64), nullable=False)
    solicitante_id: Mapped[str] = mapped_column(String(64), nullable=False)

    #: SHA-256 do conteúdo analisado (veredito + confiança + justificativa +
    #: evidências). É a chave do cache e a prova de que a análise corresponde
    #: ao estado atual dos dados.
    assinatura: Mapped[str] = mapped_column(String(64), nullable=False)

    modelo: Mapped[str] = mapped_column(String(64), nullable=False)
    versao_prompt: Mapped[str] = mapped_column(String(32), nullable=False)

    #: CONCLUIDA | CONFIGURACAO_AUSENTE | FALHA_PROVEDOR | QUOTA_EXCEDIDA |
    #: RESPOSTA_INVALIDA | LIMITE_EXCEDIDO | CIRCUITO_ABERTO
    estado: Mapped[str] = mapped_column(String(32), nullable=False)
    detalhe: Mapped[str | None] = mapped_column(Text, nullable=True)

    tokens_entrada: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_saida: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latencia_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    #: Resumo em coluna própria para permitir consulta sem carregar o JSON.
    resumo: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Conteúdo interpretativo completo, serializado em JSON.
    conteudo: Mapped[str | None] = mapped_column(Text, nullable=True)

    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        Index("ix_gemini_analysis_associacao", "associacao_id", "criado_em"),
        Index("ix_gemini_analysis_cache", "associacao_id", "assinatura", "estado"),
        Index("ix_gemini_analysis_solicitante", "solicitante_id", "criado_em"),
    )


class GeminiIntelligence(Base):
    """Registro de uma análise agregada do Gemini Intelligence.

    ## Por que tabela separada de `gemini_analysis`

    `gemini_analysis` responde "o que a IA disse sobre ESTA associação".
    `gemini_intelligence` responde "o que a IA disse sobre ESTE PERÍODO".

    São escopos diferentes: uma tem `associacao_id` como chave estrangeira, a
    outra tem janela temporal e subsistema. Misturá-las exigiria campos
    anuláveis em ambas e tornaria o cache ambíguo — a mesma assinatura de
    período não deve colidir com assinatura de associação.

    ## O que NÃO fica aqui

    Os números do agregado não são gravados como se fossem da IA. A coluna
    `agregado_json` guarda a apuração do motor no momento da análise, para que
    a interpretação seja reproduzível mesmo depois de o banco mudar.
    """

    __tablename__ = "gemini_intelligence"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    solicitante_id: Mapped[str] = mapped_column(String(64), nullable=False)

    #: Escopo da análise: janela e recorte. Juntos formam a identidade.
    escopo: Mapped[str] = mapped_column(String(160), nullable=False)
    de: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ate: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    subsistema: Mapped[str | None] = mapped_column(String(2), nullable=True)

    #: SHA-256 do agregado + versão do prompt. Chave do cache.
    assinatura: Mapped[str] = mapped_column(String(64), nullable=False)

    modelo: Mapped[str] = mapped_column(String(64), nullable=False)
    versao_prompt: Mapped[str] = mapped_column(String(32), nullable=False)

    estado: Mapped[str] = mapped_column(String(32), nullable=False)
    detalhe: Mapped[str | None] = mapped_column(Text, nullable=True)

    tokens_entrada: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_saida: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latencia_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    #: Apuração determinística no instante da análise (JSON). Prova de que a
    #: interpretação corresponde àqueles números, não aos atuais.
    agregado_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Conteúdo interpretativo (JSON).
    conteudo: Mapped[str | None] = mapped_column(Text, nullable=True)
    sintese: Mapped[str | None] = mapped_column(Text, nullable=True)

    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        Index("ix_gemini_intelligence_escopo", "escopo", "criado_em"),
        Index("ix_gemini_intelligence_cache", "assinatura", "estado"),
        Index("ix_gemini_intelligence_solicitante", "solicitante_id", "criado_em"),
    )


class CopilotConversation(Base):
    """Conversa do Gemini Copilot.

    ## Por que persistir

    A continuidade depende do histórico ("E no último mês?" só faz sentido com
    a pergunta anterior). Manter isso em memória do processo perderia a conversa
    a cada restart e não funcionaria com múltiplas instâncias.

    ## Isolamento

    `usuario_id` é a fronteira. Toda leitura filtra por ele — um usuário não
    alcança a conversa de outro nem sabendo o id. Há teste que verifica isso.
    """

    __tablename__ = "copilot_conversation"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    usuario_id: Mapped[str] = mapped_column(String(64), nullable=False)
    titulo: Mapped[str] = mapped_column(String(160), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        Index("ix_copilot_conversation_usuario", "usuario_id", "atualizado_em"),
    )


class CopilotMessage(Base):
    """Mensagem de uma conversa.

    Guarda o turno em formato neutro (papel + conteúdo + ferramentas usadas).
    O histórico enviado ao modelo é reconstruído a partir daqui — não guardamos
    payload cru da API, para não acoplar o banco ao formato do provedor.
    """

    __tablename__ = "copilot_message"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    conversa_id: Mapped[str] = mapped_column(
        String(80),
        ForeignKey("copilot_conversation.id", ondelete="CASCADE"),
        nullable=False,
    )
    #: 'user' | 'assistant'
    papel: Mapped[str] = mapped_column(String(16), nullable=False)
    conteudo: Mapped[str] = mapped_column(Text, nullable=False)
    #: Ferramentas usadas nesta resposta (JSON). Vazio para mensagem do usuário.
    ferramentas_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    tokens_entrada: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_saida: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        Index("ix_copilot_message_conversa", "conversa_id", "criado_em"),
    )


class Report(Base):
    """Relatório gerado.

    ## Por que persistir

    Um relatório é um **documento datado**. O número que ele mostra é o número
    que existia no momento da geração. Se o banco mudar depois, o relatório
    antigo não pode refletir os dados novos — senão deixa de ser registro e
    passa a ser uma consulta com carimbo de data falsa.

    Por isso `conteudo_json` guarda o relatório **inteiro e congelado**. A
    consulta de um relatório antigo devolve exatamente o que foi gerado.

    ## Isolamento

    `usuario_id` é a fronteira. Toda leitura filtra por ele.
    """

    __tablename__ = "report"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    usuario_id: Mapped[str] = mapped_column(String(64), nullable=False)

    tipo: Mapped[str] = mapped_column(String(24), nullable=False)
    titulo: Mapped[str] = mapped_column(String(200), nullable=False)

    #: Período de referência (não o de geração).
    periodo_de: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    periodo_ate: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    subsistema: Mapped[str | None] = mapped_column(String(2), nullable=True)

    #: SHA-256 dos parâmetros + dados. Permite detectar geração repetida.
    assinatura: Mapped[str] = mapped_column(String(64), nullable=False)

    versao_template: Mapped[str] = mapped_column(String(24), nullable=False)
    estado: Mapped[str] = mapped_column(String(24), nullable=False)
    detalhe: Mapped[str | None] = mapped_column(Text, nullable=True)

    #: Relatório completo, congelado no instante da geração (JSON).
    conteudo_json: Mapped[str] = mapped_column(Text, nullable=False)

    #: A interpretação por IA foi produzida?
    com_ia: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    modelo: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tokens_entrada: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_saida: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    gerado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        Index("ix_report_usuario", "usuario_id", "gerado_em"),
        Index("ix_report_tipo", "tipo", "gerado_em"),
    )


def tabelas_esperadas() -> set[str]:
    """Nomes de todas as tabelas que as migrations devem produzir."""
    return set(Base.metadata.tables.keys())


metadata = Base.metadata
