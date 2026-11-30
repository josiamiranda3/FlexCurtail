"""Gemini Analyst: tabela de análises inteligentes.

Motivação: a análise de IA é **interpretação**, não fato reconciliado. Ela
precisa de histórico e rastreabilidade próprios, sem tocar em
`reconciliation`, `evidence_association`, `calculation` ou `audit_event` —
a trilha de auditoria continua sendo prova de fatos determinísticos.

Esta migration **só cria** uma tabela nova. Não altera, não remove e não
converte nenhum dado existente. Não há `downgrade` destrutivo de dados de
negócio: o drop afeta apenas a tabela de análises, que é derivada.

Revision ID: 0014_gemini_analysis
Revises: 0013_source_health
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0014_gemini_analysis"
down_revision = "0013_source_health"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gemini_analysis",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column(
            "associacao_id",
            sa.String(64),
            sa.ForeignKey("reconciliation.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("evento_id", sa.String(64), nullable=False),
        sa.Column("solicitante_id", sa.String(64), nullable=False),
        # Hash do conteúdo analisado: chave do cache e prova de correspondência
        # entre a análise e o estado dos dados no momento em que foi gerada.
        sa.Column("assinatura", sa.String(64), nullable=False),
        sa.Column("modelo", sa.String(64), nullable=False),
        sa.Column("versao_prompt", sa.String(32), nullable=False),
        sa.Column("estado", sa.String(32), nullable=False),
        sa.Column("detalhe", sa.Text(), nullable=True),
        sa.Column("tokens_entrada", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_saida", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latencia_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("resumo", sa.Text(), nullable=True),
        sa.Column("conteudo", sa.Text(), nullable=True),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index(
        "ix_gemini_analysis_associacao",
        "gemini_analysis",
        ["associacao_id", "criado_em"],
    )
    op.create_index(
        "ix_gemini_analysis_cache",
        "gemini_analysis",
        ["associacao_id", "assinatura", "estado"],
    )
    op.create_index(
        "ix_gemini_analysis_solicitante",
        "gemini_analysis",
        ["solicitante_id", "criado_em"],
    )


def downgrade() -> None:
    op.drop_index("ix_gemini_analysis_solicitante", table_name="gemini_analysis")
    op.drop_index("ix_gemini_analysis_cache", table_name="gemini_analysis")
    op.drop_index("ix_gemini_analysis_associacao", table_name="gemini_analysis")
    op.drop_table("gemini_analysis")
