"""0006 — Ingestao, artefato bruto, execucao e diagnostico.

Cria a cadeia de rastreabilidade da ingestao: `ingestion` -> `raw_artifact` e os
diagnosticos de validacao. `execution` unifica o acompanhamento de processamento.

Revisao ID: 0006_ingestion_and_artifact
Revisa: 0005_identity_and_audit
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_ingestion_and_artifact"
down_revision = "0005_identity_and_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "execution",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("estado", sa.String(28), nullable=False, server_default="QUEUED"),
        sa.Column("iniciado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("concluido_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duracao_ms", sa.Integer(), nullable=True),
        sa.Column("correlation_id", sa.String(64), nullable=True),
        sa.Column("criado_por", sa.String(64), sa.ForeignKey("user.id"), nullable=True),
        sa.Column("parametros", JSONB(), nullable=False, server_default="{}"),
        sa.Column("resultado", JSONB(), nullable=False, server_default="{}"),
        sa.Column("erro", sa.Text(), nullable=True),
        sa.Column(
            "reprocessavel", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.CheckConstraint(
            "tipo IN ('INGESTION','RECONCILIATION','CALCULATION','EXPORT')",
            name="ck_execution_tipo_valido",
        ),
        sa.CheckConstraint(
            "estado IN ('QUEUED','RUNNING','COMPLETED','COMPLETED_WITH_ERRORS',"
            "'FAILED','CANCELLED')",
            name="ck_execution_estado_valido",
        ),
    )
    op.create_index("ix_execution_tipo_iniciado", "execution", ["tipo", "iniciado_em"])
    op.create_index("ix_execution_estado", "execution", ["estado"])

    op.create_table(
        "ingestion",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("source.id"), nullable=False),
        sa.Column("dataset", sa.String(120), nullable=False),
        sa.Column("modo", sa.String(16), nullable=False, server_default="IDEMPOTENT"),
        sa.Column("estado", sa.String(28), nullable=False, server_default="QUEUED"),
        sa.Column("periodo_inicio", sa.DateTime(timezone=True), nullable=True),
        sa.Column("periodo_fim", sa.DateTime(timezone=True), nullable=True),
        sa.Column("iniciado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("concluido_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duracao_ms", sa.Integer(), nullable=True),
        sa.Column("registros_lidos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("registros_validos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("registros_rejeitados", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("registros_duplicados", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("artefato_id", sa.String(64), nullable=True),
        sa.Column("execution_id", sa.String(64), nullable=True),
        sa.Column("mensagem", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "estado IN ('QUEUED','RUNNING','COMPLETED','COMPLETED_WITH_ERRORS',"
            "'DUPLICATE','FAILED','CANCELLED')",
            name="ck_ingestion_estado_valido",
        ),
        sa.CheckConstraint(
            "modo IN ('IDEMPOTENT','REPROCESS','FORCE')", name="ck_ingestion_modo_valido"
        ),
        sa.CheckConstraint("registros_lidos >= 0", name="ck_ingestion_lidos"),
        sa.CheckConstraint("registros_validos >= 0", name="ck_ingestion_validos"),
        sa.CheckConstraint("registros_rejeitados >= 0", name="ck_ingestion_rejeitados"),
        sa.CheckConstraint(
            "registros_duplicados >= 0", name="ck_ingestion_duplicados"
        ),
    )
    op.create_index("ix_ingestion_source_iniciado", "ingestion", ["source_id", "iniciado_em"])
    op.create_index("ix_ingestion_estado", "ingestion", ["estado"])

    op.create_table(
        "raw_artifact",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "ingestion_id", sa.String(64), sa.ForeignKey("ingestion.id"), nullable=False
        ),
        sa.Column("nome_arquivo", sa.String(255), nullable=False),
        sa.Column("url_origem", sa.Text(), nullable=False),
        sa.Column("tamanho_bytes", sa.Integer(), nullable=False),
        sa.Column("hash_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "content_type",
            sa.String(100),
            nullable=False,
            server_default="application/octet-stream",
        ),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("etag", sa.String(128), nullable=True),
        sa.Column("last_modified_origem", sa.DateTime(timezone=True), nullable=True),
        sa.Column("coletado_em", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("tamanho_bytes >= 0", name="ck_raw_artifact_tamanho"),
    )
    op.create_index("ix_raw_artifact_ingestion", "raw_artifact", ["ingestion_id"])

    op.create_table(
        "validation_diagnostic",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "ingestion_id",
            sa.String(64),
            sa.ForeignKey("ingestion.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("entidade", sa.String(16), nullable=False),
        sa.Column("linha", sa.Integer(), nullable=True),
        sa.Column("campo", sa.String(64), nullable=True),
        sa.Column("codigo", sa.String(48), nullable=False),
        sa.Column("severidade", sa.String(8), nullable=False),
        sa.Column("mensagem", sa.Text(), nullable=False),
        sa.Column("valor_bruto", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "severidade IN ('ERROR','WARNING','INFO')",
            name="ck_validation_diagnostic_severidade",
        ),
        sa.CheckConstraint(
            "linha IS NULL OR linha >= 1", name="ck_validation_diagnostic_linha"
        ),
    )
    op.create_index(
        "ix_diagnostic_ingestion", "validation_diagnostic", ["ingestion_id", "severidade"]
    )

    # Vinculo dos dados ingeridos com a ingestao que os originou.
    op.create_foreign_key(
        "fk_event_ingestion", "event", "ingestion", ["ingestion_id"], ["id"]
    )
    op.create_foreign_key(
        "fk_price_observation_ingestion",
        "price_observation",
        "ingestion",
        ["ingestion_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_reconciliation_execution_ref",
        "reconciliation",
        "execution",
        ["execution_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_reconciliation_execution_ref", "reconciliation", type_="foreignkey")
    op.drop_constraint("fk_price_observation_ingestion", "price_observation", type_="foreignkey")
    op.drop_constraint("fk_event_ingestion", "event", type_="foreignkey")

    op.drop_index("ix_diagnostic_ingestion", table_name="validation_diagnostic")
    op.drop_table("validation_diagnostic")
    op.drop_index("ix_raw_artifact_ingestion", table_name="raw_artifact")
    op.drop_table("raw_artifact")
    op.drop_index("ix_ingestion_estado", table_name="ingestion")
    op.drop_index("ix_ingestion_source_iniciado", table_name="ingestion")
    op.drop_table("ingestion")
    op.drop_index("ix_execution_estado", table_name="execution")
    op.drop_index("ix_execution_tipo_iniciado", table_name="execution")
    op.drop_table("execution")
