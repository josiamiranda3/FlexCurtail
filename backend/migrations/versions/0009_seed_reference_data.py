"""0009 — Dados de referencia das fontes.

Semeia as fontes conhecidas com estado de disponibilidade HONESTO:
  - ONS  : disponivel (CKAN publico, verificado em 2026-11-25)
  - CCEE : pendente de verificacao. O estado real e medido por `source_check`
          (migration 0013) e nunca mais fixado por constante neste seed.
  - SYNTH-DEMO : fonte sintetica, para demonstracao e testes

Nenhum dado e ficticio apresentado como real: a origem SYNTHETIC e explicita e as
consultas padrao filtram por ela.

Revisao ID: 0009_seed_reference_data
Revisa: 0008_temporal_indexes
"""

from __future__ import annotations

from alembic import op

revision = "0009_seed_reference_data"
down_revision = "0008_temporal_indexes"
branch_labels = None
depends_on = None


FONTES = (
    (
        "ONS",
        "ONS Dados Abertos",
        "CKAN",
        "https://dados.ons.org.br",
        "2026.1",
        True,
    ),
    (
        "CCEE",
        "CCEE Dados Abertos",
        "CKAN",
        "https://dadosabertos.ccee.org.br",
        "0.0.0-nao-validada",
        False,
    ),
    (
        "SYNTH-DEMO",
        "Gerador sintetico de demonstracao",
        "GENERATOR",
        "internal://synthetic",
        "1.0",
        False,
    ),
)


def upgrade() -> None:
    for fonte_id, nome, tipo, url, versao, disponivel in FONTES:
        origem = "SYNTHETIC" if fonte_id == "SYNTH-DEMO" else "REAL"
        op.execute(
            f"""
            INSERT INTO source (id, nome, tipo, url, versao, data_coleta, origem,
                                disponivel, ultima_coleta_em)
            VALUES (
                '{fonte_id}', '{nome}', '{tipo}', '{url}', '{versao}',
                '2026-11-25T00:00:00+00:00', '{origem}',
                {'true' if disponivel else 'false'},
                {'NULL' if not disponivel else "'2026-11-25T00:00:00+00:00'"}
            )
            ON CONFLICT (id) DO NOTHING
            """
        )


def downgrade() -> None:
    # O seed só pode ser removido se nenhuma linha de domínio o referenciar.
    # Numa base com dados, apagar as fontes violaria a FK — e apagar os dados
    # seria destrutivo e fora do escopo de um downgrade de migration.
    # Por isso a remoção é condicional: quando há referências, o seed permanece
    # e o downgrade continua, deixando o estado íntegro.
    op.execute(
        """
        DELETE FROM source
        WHERE id IN ('ONS', 'CCEE', 'SYNTH-DEMO')
          AND NOT EXISTS (SELECT 1 FROM event e WHERE e.source_id = source.id)
          AND NOT EXISTS (
              SELECT 1 FROM price_observation p WHERE p.source_id = source.id
          )
          AND NOT EXISTS (
              SELECT 1 FROM ingestion i WHERE i.source_id = source.id
          )
          AND NOT EXISTS (
              SELECT 1 FROM source_version v WHERE v.source_id = source.id
          )
        """
    )
