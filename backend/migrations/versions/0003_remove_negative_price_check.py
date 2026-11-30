"""0003 — Corrige o invariante de preco (C1).

Remove `CHECK (preco IS NULL OR preco >= 0)` e adiciona as constraints que a
substituem. Esta e a correcao conceitual central da Fase 0.

Justificativa: a serie de CMO de 2025 tem 271 de 69.696 intervalos negativos, com
minimo de -39,24 R$/MWh. O CHECK rejeitaria 0,39% dos dados reais — justamente os
mais informativos (excesso de geracao, restricao de transmissao).

O que NAO se torna permitido: NaN e Infinity no dominio Python (o tipo NUMERIC do
PostgreSQL ja os rejeita na escrita).

Revision ID: 0003_remove_negative_price_check
Revises: 0002_rename_and_extend
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_remove_negative_price_check"
down_revision = "0002_rename_and_extend"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Remove o CHECK que proibia preco negativo na tabela renomeada.
    op.drop_constraint(
        "ck_observacao_preco_nao_negativo",
        "price_observation",
        type_="check",
    )

    # Completa o modelo normativo da tabela de precos.
    op.alter_column(
        "price_observation",
        "subsistema_codigo",
        existing_type=sa.String(2),
        nullable=True,
    )
    op.alter_column(
        "price_observation",
        "duracao_horas",
        existing_type=sa.Numeric(6, 4),
        nullable=True,
    )

    op.create_check_constraint(
        "ck_price_observation_fim_apos_inicio",
        "price_observation",
        "fim > inicio",
    )
    op.create_check_constraint(
        "ck_price_observation_subsistema_valido",
        "price_observation",
        "subsistema_codigo IS NULL OR subsistema_codigo IN ('N','NE','S','SE')",
    )
    op.create_check_constraint(
        "ck_price_observation_tipo_preco_valido",
        "price_observation",
        "tipo_preco IN ('CMO','PLD','OTHER')",
    )
    op.create_check_constraint(
        "ck_price_observation_origem_valida",
        "price_observation",
        "origem IN ('REAL','SYNTHETIC')",
    )
    # Nenhuma constraint de sinal sobre `preco`. Apenas finitude em nivel de dominio.
    op.create_check_constraint(
        "ck_price_observation_versao_positiva",
        "price_observation",
        "versao_registro >= 1",
    )

    op.create_unique_constraint(
        "uq_price_natural",
        "price_observation",
        ["source_id", "subsistema_codigo", "tipo_preco", "inicio"],
    )
    op.create_index(
        "ix_price_subsistema_inicio",
        "price_observation",
        ["subsistema_codigo", "tipo_preco", "inicio"],
    )
    op.create_index("ix_price_inicio", "price_observation", ["inicio"])

    # Constraint equivalente no evento: energia continua nao negativa.
    op.create_check_constraint(
        "ck_event_energia_nao_negativa",
        "event",
        "energia_restringida_mwh IS NULL OR energia_restringida_mwh >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_event_energia_nao_negativa", "event", type_="check")

    op.drop_index("ix_price_inicio", table_name="price_observation")
    op.drop_index("ix_price_subsistema_inicio", table_name="price_observation")
    op.drop_constraint("uq_price_natural", "price_observation", type_="unique")
    op.drop_constraint(
        "ck_price_observation_versao_positiva", "price_observation", type_="check"
    )
    op.drop_constraint(
        "ck_price_observation_origem_valida", "price_observation", type_="check"
    )
    op.drop_constraint(
        "ck_price_observation_tipo_preco_valido", "price_observation", type_="check"
    )
    op.drop_constraint(
        "ck_price_observation_subsistema_valido", "price_observation", type_="check"
    )
    op.drop_constraint(
        "ck_price_observation_fim_apos_inicio", "price_observation", type_="check"
    )

    # Restaura o CHECK original (comportamento da fundacao).
    op.create_check_constraint(
        "ck_observacao_preco_nao_negativo",
        "price_observation",
        "preco IS NULL OR preco >= 0",
    )
