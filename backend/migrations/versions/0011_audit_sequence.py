"""0011 — Coluna de ordem da hash chain (estrutural apenas).

## Escopo deliberadamente reduzido (Fase 0.3)

A versão original desta revisão fazia o backfill com `UPDATE` e definia
`NOT NULL`/`UNIQUE` na mesma passada. Isso a tornava **impossível de aplicar num
banco com histórico**: o trigger append-only da 0005 (`BEFORE UPDATE OR DELETE`)
rejeita o `UPDATE`, e a migração abortava.

Além disso, o backfill inferia a ordem por `ROW_NUMBER() OVER (ORDER BY
ocorrido_em, id)` — timestamps empatam e `id` é arbitrário — e não reautenticava os
hashes no formato novo (que inclui `sequencia`).

Esta revisão agora é **somente estrutural**: cria a SEQUENCE, a coluna anulável e o
índice. Nenhum `UPDATE`, nenhum `NOT NULL`, nenhuma inferência de ordem.

A reconstrução histórica completa — que exige validar a cadeia no formato antigo,
reordenar pela relação de hash e reautenticar no formato novo — vive em `0012`,
onde é feita com validação e dentro de uma transação controlada.

Não houve publicação em ambiente persistente entre a criação desta revisão e a
Fase 0.3 (o projeto não possui histórico Git e as únicas aplicações foram em bancos
efêmeros de teste), então a correção é feita no lugar, sem revisão intermediária.

Revision ID: 0011_audit_sequence
Revises: 0010_nullable_price_fk
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_audit_sequence"
down_revision = "0010_nullable_price_fk"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Sequência dedicada. Mantida para compatibilidade: `0012` a realinha ao final
    # do backfill. Nenhum valor é consumido aqui.
    op.execute("CREATE SEQUENCE IF NOT EXISTS audit_event_seq START WITH 1")

    # Coluna anulável: o preenchimento e a obrigatoriedade são decididos em 0012,
    # depois de validar a cadeia histórica.
    op.add_column(
        "audit_event",
        sa.Column("sequencia", sa.BigInteger(), nullable=True),
    )

    # Índice simples; a unicidade só faz sentido depois do backfill (0012).
    op.create_index("ix_audit_event_sequencia", "audit_event", ["sequencia"])


def downgrade() -> None:
    op.drop_index("ix_audit_event_sequencia", table_name="audit_event")
    op.drop_column("audit_event", "sequencia")
    op.execute("DROP SEQUENCE IF EXISTS audit_event_seq")
