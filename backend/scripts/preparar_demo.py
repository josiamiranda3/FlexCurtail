"""Prepara o ambiente de demonstração em um único comando.

Por que existe: os testes de migração executam `alembic downgrade base`, que
APAGA todas as tabelas. Rodar a suíte completa depois de preparar a demo deixa o
banco vazio. Este script restaura o estado demonstrável de forma idempotente.

Uso:
    python scripts/preparar_demo.py
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

if "FLEXCURTAIL_DATABASE_URL" not in os.environ:
    print("ERRO: FLEXCURTAIL_DATABASE_URL nao definida.", file=sys.stderr)
    sys.exit(2)

from app.application.ingestao import ingerir_eventos, ingerir_precos  # noqa: E402
from app.application.reconciliacao import executar_reconciliacao  # noqa: E402
from app.cli import criar_usuario  # noqa: E402
from app.core.db import sessao  # noqa: E402

ANO = 2025
MES = 9


def main() -> int:
    print("1/3 usuario de demonstracao ...", flush=True)
    print("   ", criar_usuario(
        "demo@flexcurtail.test", "demo12345", "ADMIN", "Demo"
    ), flush=True)

    print("2/3 ingestao de dados reais da ONS ...", flush=True)
    with sessao() as s:
        r_precos = ingerir_precos(s, ano=ANO)
    print(f"    precos: {r_precos['estado']} "
          f"({r_precos.get('registrosValidos', 0)} validos)", flush=True)

    with sessao() as s:
        r_eventos = ingerir_eventos(s, ano=ANO, mes=MES)
    print(f"    eventos: {r_eventos['estado']} "
          f"({r_eventos.get('registrosValidos', 0)} validos)", flush=True)

    print("3/3 reconciliacao ...", flush=True)
    with sessao() as s:
        r = executar_reconciliacao(
            s,
            de=datetime(ANO, MES, 1, tzinfo=UTC),
            ate=datetime(ANO, MES, 2, tzinfo=UTC),
        )
    print(f"    {r['eventosAvaliados']} eventos | "
          f"associacoes novas: {r['associacoesPersistidas']} | "
          f"atualizadas: {r['associacoesAtualizadas']}", flush=True)
    print(f"    vereditos: {r['porVeredito']}", flush=True)

    falhou = any(
        x.get("estado") == "FAILED" for x in (r_precos, r_eventos)
    )
    print()
    print("DEMO PRONTA" if not falhou else "DEMO INCOMPLETA")
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main())
