"""0005 — Identidade e auditoria.

Cria `user` e `audit_event` (hash chain append-only) e liga as FKs de autoria.

`audit_event` recebe um trigger que rejeita UPDATE e DELETE no proprio banco: a
imutabilidade da trilha nao depende apenas do codigo da aplicacao.

Revision ID: 0005_identity_and_audit
Revises: 0004_evidence_and_snapshot
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import INET, JSONB

revision = "0005_identity_and_audit"
down_revision = "0004_evidence_and_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("senha_hash", sa.Text(), nullable=False),
        sa.Column("papel", sa.String(16), nullable=False, server_default="VIEWER"),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("ultimo_login_em", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "papel IN ('VIEWER','ANALYST','AUDITOR','ADMIN')",
            name="ck_user_papel_valido",
        ),
    )

    op.create_table(
        "audit_event",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("ocorrido_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("user.id"), nullable=True),
        sa.Column("acao", sa.String(32), nullable=False),
        sa.Column("entidade_tipo", sa.String(48), nullable=False),
        sa.Column("entidade_id", sa.String(64), nullable=False),
        sa.Column("antes", JSONB(), nullable=True),
        sa.Column("depois", JSONB(), nullable=True),
        sa.Column("execution_id", sa.String(64), nullable=True),
        sa.Column("ip", INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("hash_anterior", sa.String(64), nullable=True),
        sa.Column("hash_atual", sa.String(64), nullable=False),
    )
    op.create_index("ix_audit_ocorrido", "audit_event", ["ocorrido_em"])
    op.create_index("ix_audit_entidade", "audit_event", ["entidade_tipo", "entidade_id"])
    op.create_index("ix_audit_execution", "audit_event", ["execution_id"])

    # Autoria dos cenarios e execucoes.
    op.create_foreign_key(
        "fk_scenario_criado_por_user",
        "scenario",
        "user",
        ["criado_por"],
        ["id"],
    )

    # Append-only no banco, nao apenas na aplicacao.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION flexcurtail_audit_append_only()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION
                'audit_event e append-only: % nao permitido', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_event_append_only
        BEFORE UPDATE OR DELETE ON audit_event
        FOR EACH ROW EXECUTE FUNCTION flexcurtail_audit_append_only();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_event_append_only ON audit_event")
    op.execute("DROP FUNCTION IF EXISTS flexcurtail_audit_append_only()")
    op.drop_constraint("fk_scenario_criado_por_user", "scenario", type_="foreignkey")
    op.drop_index("ix_audit_execution", table_name="audit_event")
    op.drop_index("ix_audit_entidade", table_name="audit_event")
    op.drop_index("ix_audit_ocorrido", table_name="audit_event")
    op.drop_table("audit_event")
    op.drop_table("user")
