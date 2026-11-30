"""Restaura o isolado E garante o usuario demo (necessario para o E2E).

O backup da Fase 2 e anterior a criacao do usuario demo, e os testes de migracao
resetam o schema. Este script:
  1. recria flexcurtail_fase2 a partir do dump
  2. garante o usuario demo (idempotente)
  3. reporta as contagens
"""

import pathlib
import subprocess
import sys

RAIZ = pathlib.Path("C:/Users/Josia Mirande/Desktop/Flexcurtail")
BIN = RAIZ / "backend/.venv/Lib/site-packages/pgserver/pginstall/bin"
ISO = "flexcurtail_fase2"

dumps = sorted((RAIZ / "backups").glob("flexcurtail-fase2-antes-fase5-*.dump"))
if not dumps:
    print("ERRO: dump base nao encontrado")
    sys.exit(1)
dump = dumps[0]


def psql(sql: str, db: str = "postgres") -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(BIN / "psql.exe"), "-h", "127.0.0.1", "-p", "59239", "-U", "postgres",
         "-d", db, "-t", "-A", "-c", sql],
        capture_output=True, text=True,
    )


psql(
    "select pg_terminate_backend(pid) from pg_stat_activity "
    f"where datname='{ISO}' and pid <> pg_backend_pid()"
)
psql(f'DROP DATABASE IF EXISTS "{ISO}"')
psql(f'CREATE DATABASE "{ISO}"')

r = subprocess.run(
    [str(BIN / "pg_restore.exe"), "-h", "127.0.0.1", "-p", "59239", "-U", "postgres",
     "-d", ISO, str(dump)],
    capture_output=True, text=True,
)
if r.returncode != 0:
    for ln in (r.stderr or "").splitlines()[:5]:
        print(f"  {ln}")

print(f"restaurado de: {dump.name}")
for t in ("event", "price_observation", "reconciliation", "evidence_association",
          "scenario", "calculation", "audit_event"):
    v = psql(f"select count(*) from {t}", ISO).stdout.strip()
    print(f"  {t:22} {v}")

# --- garante o usuario demo (o dump e anterior a ele)
from sqlalchemy import create_engine, text

eng = create_engine(
    "postgresql+psycopg://postgres:@127.0.0.1:59239/flexcurtail_fase2"
)
try:
    with eng.connect() as c:
        existe = c.execute(
            text('select count(*) from "user" where email = :e'),
            {"e": "demo@flexcurtail.test"},
        ).scalar_one()
finally:
    eng.dispose()

if existe == 0:
    print("\ncriando usuario demo (ausente no dump) ...")
    rr = subprocess.run(
        [str(RAIZ / "backend/.venv/Scripts/python.exe"),
         "-m", "app.cli", "criar-usuario",
         "--email", "demo@flexcurtail.test",
         "--senha", "demo12345",
         "--papel", "ADMIN",
         "--nome", "Demo"],
        cwd=str(RAIZ / "backend"),
        capture_output=True, text=True,
        env={
            "PATH": str(RAIZ / "backend/.venv/Scripts"),
            "SYSTEMROOT": "C:\\Windows",
            "FLEXCURTAIL_DATABASE_URL":
                "postgresql+psycopg://postgres:@127.0.0.1:59239/flexcurtail_fase2",
        },
    )
    print(f"  {(rr.stdout or rr.stderr or '').strip()[:120]}")
else:
    print("\nusuario demo ja existe")

v = psql('select count(*) from "user"', ISO).stdout.strip()
print(f"  usuarios: {v}")
print("\nISOLADO PRONTO")
