"""0007 — Memoria de calculo e versao de fonte.

Cria `calculation_memory` (memoria reproduzivel com hash verificavel) e
`source_version` (deteccao de mudanca de esquema na origem).

Revisao ID: 0007_memory_and_source_version
Revisa: 0006_ingestion_and_artifact
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007_memory_and_source_version"
down_revision = "0006_ingestion_and_artifact"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "calculation_memory",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "calculation_id",
            sa.String(64),
            sa.ForeignKey("calculation.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("formula", sa.Text(), nullable=False),
        sa.Column("entradas", JSONB(), nullable=False),
        sa.Column("intermediarios", JSONB(), nullable=False, server_default="{}"),
        sa.Column("unidades", JSONB(), nullable=False, server_default="{}"),
        sa.Column("fontes", JSONB(), nullable=False, server_default="{}"),
        sa.Column("limitacoes", JSONB(), nullable=False, server_default="[]"),
        sa.Column("versao_regras", sa.String(16), nullable=False),
        sa.Column("hash_memoria", sa.String(64), nullable=False),
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_calculation_memory_hash", "calculation_memory", ["hash_memoria"]
    )

    op.create_table(
        "source_version",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "source_id",
            sa.String(64),
            sa.ForeignKey("source.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("versao", sa.String(32), nullable=False),
        sa.Column("schema_hash", sa.String(64), nullable=False),
        sa.Column("campos", JSONB(), nullable=False, server_default="[]"),
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "source_id", "versao", name="uq_source_version_source_versao"
        ),
    )
    op.create_index("ix_source_version_source", "source_version", ["source_id"])


def downgrade() -> None:
    op.drop_index("ix_source_version_source", table_name="source_version")
    op.drop_table("source_version")
    op.drop_index("ix_calculation_memory_hash", table_name="calculation_memory")
    op.drop_table("calculation_memory")
