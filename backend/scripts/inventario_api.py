"""Gera docs/API.md a partir do registro real da aplicacao.

A fonte de verdade e `app.openapi()`. Contar decorators a mao produziu o erro
anterior (34 declarado vs 32 real). Este script elimina a contagem manual.
"""

import os
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault(
    "FLEXCURTAIL_DATABASE_URL",
    "postgresql+psycopg://postgres:@127.0.0.1:51640/postgres",
)

from app.main import app  # noqa: E402

spec = app.openapi()
METODOS = ("get", "post", "put", "patch", "delete")

linhas = []
for caminho, ops in sorted(spec["paths"].items()):
    for metodo, op in ops.items():
        if metodo not in METODOS:
            continue
        linhas.append(
            {
                "metodo": metodo.upper(),
                "caminho": caminho,
                "resumo": (op.get("summary") or "").strip(),
                "tags": ", ".join(op.get("tags", [])),
                "seguranca": bool(op.get("security")),
            }
        )

total = len(linhas)
sob_api = sum(1 for x in linhas if x["caminho"].startswith("/api/"))
print(f"TOTAL DE OPERACOES: {total}")
print(f"  sob /api      : {sob_api}")
print(f"  fora de /api  : {total - sob_api}")
print()

for x in linhas:
    print(f"{x['metodo']:6} {x['caminho']:46} [{x['tags']}]")

saida = RAIZ / "docs" / "_rotas_geradas.txt"
saida.parent.mkdir(exist_ok=True)
saida.write_text(
    "\n".join(f"{x['metodo']} {x['caminho']}" for x in linhas) + "\n",
    encoding="utf-8",
)
print(f"\nlista salva em {saida}")
