"""0001 — Fundacao original.

Reconstroi as seis tabelas da fundacao (`schema.sql`) com os nomes originais, para
que a evolucao das migrations seja rastreavel a partir do estado entregue.

Esta revisao preserva o erro conceitual da fundacao (CHECK de preco >= 0) de forma
DELIBERADA: a correcao ocorre em 0003, e assim a mudanca fica auditavel.

Revision ID: 0001_initial_foundation
Revises:
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fonte_base",
        sa.Column("fonte_id", sa.String(), primary_key=True),
        sa.Column("nome", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("versao", sa.String(), nullable=False),
        sa.Column("data_coleta", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origem", sa.String(), nullable=False),
        sa.CheckConstraint("origem IN ('REAL','SYNTHETIC')", name="ck_fonte_base_origem"),
    )

    op.create_table(
        "registro_evento",
        sa.Column("evento_id", sa.String(), primary_key=True),
        sa.Column(
            "fonte_id",
            sa.String(),
            sa.ForeignKey("fonte_base.fonte_id"),
            nullable=False,
        ),
        sa.Column("identificador_ativo", sa.String(), nullable=False),
        sa.Column("inicio", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fim", sa.DateTime(timezone=True), nullable=False),
        sa.Column("energia_restringida", sa.Numeric(20, 6), nullable=True),
        sa.Column("unidade_energia", sa.String(), nullable=False),
        sa.Column("motivo", sa.String(), nullable=True),
        sa.Column("origem", sa.String(), nullable=False),
        sa.CheckConstraint("fim > inicio", name="ck_registro_evento_fim"),
        sa.CheckConstraint(
            "energia_restringida IS NULL OR energia_restringida >= 0",
            name="ck_registro_evento_energia",
        ),
        sa.CheckConstraint(
            "origem IN ('REAL','SYNTHETIC')", name="ck_registro_evento_origem"
        ),
    )

    op.create_table(
        "observacao_preco",
        sa.Column("observacao_id", sa.String(), primary_key=True),
        sa.Column(
            "fonte_id",
            sa.String(),
            sa.ForeignKey("fonte_base.fonte_id"),
            nullable=False,
        ),
        sa.Column("submercado", sa.String(), nullable=False),
        sa.Column("inicio", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fim", sa.DateTime(timezone=True), nullable=False),
        sa.Column("preco", sa.Numeric(20, 6), nullable=True),
        sa.Column("unidade_preco", sa.String(), nullable=False),
        sa.Column("origem", sa.String(), nullable=False),
        sa.CheckConstraint("fim > inicio", name="ck_observacao_preco_fim"),
        # ERRO DA FUNDACAO, preservado aqui de forma deliberada e corrigido em 0003.
        sa.CheckConstraint(
            "preco IS NULL OR preco >= 0", name="ck_observacao_preco_nao_negativo"
        ),
        sa.CheckConstraint(
            "origem IN ('REAL','SYNTHETIC')", name="ck_observacao_preco_origem"
        ),
    )

    op.create_table(
        "associacao_evento_preco",
        sa.Column("associacao_id", sa.String(), primary_key=True),
        sa.Column(
            "evento_id",
            sa.String(),
            sa.ForeignKey("registro_evento.evento_id"),
            nullable=False,
        ),
        sa.Column(
            "observacao_id",
            sa.String(),
            sa.ForeignKey("observacao_preco.observacao_id"),
            nullable=False,
        ),
        sa.Column("regra", sa.String(), nullable=False),
        sa.Column("origem", sa.String(), nullable=False),
        sa.CheckConstraint(
            "origem IN ('REAL','SYNTHETIC')",
            name="ck_associacao_evento_preco_origem",
        ),
    )

    op.create_table(
        "premissa_cenario",
        sa.Column("premissa_id", sa.String(), primary_key=True),
        sa.Column("nome", sa.String(), nullable=False),
        sa.Column("percentual_alocado", sa.Numeric(7, 4), nullable=False),
        sa.Column("origem", sa.String(), nullable=False),
        sa.CheckConstraint(
            "percentual_alocado BETWEEN 0 AND 100",
            name="ck_premissa_cenario_percentual",
        ),
        sa.CheckConstraint(
            "origem IN ('REAL','SYNTHETIC')", name="ck_premissa_cenario_origem"
        ),
    )

    op.create_table(
        "execucao_calculo",
        sa.Column("execucao_id", sa.String(), primary_key=True),
        sa.Column(
            "evento_id",
            sa.String(),
            sa.ForeignKey("registro_evento.evento_id"),
            nullable=False,
        ),
        sa.Column(
            "associacao_id",
            sa.String(),
            sa.ForeignKey("associacao_evento_preco.associacao_id"),
            nullable=True,
        ),
        sa.Column(
            "premissa_id",
            sa.String(),
            sa.ForeignKey("premissa_cenario.premissa_id"),
            nullable=True,
        ),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("valor_referencia", sa.Numeric(20, 2), nullable=True),
        sa.Column("valor_alocado", sa.Numeric(20, 2), nullable=True),
        sa.Column("unidade_resultado", sa.String(), nullable=False),
        sa.Column("origem", sa.String(), nullable=False),
        sa.Column("entradas", sa.JSON(), nullable=False),
        sa.Column("versao_regras", sa.String(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("limitacoes", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "origem IN ('REAL','SYNTHETIC')", name="ck_execucao_calculo_origem"
        ),
    )


def downgrade() -> None:
    op.drop_table("execucao_calculo")
    op.drop_table("premissa_cenario")
    op.drop_table("associacao_evento_preco")
    op.drop_table("observacao_preco")
    op.drop_table("registro_evento")
    op.drop_table("fonte_base")
