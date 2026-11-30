"""Ingere dados REAIS da ONS para demonstração.

Não é teste: é o comando operacional da demo. Baixa um mês de constrained-off
eólico e o CMO anual, preserva os artefatos com hash e popula o banco.

Uso:
    python -m app.cli ingerir-ons --ano 2025 --mes 9
"""

from __future__ import annotations

import argparse
import sys

from app.application.ingestao import ingerir_eventos, ingerir_precos
from app.core.db import sessao


def ingerir(ano: int, mes: int) -> int:
    print(f"[1/2] CMO anual {ano} ...", flush=True)
    with sessao() as s:
        r = ingerir_precos(s, ano=ano)
    print(f"      {r}", flush=True)

    print(f"[2/2] Constrained-off eolico {ano}-{mes:02d} ...", flush=True)
    with sessao() as s:
        r2 = ingerir_eventos(s, ano=ano, mes=mes)
    print(f"      {r2}", flush=True)

    falhou = r.get("estado") == "FAILED" or r2.get("estado") == "FAILED"
    return 1 if falhou else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli ingerir-ons")
    p.add_argument("--ano", type=int, required=True)
    p.add_argument("--mes", type=int, required=True)
    a = p.parse_args(argv)
    return ingerir(a.ano, a.mes)


if __name__ == "__main__":
    sys.exit(main())
