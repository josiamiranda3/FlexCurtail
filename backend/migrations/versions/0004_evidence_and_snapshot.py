"""0004 — Evidencias de associacao e snapshot de cenario.

Cria `evidence_association` (C12) e consolida as constraints de `reconciliation`
e `scenario` (C13).

Sem estas duas estruturas o produto nao consegue cumprir duas exigencias centrais:
explicar por que uma associacao foi aceita, e reproduzir um cenario historico.

Revision ID: 0004_evidence_and_snapshot
Revises: 0003_remove_negative_price_check
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_evidence_and_snapshot"
down_revision = "0003_remove_negative_price_check"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------- evidencias (C12)
    op.create_table(
        "evidence_association",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "reconciliation_id",
            sa.String(64),
            sa.ForeignKey("reconciliation.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tipo", sa.String(16), nullable=False),
        sa.Column("resultado", sa.String(8), nullable=False),
        sa.Column("obrigatoria", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("campo_evento", sa.String(64), nullable=True),
        sa.Column("valor_evento", sa.Text(), nullable=True),
        sa.Column("campo_preco", sa.String(64), nullable=True),
        sa.Column("valor_preco", sa.Text(), nullable=True),
        sa.Column("mensagem", sa.Text(), nullable=False),
        sa.Column("ordem", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.CheckConstraint(
            "tipo IN ('IDENTIFIER','PERIOD','UNIT','SEMANTICS','DATA')",
            name="ck_evidence_association_tipo_valido",
        ),
        sa.CheckConstraint(
            "resultado IN ('PASS','FAIL','WARN')",
            name="ck_evidence_association_resultado_valido",
        ),
        sa.CheckConstraint("ordem >= 0", name="ck_evidence_association_ordem"),
    )
    op.create_index(
        "ix_evidence_reconciliation",
        "evidence_association",
        ["reconciliation_id", "ordem"],
    )

    # ------------------------------------------------- constraints da associacao
    op.create_check_constraint(
        "ck_reconciliation_veredito_valido",
        "reconciliation",
        "veredito IN ('ASSOCIATED','NO_MATCH','INCOMPATIBLE',"
        "'INSUFFICIENT_INFORMATION','SYNTHETIC')",
    )
    op.create_check_constraint(
        "ck_reconciliation_confianca_valida",
        "reconciliation",
        "confianca IN ('HIGH','MEDIUM','LOW')",
    )
    op.create_check_constraint(
        "ck_reconciliation_origem_valida",
        "reconciliation",
        "origem IN ('REAL','SYNTHETIC')",
    )
    # ASSOCIATED exige observacao de preco concreta.
    op.create_check_constraint(
        "ck_reconciliation_associated_exige_preco",
        "reconciliation",
        "veredito <> 'ASSOCIATED' OR price_observation_id IS NOT NULL",
    )
    op.create_unique_constraint(
        "uq_reconciliation",
        "reconciliation",
        ["event_id", "price_observation_id", "regra_versao"],
    )
    op.create_index("ix_reconciliation_veredito", "reconciliation", ["veredito"])
    op.create_index("ix_reconciliation_execution", "reconciliation", ["execution_id"])

    # -------------------------------------------------- constraints do cenario
    op.create_check_constraint(
        "ck_scenario_percentual_no_intervalo",
        "scenario",
        "percentual_alocado BETWEEN 0 AND 100",
    )
    op.create_check_constraint(
        "ck_scenario_origem_valida", "scenario", "origem IN ('REAL','SYNTHETIC')"
    )
    op.create_check_constraint("ck_scenario_versao_positiva", "scenario", "versao >= 1")
    op.create_index("ix_scenario_reconciliation", "scenario", ["reconciliation_id"])

    # ------------------------------------------------------ constraints do evento
    op.create_check_constraint(
        "ck_event_fim_apos_inicio", "event", "fim > inicio"
    )
    op.create_check_constraint(
        "ck_event_duracao_positiva", "event", "duracao_horas IS NULL OR duracao_horas > 0"
    )
    op.create_check_constraint(
        "ck_event_subsistema_valido",
        "event",
        "subsistema_codigo IS NULL OR subsistema_codigo IN ('N','NE','S','SE')",
    )
    op.create_check_constraint(
        "ck_event_motivo_valido",
        "event",
        "motivo IN ('REL','CNF','ENE','PAR','UNKNOWN')",
    )
    op.create_check_constraint(
        "ck_event_origem_valida", "event", "origem IN ('REAL','SYNTHETIC')"
    )
    op.create_check_constraint(
        "ck_event_versao_positiva", "event", "versao_registro >= 1"
    )
    op.create_check_constraint(
        "ck_event_gnra_fonte_nao_negativa",
        "event",
        "gnra_fonte_mwh IS NULL OR gnra_fonte_mwh >= 0",
    )
    op.create_check_constraint(
        "ck_event_gnra_calculada_nao_negativa",
        "event",
        "gnra_calculada_mwh IS NULL OR gnra_calculada_mwh >= 0",
    )
    op.create_unique_constraint(
        "uq_event_natural", "event", ["source_id", "ons_id", "inicio"]
    )
    op.create_index("ix_event_subsistema_inicio", "event", ["subsistema_codigo", "inicio"])
    op.create_index("ix_event_ons_inicio", "event", ["ons_id", "inicio"])
    op.create_index("ix_event_inicio", "event", ["inicio"])
    op.create_index("ix_event_keyset", "event", ["inicio", "id"])

    # ------------------------------------------------ constraints do calculo
    op.create_check_constraint(
        "ck_calculation_status_valido",
        "calculation",
        "status IN ('OBSERVED','NORMALIZED','CALCULATED','HYPOTHETICAL',"
        "'INSUFFICIENT_DATA','EXTERNAL_VALIDATION_REQUIRED')",
    )
    op.create_check_constraint(
        "ck_calculation_calculated_exige_valor",
        "calculation",
        "status <> 'CALCULATED' OR valor_referencia IS NOT NULL",
    )
    op.create_check_constraint(
        "ck_calculation_insuficiente_sem_valor",
        "calculation",
        "status <> 'INSUFFICIENT_DATA' OR valor_referencia IS NULL",
    )
    op.create_check_constraint(
        "ck_calculation_origem_valida", "calculation", "origem IN ('REAL','SYNTHETIC')"
    )
    op.create_index("ix_calculation_event", "calculation", ["event_id"])
    op.create_index("ix_calculation_status", "calculation", ["status"])


def downgrade() -> None:
    op.drop_index("ix_calculation_status", table_name="calculation")
    op.drop_index("ix_calculation_event", table_name="calculation")
    op.drop_constraint("ck_calculation_origem_valida", "calculation", type_="check")
    op.drop_constraint("ck_calculation_insuficiente_sem_valor", "calculation", type_="check")
    op.drop_constraint("ck_calculation_calculated_exige_valor", "calculation", type_="check")
    op.drop_constraint("ck_calculation_status_valido", "calculation", type_="check")

    op.drop_index("ix_event_keyset", table_name="event")
    op.drop_index("ix_event_inicio", table_name="event")
    op.drop_index("ix_event_ons_inicio", table_name="event")
    op.drop_index("ix_event_subsistema_inicio", table_name="event")
    op.drop_constraint("uq_event_natural", "event", type_="unique")
    op.drop_constraint("ck_event_gnra_calculada_nao_negativa", "event", type_="check")
    op.drop_constraint("ck_event_gnra_fonte_nao_negativa", "event", type_="check")
    op.drop_constraint("ck_event_versao_positiva", "event", type_="check")
    op.drop_constraint("ck_event_origem_valida", "event", type_="check")
    op.drop_constraint("ck_event_motivo_valido", "event", type_="check")
    op.drop_constraint("ck_event_subsistema_valido", "event", type_="check")
    op.drop_constraint("ck_event_duracao_positiva", "event", type_="check")
    op.drop_constraint("ck_event_fim_apos_inicio", "event", type_="check")

    op.drop_index("ix_scenario_reconciliation", table_name="scenario")
    op.drop_constraint("ck_scenario_versao_positiva", "scenario", type_="check")
    op.drop_constraint("ck_scenario_origem_valida", "scenario", type_="check")
    op.drop_constraint("ck_scenario_percentual_no_intervalo", "scenario", type_="check")

    op.drop_index("ix_reconciliation_execution", table_name="reconciliation")
    op.drop_index("ix_reconciliation_veredito", table_name="reconciliation")
    op.drop_constraint("uq_reconciliation", "reconciliation", type_="unique")
    op.drop_constraint(
        "ck_reconciliation_associated_exige_preco", "reconciliation", type_="check"
    )
    op.drop_constraint("ck_reconciliation_origem_valida", "reconciliation", type_="check")
    op.drop_constraint("ck_reconciliation_confianca_valida", "reconciliation", type_="check")
    op.drop_constraint("ck_reconciliation_veredito_valido", "reconciliation", type_="check")

    op.drop_index("ix_evidence_reconciliation", table_name="evidence_association")
    op.drop_table("evidence_association")
