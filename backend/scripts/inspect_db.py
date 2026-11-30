"""Inspeciona o estado do banco de teste: tabelas, constraints e indices.

Uso:
    python scripts/inspect_db.py
Le a URL de FLEXCURTAIL_DATABASE_URL.
"""

from __future__ import annotations

import os
import sys

import psycopg

QUERIES: list[tuple[str, str]] = [
    (
        "TABELAS",
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
        ORDER BY table_name
        """,
    ),
    (
        "CONSTRAINTS CHECK",
        """
        SELECT conrelid::regclass::text AS tabela, conname
        FROM pg_constraint
        WHERE connamespace = 'public'::regnamespace AND contype = 'c'
        ORDER BY 1, 2
        """,
    ),
    (
        "VERSAO ALEMBIC",
        "SELECT version_num FROM alembic_version",
    ),
]


def main() -> int:
    url = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()
    if not url:
        print("FLEXCURTAIL_DATABASE_URL nao definida", file=sys.stderr)
        return 2
    url = url.replace("postgresql+psycopg://", "postgresql://", 1)

    with psycopg.connect(url) as conn:
        for titulo, sql in QUERIES:
            print(f"=== {titulo} ===")
            try:
                for row in conn.execute(sql).fetchall():
                    print(" | ".join(str(v) for v in row))
            except Exception as exc:  # noqa: BLE001 - diagnostico
                print(f"(falhou: {exc})")
            print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
