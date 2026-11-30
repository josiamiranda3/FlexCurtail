"""Compara colunas do ORM com as colunas reais do banco.

Detecta divergências entre `app.persistence.schema` e o schema aplicado pelas
migrations — a causa dos `NotNullViolation` em INSERT.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from sqlalchemy import create_engine, inspect  # noqa: E402

from app.persistence.schema import Base  # noqa: E402

url = os.environ["FLEXCURTAIL_DATABASE_URL"]
engine = create_engine(url, future=True)
inspetor = inspect(engine)

problemas = 0
with engine.connect() as conn:
    for tabela, meta in Base.metadata.tables.items():
        reais = {c["name"]: c for c in inspetor.get_columns(tabela)}
        orm = {c.name: c for c in meta.columns}

        faltando_no_orm = set(reais) - set(orm)
        faltando_no_banco = set(orm) - set(reais)

        if faltando_no_orm:
            problemas += 1
            print(f"[{tabela}] colunas no BANCO mas nao no ORM: {sorted(faltando_no_orm)}")
        if faltando_no_banco:
            problemas += 1
            print(f"[{tabela}] colunas no ORM mas nao no BANCO: {sorted(faltando_no_banco)}")

        # NOT NULL sem default no banco e ausente do ORM => INSERT quebra.
        for nome in faltando_no_orm:
            col = reais[nome]
            if not col["nullable"] and col.get("default") is None:
                print(f"    -> {tabela}.{nome} e NOT NULL sem default: INSERT vai falhar")

print()
print("problemas encontrados:", problemas)
