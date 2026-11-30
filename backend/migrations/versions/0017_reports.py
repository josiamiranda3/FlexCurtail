"""Relatórios Inteligentes: tabela de relatórios gerados.

Motivação: um relatório é documento datado. O número que ele mostra é o que
existia no momento da geração; se o banco mudar depois, o relatório antigo não
pode refletir os dados novos — senão deixa de ser registro.

Por isso o conteúdo inteiro é congelado em `conteudo_json`.

Uma tabela nova. Não altera, não remove e não converte dados existentes.

Revision ID: 0017_reports
Revises: 0016_copilot
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017_reports"
down_revision = "0016_copilot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("usuario_id", sa.String(64), nullable=False),
        sa.Column("tipo", sa.String(24), nullable=False),
        sa.Column("titulo", sa.String(200), nullable=False),
        # Período de referência (não o de geração).
        sa.Column("periodo_de", sa.DateTime(timezone=True), nullable=True),
        sa.Column("periodo_ate", sa.DateTime(timezone=True), nullable=True),
        sa.Column("subsistema", sa.String(2), nullable=True),
        sa.Column("assinatura", sa.String(64), nullable=False),
        sa.Column("versao_template", sa.String(24), nullable=False),
        sa.Column("estado", sa.String(24), nullable=False),
        sa.Column("detalhe", sa.Text(), nullable=True),
        # Relatório completo, congelado no instante da geração.
        sa.Column("conteudo_json", sa.Text(), nullable=False),
        sa.Column("com_ia", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("modelo", sa.String(64), nullable=True),
        sa.Column("tokens_entrada", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_saida", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "gerado_em", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index("ix_report_usuario", "report", ["usuario_id", "gerado_em"])
    op.create_index("ix_report_tipo", "report", ["tipo", "gerado_em"])


def downgrade() -> None:
    op.drop_index("ix_report_tipo", table_name="report")
    op.drop_index("ix_report_usuario", table_name="report")
    op.drop_table("report")
