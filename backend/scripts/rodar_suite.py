"""Cria o banco de teste dedicado e roda a suite completa contra ele.

Por que existe: os testes de migracao executam `alembic downgrade base`, que
apaga todas as tabelas. Antes, se `FLEXCURTAIL_DATABASE_URL` apontasse para o
banco de trabalho (`flexcurtail_fase2`), a suite DESTRUIA o estado entre etapas
-- o que quebrou o E2E nas Fases 4 e 5, de forma silenciosa.

Agora ha dois bancos:
  - flexcurtail_fase2   : trabalho (nunca recebe reset de schema)
  - flexcurtail_test    : descartavel (a suite roda aqui)

Uso:
    python scripts/rodar_suite.py            # so a suite
    python scripts/rodar_suite.py --recriar  # recria o banco de teste antes
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
BIN = RAIZ / ".venv/Lib/site-packages/pgserver/pginstall/bin"
HOST, PORTA, USER = "127.0.0.1", "59239", "postgres"
BANCO_TESTE = "flexcurtail_test"
URL_TESTE = f"postgresql+psycopg://postgres:@{HOST}:{PORTA}/{BANCO_TESTE}"


def psql(sql: str, db: str = "postgres") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(BIN / "psql.exe"), "-h", HOST, "-p", PORTA, "-U", USER,
         "-d", db, "-t", "-A", "-c", sql],
        capture_output=True, text=True,
    )


def recriar_banco() -> None:
    """Recria o banco de teste do zero, aplicando todas as migrations."""
    print(f"[1/2] recriando {BANCO_TESTE} ...")
    psql(
        "select pg_terminate_backend(pid) from pg_stat_activity "
        f"where datname='{BANCO_TESTE}' and pid <> pg_backend_pid()"
    )
    psql(f'DROP DATABASE IF EXISTS "{BANCO_TESTE}"')
    r = psql(f'CREATE DATABASE "{BANCO_TESTE}"')
    if r.returncode != 0:
        print(f"  ERRO ao criar: {r.stderr}")
        sys.exit(1)

    env = dict(os.environ)
    env["FLEXCURTAIL_DATABASE_URL"] = URL_TESTE
    env["FLEXCURTAIL_AMBIENTE"] = "test"
    env["FLEXCURTAIL_ALLOW_DESTRUCTIVE"] = "1"
    r = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(RAIZ), capture_output=True, text=True, env=env,
    )
    if r.returncode != 0:
        print(f"  ERRO no alembic: {r.stderr[-400:]}")
        sys.exit(1)
    print("  migrations aplicadas")


def main() -> int:
    recriar = "--recriar" in sys.argv or True  # sempre recria: e descartavel

    if recriar:
        recriar_banco()

    print("[2/2] rodando a suite contra o banco de teste ...")
    env = dict(os.environ)
    env["FLEXCURTAIL_DATABASE_URL"] = URL_TESTE
    env["FLEXCURTAIL_AMBIENTE"] = "test"
    env["FLEXCURTAIL_ALLOW_DESTRUCTIVE"] = "1"
    # Habilita o reset de schema SO no banco descartavel.
    env["FLEXCURTAIL_ALLOW_SCHEMA_RESET"] = "1"

    args = [sys.executable, "-m", "pytest", "-q", *sys.argv[1:]]
    args = [a for a in args if a != "--recriar"]
    r = subprocess.run(args, cwd=str(RAIZ), env=env)
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
