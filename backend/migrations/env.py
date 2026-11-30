"""Ambiente Alembic do FlexCurtail.

A URL do banco vem exclusivamente da variavel de ambiente
`FLEXCURTAIL_DATABASE_URL`. Nenhuma credencial e versionada e nenhum banco remoto
e tocado por padrao.

Uso:
    set FLEXCURTAIL_DATABASE_URL=postgresql+psycopg://user:pass@host:port/db
    alembic upgrade head
    alembic downgrade base
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.persistence.schema import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

_ENV_VAR = "FLEXCURTAIL_DATABASE_URL"


def _url() -> str:
    url = os.environ.get(_ENV_VAR, "").strip()
    if not url:
        raise RuntimeError(
            f"Variavel de ambiente {_ENV_VAR} nao definida. "
            "Informe a URL do PostgreSQL de teste, por exemplo: "
            "postgresql+psycopg://postgres:postgres@localhost:5432/flexcurtail_test"
        )
    return url


def run_migrations_offline() -> None:
    """Gera SQL sem conexao (modo --sql)."""
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_schemas=False,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Aplica as migrations contra o banco configurado."""
    secao = config.get_section(config.config_ini_section, {})
    secao["sqlalchemy.url"] = _url()

    connectable = engine_from_config(
        secao,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_schemas=False,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
