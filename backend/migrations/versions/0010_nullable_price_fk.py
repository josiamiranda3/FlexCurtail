"""0010 — Associação sem observação de preço.

A Fase 0 declarava `reconciliation.price_observation_id` como nullable em 0002,
mas mantinha `observacao_id` obrigatório no domínio, forçando string vazia nos
vereditos sem preço. Isso quebrava a integridade referencial: uma string vazia não
corresponde a nenhuma linha e o INSERT falharia na FK.

Esta revisão:
  1. garante `price_observation_id` nullable;
  2. normaliza legado: string vazia vira NULL, antes de validar a FK.

## Correção da Fase 0.2

A versão anterior desta migração criava

    ck_reconciliation_nao_associado_sem_preco_obrigatorio:
    veredito = 'ASSOCIATED' OR price_observation_id IS NULL
              OR price_observation_id <> ''

Essa expressão é **vacuamente verdadeira** e não acrescenta garantia alguma:

- Se `price_observation_id` é NULL, a segunda cláusula já é verdadeira.
- Se é um valor não nulo, `<> ''` é verdadeiro para qualquer identificador válido.
- Só seria falsa para a string vazia, que a FK e a normalização acima já rejeitam.

A regra real — `ASSOCIATED` exige observação — já existe desde 0004
(`ck_reconciliation_associated_exige_preco`). A constraint foi **removida**.

Não se cria regra proibindo referência de preço em vereditos que não sejam
`ASSOCIATED`: `INSUFFICIENT_INFORMATION` pode legitimamente apontar um candidato
rastreável que não permite decisão.

Revision ID: 0010_nullable_price_fk
Revises: 0009_seed_reference_data
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_nullable_price_fk"
down_revision = "0009_seed_reference_data"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Nullable (idempotente: 0002 já declarou assim, garantimos o estado).
    op.alter_column(
        "reconciliation",
        "price_observation_id",
        existing_type=sa.String(64),
        nullable=True,
    )

    # 2. Normaliza legado: string vazia vira NULL antes de validar a FK.
    #    `""` nunca é um identificador válido; a FK a rejeitaria.
    op.execute(
        "UPDATE reconciliation SET price_observation_id = NULL "
        "WHERE price_observation_id = ''"
    )

    # 3. Nenhuma constraint adicional. A regra de `ASSOCIATED` vem de 0004.
    #    A proibição de string vazia vem da FK + integridade do dado.
    #    (A constraint vácua da versão anterior foi removida — ver docstring.)


def downgrade() -> None:
    # Reversão: a coluna volta a ser NOT NULL apenas se não houver NULLs,
    # preservando dados legítimos de INSUFFICIENT_INFORMATION sem preço.
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM reconciliation "
        "               WHERE price_observation_id IS NULL) THEN "
        "  ALTER TABLE reconciliation "
        "  ALTER COLUMN price_observation_id SET NOT NULL; "
        "END IF; END $$;"
    )
