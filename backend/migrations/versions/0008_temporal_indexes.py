"""0008 — Indices de serie temporal.

Acrescenta os indices que sustentam os acessos dominantes do produto: consulta por
periodo, por subsistema+periodo e por execucao.

BRIN e usado em colunas de alta cardinalidade e ordem natural (timestamps), onde e
muito menor que B-tree e igualmente eficaz para varredura por faixa.

Revisao ID: 0008_temporal_indexes
Revisa: 0007_memory_and_source_version
"""

from __future__ import annotations

from alembic import op

revision = "0008_temporal_indexes"
down_revision = "0007_memory_and_source_version"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # BRIN para varredura por faixa de tempo em tabelas de serie.
    op.create_index(
        "ix_event_inicio_brin",
        "event",
        ["inicio"],
        postgresql_using="brin",
    )
    op.create_index(
        "ix_price_inicio_brin",
        "price_observation",
        ["inicio"],
        postgresql_using="brin",
    )

    # Indices parciais: so os eventos que efetivamente restringiram geracao.
    op.create_index(
        "ix_event_restricao_ativa",
        "event",
        ["subsistema_codigo", "inicio"],
        postgresql_where=__import__("sqlalchemy").text("energia_restringida_mwh > 0"),
    )

    # Rastreabilidade de ingestao por artefato.
    op.create_index(
        "ix_raw_artifact_hash", "raw_artifact", ["hash_sha256"]
    )
    op.create_index("ix_ingestion_execution", "ingestion", ["execution_id"])


def downgrade() -> None:
    op.drop_index("ix_ingestion_execution", table_name="ingestion")
    op.drop_index("ix_raw_artifact_hash", table_name="raw_artifact")
    op.drop_index("ix_event_restricao_ativa", table_name="event")
    op.drop_index("ix_price_inicio_brin", table_name="price_observation")
    op.drop_index("ix_event_inicio_brin", table_name="event")
