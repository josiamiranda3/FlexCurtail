"""Sobe um PostgreSQL efemero para validar as migrations.

Uso:
    python scripts/pg_ephemeral.py <diretorio_de_dados>

Imprime a URL de conexao na ultima linha, no formato:
    FLEXCURTAIL_DATABASE_URL=postgresql+psycopg://...

O PostgreSQL embarcado e usado APENAS para teste local. Nao ha banco remoto, nao ha
credencial versionada e o diretorio de dados e descartavel.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("uso: pg_ephemeral.py <diretorio_de_dados>", file=sys.stderr)
        return 2

    data_dir = Path(sys.argv[1]).resolve()
    if data_dir.exists():
        shutil.rmtree(data_dir, ignore_errors=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    import pgserver

    db = pgserver.get_server(str(data_dir))
    uri = db.get_uri()
    # pgserver devolve postgresql://...; o driver psycopg exige o prefixo +psycopg
    if uri.startswith("postgresql://"):
        uri = uri.replace("postgresql://", "postgresql+psycopg://", 1)

    print(f"FLEXCURTAIL_DATABASE_URL={uri}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
