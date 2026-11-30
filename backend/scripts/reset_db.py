"""Recria um schema `public` vazio no banco de teste.

Uso exclusivo para testes locais das migrations. Recusa-se a rodar se
FLEXCURTAIL_ALLOW_DESTRUCTIVE nao estiver definida: e uma trava contra uso
acidental em banco real.
"""

from __future__ import annotations

import os
import sys

import psycopg


def main() -> int:
    if os.environ.get("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "").strip() != "1":
        print(
            "recusado: defina FLEXCURTAIL_ALLOW_DESTRUCTIVE=1 para recriar o schema",
            file=sys.stderr,
        )
        return 3

    url = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()
    if not url:
        print("FLEXCURTAIL_DATABASE_URL nao definida", file=sys.stderr)
        return 2
    url = url.replace("postgresql+psycopg://", "postgresql://", 1)

    if "127.0.0.1" not in url and "localhost" not in url:
        print("recusado: apenas bancos locais de teste", file=sys.stderr)
        return 4

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
        conn.execute("CREATE SCHEMA public")
    print("SCHEMA_RECRIADO")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
