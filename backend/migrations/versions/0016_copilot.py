"""Gemini Copilot: conversas e mensagens.

Motivação: o Copilot é conversacional. "E no último mês?" só faz sentido com a
pergunta anterior, então o histórico precisa sobreviver a restart e valer para
múltiplas instâncias — o que memória de processo não garante.

Duas tabelas novas, sem FK para dados de domínio. O Copilot **não escreve** em
`reconciliation`, `evidence_association` ou `audit_event`; a conversa é um
registro à parte.

Não altera, não remove e não converte dados existentes.

Revision ID: 0016_copilot
Revises: 0015_gemini_intelligence
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016_copilot"
down_revision = "0015_gemini_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "copilot_conversation",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("usuario_id", sa.String(64), nullable=False),
        sa.Column("titulo", sa.String(160), nullable=False),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "atualizado_em", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_copilot_conversation_usuario",
        "copilot_conversation",
        ["usuario_id", "atualizado_em"],
    )

    op.create_table(
        "copilot_message",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column(
            "conversa_id",
            sa.String(80),
            sa.ForeignKey("copilot_conversation.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # 'user' | 'assistant' — turno neutro, sem acoplar ao formato do provedor.
        sa.Column("papel", sa.String(16), nullable=False),
        sa.Column("conteudo", sa.Text(), nullable=False),
        sa.Column("ferramentas_json", sa.Text(), nullable=True),
        sa.Column("tokens_entrada", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_saida", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_copilot_message_conversa",
        "copilot_message",
        ["conversa_id", "criado_em"],
    )


def downgrade() -> None:
    op.drop_index("ix_copilot_message_conversa", table_name="copilot_message")
    op.drop_table("copilot_message")
    op.drop_index(
        "ix_copilot_conversation_usuario", table_name="copilot_conversation"
    )
    op.drop_table("copilot_conversation")
