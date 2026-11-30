"""Gemini Intelligence: tabela de análises agregadas.

Motivação: o Analyst interpreta UMA associação; o Intelligence interpreta um
PERÍODO. São escopos diferentes, e misturá-los exigiria campos anuláveis em
ambas as tabelas e tornaria o cache ambíguo.

Esta migration **só cria** uma tabela nova. Não altera, não remove e não
converte dados existentes.

Revision ID: 0015_gemini_intelligence
Revises: 0014_gemini_analysis
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015_gemini_intelligence"
down_revision = "0014_gemini_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gemini_intelligence",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("solicitante_id", sa.String(64), nullable=False),
        # Escopo: janela temporal + recorte. Juntos identificam a análise.
        sa.Column("escopo", sa.String(160), nullable=False),
        sa.Column("de", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ate", sa.DateTime(timezone=True), nullable=True),
        sa.Column("subsistema", sa.String(2), nullable=True),
        # Hash do agregado + versão do prompt: chave do cache.
        sa.Column("assinatura", sa.String(64), nullable=False),
        sa.Column("modelo", sa.String(64), nullable=False),
        sa.Column("versao_prompt", sa.String(32), nullable=False),
        sa.Column("estado", sa.String(32), nullable=False),
        sa.Column("detalhe", sa.Text(), nullable=True),
        sa.Column("tokens_entrada", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_saida", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latencia_ms", sa.Integer(), nullable=False, server_default="0"),
        # Apuração do motor no instante da análise — prova de correspondência.
        sa.Column("agregado_json", sa.Text(), nullable=True),
        sa.Column("conteudo", sa.Text(), nullable=True),
        sa.Column("sintese", sa.Text(), nullable=True),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index(
        "ix_gemini_intelligence_escopo",
        "gemini_intelligence",
        ["escopo", "criado_em"],
    )
    op.create_index(
        "ix_gemini_intelligence_cache",
        "gemini_intelligence",
        ["assinatura", "estado"],
    )
    op.create_index(
        "ix_gemini_intelligence_solicitante",
        "gemini_intelligence",
        ["solicitante_id", "criado_em"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_gemini_intelligence_solicitante", table_name="gemini_intelligence"
    )
    op.drop_index("ix_gemini_intelligence_cache", table_name="gemini_intelligence")
    op.drop_index("ix_gemini_intelligence_escopo", table_name="gemini_intelligence")
    op.drop_table("gemini_intelligence")
