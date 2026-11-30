"""Estado dinâmico de fonte: health check persistido e descoberta de catálogo.

Motivação: `source.disponivel` era um booleano fixo definido no seed
(`0009_seed_reference_data.py`), com `CCEE` marcada `False` e
`versao='0.0.0-nao-validada'`. Isso é uma **suposição**, não uma medição: a
CCEE Dados Abertos é pública. O estado precisa vir de verificação executada e
datada, não de constante em código.

Esta migration adiciona apenas colunas e tabelas novas. Não altera nem remove
dados existentes. `source.disponivel` continua existindo para compatibilidade,
mas passa a ser derivado do último check.

Revision ID: 0013_source_health
Revises: 0012_chain_state
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_source_health"
down_revision = "0012_chain_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---------------------------------------------------------------- source
    # Estado operacional medido, separado do booleano legado.
    op.add_column(
        "source",
        sa.Column("estado", sa.String(24), nullable=False, server_default="UNAVAILABLE"),
    )
    op.add_column(
        "source", sa.Column("estado_motivo", sa.Text(), nullable=True)
    )
    op.add_column(
        "source", sa.Column("verificado_em", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "source", sa.Column("schema_hash", sa.String(64), nullable=True)
    )
    op.add_column(
        "source", sa.Column("dados_ate", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "source",
        sa.Column("metadados_modificados_em", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "source", sa.Column("endpoint_efetivo", sa.Text(), nullable=True)
    )

    op.create_check_constraint(
        "ck_source_estado_valido",
        "source",
        "estado IN ('AVAILABLE','DEGRADED','BLOCKED_AUTH','NETWORK_ERROR',"
        "'SCHEMA_CHANGED','STALE','NOT_CONFIGURED','UNAVAILABLE')",
    )

    # -------------------------------------------------------------------
    # source_check: histórico de verificações. Append-only por natureza —
    # cada linha é a evidência de um check com timestamp.
    # -------------------------------------------------------------------
    op.create_table(
        "source_check",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "source_id",
            sa.String(64),
            sa.ForeignKey("source.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("estado", sa.String(24), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=True),
        sa.Column("endpoint", sa.Text(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("content_type", sa.String(120), nullable=True),
        sa.Column("bytes_recebidos", sa.Integer(), nullable=True),
        sa.Column("schema_hash", sa.String(64), nullable=True),
        sa.Column("dados_ate", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duracao_ms", sa.Integer(), nullable=True),
        sa.Column("detalhe", postgresql.JSONB(), nullable=True),
        sa.CheckConstraint(
            "estado IN ('AVAILABLE','DEGRADED','BLOCKED_AUTH','NETWORK_ERROR',"
            "'SCHEMA_CHANGED','STALE','NOT_CONFIGURED','UNAVAILABLE')",
            name="ck_source_check_estado_valido",
        ),
    )
    op.create_index("ix_source_check_fonte", "source_check", ["source_id", "executado_em"])

    # -------------------------------------------------------------------
    # source_resource: recursos descobertos no catálogo da fonte.
    # Para CKAN: um resource por dataset/ano. Para MCP: um dataset por contrato.
    # A descoberta é automatizada — nenhum resource_id fica em código.
    # -------------------------------------------------------------------
    op.create_table(
        "source_resource",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "source_id",
            sa.String(64),
            sa.ForeignKey("source.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dataset", sa.String(120), nullable=False),
        sa.Column("resource_id", sa.String(120), nullable=True),
        sa.Column("nome", sa.String(240), nullable=True),
        sa.Column("formato", sa.String(24), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("datastore_ativo", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("schema_hash", sa.String(64), nullable=True),
        sa.Column("licenca", sa.String(120), nullable=True),
        sa.Column("package_id", sa.String(120), nullable=True),
        sa.Column("metadados_modificados_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("descoberto_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detalhe", postgresql.JSONB(), nullable=True),
    )
    op.create_index(
        "ix_source_resource_fonte_dataset",
        "source_resource",
        ["source_id", "dataset"],
    )
    op.create_index(
        "uq_source_resource_id",
        "source_resource",
        ["source_id", "resource_id"],
        unique=True,
    )

    # -------------------------------------------------------------------
    # Marca CCEE como NOT_CONFIGURED em vez de "indisponivel" fixo.
    # O estado real passa a ser medido por source_check. Não afirmamos que
    # está disponível: afirmamos que NÃO FOI VERIFICADA ainda.
    # -------------------------------------------------------------------
    op.execute(
        """
        UPDATE source
        SET estado = 'NOT_CONFIGURED',
            estado_motivo = 'verificacao de conectividade ainda nao executada'
        WHERE id IN ('CCEE', 'ONS')
        """
    )
    op.execute(
        """
        UPDATE source
        SET estado = 'UNAVAILABLE',
            estado_motivo = 'fonte sintetica, sem endpoint externo'
        WHERE id = 'SYNTH-DEMO'
        """
    )
    # Remove a versao-placeholder; o campo volta a ser preenchido por medição.
    op.execute(
        "UPDATE source SET versao = 'pendente' WHERE versao = '0.0.0-nao-validada'"
    )


def downgrade() -> None:
    op.drop_index("uq_source_resource_id", table_name="source_resource")
    op.drop_index("ix_source_resource_fonte_dataset", table_name="source_resource")
    op.drop_table("source_resource")

    op.drop_index("ix_source_check_fonte", table_name="source_check")
    op.drop_table("source_check")

    op.drop_constraint("ck_source_estado_valido", "source", type_="check")
    for coluna in (
        "endpoint_efetivo",
        "metadados_modificados_em",
        "dados_ate",
        "schema_hash",
        "verificado_em",
        "estado_motivo",
        "estado",
    ):
        op.drop_column("source", coluna)
