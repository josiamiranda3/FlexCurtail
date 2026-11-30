"""0002 — Renomeia e estende as tabelas da fundacao.

Leva as tabelas originais ao modelo normativo (§19.2): acrescenta `tipo_preco`,
`subsistema_codigo`, `duracao_horas`, campos de rastreabilidade e de auditoria.
Nenhum dado e descartado.

Revision ID: 0002_rename_and_extend
Revises: 0001_initial_foundation
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_rename_and_extend"
down_revision = "0001_initial_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---------------------------------------------------------------- fonte_base
    op.rename_table("fonte_base", "source")
    op.alter_column(
        "source", "fonte_id", new_column_name="id", existing_type=sa.String()
    )
    # Renomeia a chave estrangeira das tres tabelas dependentes: `fonte_id` -> `source_id`.
    for tabela in ("registro_evento", "observacao_preco"):
        op.alter_column(
            tabela, "fonte_id", new_column_name="source_id", existing_type=sa.String()
        )
    op.add_column(
        "source", sa.Column("tipo", sa.String(20), nullable=False, server_default="FILE")
    )
    op.add_column(
        "source",
        sa.Column("disponivel", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "source", sa.Column("ultima_coleta_em", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "source",
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    # Renomeia a constraint herdada de 0001 para o padrao ck_source_*.
    op.execute(
        "ALTER TABLE source RENAME CONSTRAINT ck_fonte_base_origem "
        "TO ck_source_origem_valida"
    )

    # ------------------------------------------------------------ registro_evento
    op.rename_table("registro_evento", "event")
    op.alter_column(
        "event", "evento_id", new_column_name="id", existing_type=sa.String()
    )
    op.add_column("event", sa.Column("subsistema_codigo", sa.String(2), nullable=True))
    op.add_column("event", sa.Column("subsistema_nome", sa.String(40), nullable=True))
    op.add_column("event", sa.Column("estado_sigla", sa.String(2), nullable=True))
    # `ons_id` NAO e adicionado aqui: ele nasce do rename de `identificador_ativo`
    # mais abaixo. Adicionar e renomear produziria coluna duplicada.
    op.add_column("event", sa.Column("usina_nome", sa.String(160), nullable=True))
    op.add_column("event", sa.Column("ceg", sa.String(32), nullable=True))
    op.add_column("event", sa.Column("ponto_conexao_id", sa.String(64), nullable=True))
    op.add_column("event", sa.Column("agente_operador", sa.String(120), nullable=True))
    op.add_column(
        "event", sa.Column("duracao_horas", sa.Numeric(6, 4), nullable=True)
    )
    op.add_column(
        "event", sa.Column("potencia_geracao_mwmed", sa.Numeric(20, 6), nullable=True)
    )
    op.add_column(
        "event", sa.Column("potencia_limitada_mwmed", sa.Numeric(20, 6), nullable=True)
    )
    op.add_column(
        "event",
        sa.Column("potencia_disponibilidade_mwmed", sa.Numeric(20, 6), nullable=True),
    )
    op.add_column(
        "event", sa.Column("potencia_referencia_mwmed", sa.Numeric(20, 6), nullable=True)
    )
    op.add_column(
        "event",
        sa.Column("potencia_referencia_final_mwmed", sa.Numeric(20, 6), nullable=True),
    )
    op.add_column("event", sa.Column("gnra_fonte_mwh", sa.Numeric(20, 6), nullable=True))
    op.add_column(
        "event", sa.Column("gnra_calculada_mwh", sa.Numeric(20, 6), nullable=True)
    )
    op.add_column(
        "event",
        sa.Column("origem_restricao", sa.String(8), nullable=True),
    )
    op.add_column("event", sa.Column("descricao_restricao", sa.Text(), nullable=True))
    op.add_column("event", sa.Column("minutos_rel", sa.SmallInteger(), nullable=True))
    op.add_column("event", sa.Column("minutos_cnf", sa.SmallInteger(), nullable=True))
    op.add_column("event", sa.Column("minutos_ene", sa.SmallInteger(), nullable=True))
    op.add_column("event", sa.Column("minutos_total", sa.SmallInteger(), nullable=True))
    op.add_column(
        "event",
        sa.Column("versao_registro", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("event", sa.Column("hash_artefato", sa.String(64), nullable=True))
    op.add_column("event", sa.Column("ingestion_id", sa.String(64), nullable=True))
    op.add_column(
        "event",
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.add_column(
        "event",
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # `motivo` era nullable; o modelo normativo exige NOT NULL com default UNKNOWN.
    op.execute("UPDATE event SET motivo = 'UNKNOWN' WHERE motivo IS NULL")
    op.alter_column("event", "motivo", existing_type=sa.String(), nullable=False,
                    server_default="UNKNOWN")
    # `ons_id` era `identificador_ativo`.
    op.alter_column("event", "identificador_ativo", new_column_name="ons_id",
                    existing_type=sa.String(), nullable=True)
    # `energia_restringida` passa a explicitar a unidade normalizada.
    op.alter_column("event", "energia_restringida",
                    new_column_name="energia_restringida_mwh",
                    existing_type=sa.Numeric(20, 6))
    # As constraints de 0001 sao substituidas pelas definitivas em 0004; remove
    # aqui para nao deixar nomes obsoletos (ck_registro_evento_*) no schema final.
    for nome in ("ck_registro_evento_fim", "ck_registro_evento_energia",
                 "ck_registro_evento_origem"):
        op.drop_constraint(nome, "event", type_="check")

    # ----------------------------------------------------------- observacao_preco
    op.rename_table("observacao_preco", "price_observation")
    op.alter_column(
        "price_observation",
        "observacao_id",
        new_column_name="id",
        existing_type=sa.String(),
    )
    op.add_column(
        "price_observation",
        sa.Column("subsistema_codigo", sa.String(2), nullable=True),
    )
    op.add_column(
        "price_observation",
        sa.Column(
            "tipo_preco", sa.String(8), nullable=False, server_default="CMO"
        ),
    )
    op.add_column(
        "price_observation", sa.Column("duracao_horas", sa.Numeric(6, 4), nullable=True)
    )
    op.add_column("price_observation", sa.Column("valor_bruto", sa.Text(), nullable=True))
    op.add_column(
        "price_observation",
        sa.Column("versao_registro", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "price_observation", sa.Column("hash_artefato", sa.String(64), nullable=True)
    )
    op.add_column(
        "price_observation", sa.Column("ingestion_id", sa.String(64), nullable=True)
    )
    # Remove as constraints herdadas; 0003 cria as definitivas (ck_price_observation_*).
    for nome in ("ck_observacao_preco_fim", "ck_observacao_preco_origem"):
        op.drop_constraint(nome, "price_observation", type_="check")
    op.add_column(
        "price_observation",
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # -------------------------------------------------- associacao_evento_preco
    op.rename_table("associacao_evento_preco", "reconciliation")
    op.drop_constraint("ck_associacao_evento_preco_origem", "reconciliation", type_="check")
    op.alter_column(
        "reconciliation", "associacao_id", new_column_name="id", existing_type=sa.String()
    )
    op.alter_column(
        "reconciliation", "evento_id", new_column_name="event_id", existing_type=sa.String()
    )
    op.alter_column(
        "reconciliation",
        "observacao_id",
        new_column_name="price_observation_id",
        existing_type=sa.String(),
        nullable=True,
    )
    op.add_column(
        "reconciliation",
        sa.Column(
            "veredito", sa.String(28), nullable=False, server_default="INSUFFICIENT_INFORMATION"
        ),
    )
    op.add_column(
        "reconciliation",
        sa.Column("confianca", sa.String(8), nullable=False, server_default="LOW"),
    )
    op.add_column(
        "reconciliation",
        sa.Column("regra_versao", sa.String(16), nullable=False, server_default="2026.1"),
    )
    op.add_column(
        "reconciliation",
        sa.Column("justificativa", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "reconciliation",
        sa.Column("ambiguidade", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("reconciliation", sa.Column("execution_id", sa.String(64), nullable=True))
    op.add_column(
        "reconciliation",
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # ------------------------------------------------------------ premissa_cenario
    op.rename_table("premissa_cenario", "scenario")
    op.drop_constraint("ck_premissa_cenario_origem", "scenario", type_="check")
    op.drop_constraint("ck_premissa_cenario_percentual", "scenario", type_="check")
    op.alter_column(
        "scenario", "premissa_id", new_column_name="id", existing_type=sa.String()
    )
    op.add_column("scenario", sa.Column("descricao", sa.Text(), nullable=True))
    op.add_column(
        "scenario", sa.Column("reconciliation_id", sa.String(64), nullable=True)
    )
    op.add_column(
        "scenario", sa.Column("snapshot_energia_mwh", sa.Numeric(20, 6), nullable=True)
    )
    op.add_column(
        "scenario", sa.Column("snapshot_preco_brl_mwh", sa.Numeric(20, 6), nullable=True)
    )
    op.add_column(
        "scenario", sa.Column("snapshot_valor_referencia", sa.Numeric(20, 2), nullable=True)
    )
    op.add_column(
        "scenario", sa.Column("snapshot_evento_versao", sa.Integer(), nullable=True)
    )
    op.add_column(
        "scenario", sa.Column("snapshot_preco_versao", sa.Integer(), nullable=True)
    )
    op.add_column(
        "scenario", sa.Column("snapshot_em", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "scenario",
        sa.Column("versao", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("scenario", sa.Column("criado_por", sa.String(64), nullable=True))
    op.add_column(
        "scenario",
        sa.Column(
            "criado_em",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # ------------------------------------------------------------ execucao_calculo
    op.rename_table("execucao_calculo", "calculation")
    op.drop_constraint("ck_execucao_calculo_origem", "calculation", type_="check")
    op.alter_column(
        "calculation", "execucao_id", new_column_name="id", existing_type=sa.String()
    )
    op.alter_column(
        "calculation", "evento_id", new_column_name="event_id", existing_type=sa.String()
    )
    op.alter_column(
        "calculation",
        "associacao_id",
        new_column_name="reconciliation_id",
        existing_type=sa.String(),
    )
    op.alter_column(
        "calculation",
        "premissa_id",
        new_column_name="scenario_id",
        existing_type=sa.String(),
    )
    op.alter_column(
        "calculation",
        "entradas",
        existing_type=sa.JSON(),
        type_=sa.dialects.postgresql.JSONB(),
        postgresql_using="entradas::jsonb",
    )
    op.alter_column(
        "calculation", "limitacoes",
        existing_type=sa.JSON(),
        type_=sa.dialects.postgresql.JSONB(),
        postgresql_using="limitacoes::jsonb",
    )


def downgrade() -> None:
    # calculation
    op.alter_column(
        "calculation",
        "limitacoes",
        existing_type=sa.dialects.postgresql.JSONB(),
        type_=sa.JSON(),
        postgresql_using="limitacoes::json",
    )
    op.alter_column(
        "calculation",
        "entradas",
        existing_type=sa.dialects.postgresql.JSONB(),
        type_=sa.JSON(),
        postgresql_using="entradas::json",
    )
    op.alter_column("calculation", "scenario_id", new_column_name="premissa_id",
                    existing_type=sa.String())
    op.alter_column("calculation", "reconciliation_id", new_column_name="associacao_id",
                    existing_type=sa.String())
    op.alter_column("calculation", "event_id", new_column_name="evento_id",
                    existing_type=sa.String())
    op.alter_column("calculation", "id", new_column_name="execucao_id",
                    existing_type=sa.String())
    op.rename_table("calculation", "execucao_calculo")

    # scenario
    for col in (
        "criado_em", "criado_por", "versao", "snapshot_em", "snapshot_preco_versao",
        "snapshot_evento_versao", "snapshot_valor_referencia", "snapshot_preco_brl_mwh",
        "snapshot_energia_mwh", "reconciliation_id", "descricao",
    ):
        op.drop_column("scenario", col)
    op.alter_column("scenario", "id", new_column_name="premissa_id", existing_type=sa.String())
    op.rename_table("scenario", "premissa_cenario")

    # reconciliation
    for col in (
        "criado_em", "execution_id", "ambiguidade", "justificativa", "regra_versao",
        "confianca", "veredito",
    ):
        op.drop_column("reconciliation", col)
    # NOT NULL só é restaurável se não houver associações sem preço (NO_MATCH,
    # INSUFFICIENT_INFORMATION, SYNTHETIC passaram a permitir NULL na rev. 0010).
    # Remover essas linhas seria destrutivo; o downgrade adapta o schema ao dado.
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM reconciliation "
        "               WHERE price_observation_id IS NULL) THEN "
        "  ALTER TABLE reconciliation "
        "  ALTER COLUMN price_observation_id SET NOT NULL; "
        "END IF; END $$;"
    )
    op.alter_column("reconciliation", "price_observation_id", new_column_name="observacao_id",
                    existing_type=sa.String())
    op.alter_column("reconciliation", "event_id", new_column_name="evento_id",
                    existing_type=sa.String())
    op.alter_column("reconciliation", "id", new_column_name="associacao_id",
                    existing_type=sa.String())
    op.rename_table("reconciliation", "associacao_evento_preco")

    # price_observation
    for col in (
        "ingestion_id", "criado_em", "hash_artefato", "versao_registro", "valor_bruto",
        "duracao_horas", "tipo_preco", "subsistema_codigo",
    ):
        op.drop_column("price_observation", col)
    op.rename_table("price_observation", "observacao_preco")
    op.alter_column("observacao_preco", "id", new_column_name="observacao_id",
                    existing_type=sa.String())

    # event
    op.alter_column("event", "ons_id", new_column_name="identificador_ativo",
                    existing_type=sa.String(), nullable=False)
    op.alter_column("event", "energia_restringida_mwh",
                    new_column_name="energia_restringida",
                    existing_type=sa.Numeric(20, 6))
    op.alter_column("event", "motivo", existing_type=sa.String(), nullable=True,
                    server_default=None)
    for col in (
        "ingestion_id", "atualizado_em", "criado_em", "hash_artefato", "versao_registro", "minutos_total",
        "minutos_ene", "minutos_cnf", "minutos_rel", "descricao_restricao",
        "origem_restricao", "gnra_calculada_mwh", "gnra_fonte_mwh",
        "potencia_referencia_final_mwmed", "potencia_referencia_mwmed",
        "potencia_disponibilidade_mwmed", "potencia_limitada_mwmed",
        "potencia_geracao_mwmed", "duracao_horas", "agente_operador",
        "ponto_conexao_id", "ceg", "usina_nome", "estado_sigla", "subsistema_nome",
        "subsistema_codigo",
    ):
        op.drop_column("event", col)
    op.rename_table("event", "registro_evento")
    op.alter_column("registro_evento", "id", new_column_name="evento_id",
                    existing_type=sa.String())

    # source
    for col in ("criado_em", "ultima_coleta_em", "disponivel", "tipo"):
        op.drop_column("source", col)
    op.rename_table("source", "fonte_base")
    op.alter_column("fonte_base", "id", new_column_name="fonte_id", existing_type=sa.String())
    for tabela in ("registro_evento", "observacao_preco"):
        op.alter_column(
            tabela, "source_id", new_column_name="fonte_id", existing_type=sa.String()
        )
