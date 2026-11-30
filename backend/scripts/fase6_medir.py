"""FASE 6 — Medicao limpa: INSERT e UPDATE em janelas virgens.

Garante janelas sem reconciliacao previa para medir INSERT de verdade, e depois
reexecuta a mesma janela para medir UPDATE.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

BIN = RAIZ / ".venv/Lib/site-packages/pgserver/pginstall/bin"
HOST, PORTA, USER = "127.0.0.1", "59239", "postgres"
BANCO = "flexcurtail_fase2"
URL = f"postgresql+psycopg://postgres:@{HOST}:{PORTA}/{BANCO}"

os.environ["FLEXCURTAIL_DATABASE_URL"] = URL
os.environ["FLEXCURTAIL_AMBIENTE"] = "test"
os.environ["FLEXCURTAIL_ALLOW_DESTRUCTIVE"] = "1"


def qi(sql: str) -> int:
    r = subprocess.run(
        [str(BIN / "psql.exe"), "-h", HOST, "-p", PORTA, "-U", USER,
         "-d", BANCO, "-t", "-A", "-c", sql],
        capture_output=True, text=True,
    )
    try:
        return int((r.stdout or "").strip())
    except ValueError:
        return -1


from sqlalchemy import event as sa_event

from app.application.reconciliacao import executar_reconciliacao
from app.core.db import get_engine, sessao

stats = {"n": 0, "tempo": 0.0, "t0": 0.0}


def _antes(conn, cursor, statement, parameters, context, executemany):
    stats["t0"] = time.perf_counter()


def _depois(conn, cursor, statement, parameters, context, executemany):
    stats["n"] += 1
    stats["tempo"] += time.perf_counter() - stats["t0"]


def executar(de: datetime, ate: datetime, rotulo: str) -> dict[str, object]:
    engine = get_engine()
    sa_event.listen(engine, "before_cursor_execute", _antes)
    sa_event.listen(engine, "after_cursor_execute", _depois)
    stats.update({"n": 0, "tempo": 0.0})
    tracemalloc.start()
    t0 = time.monotonic()
    try:
        with sessao(f"m-{rotulo}") as s:
            r = executar_reconciliacao(s, de=de, ate=ate)
        dur = time.monotonic() - t0
    finally:
        sa_event.remove(engine, "before_cursor_execute", _antes)
        sa_event.remove(engine, "after_cursor_execute", _depois)
    _a, pico = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    av = int(r.get("eventosAvaliados") or 0)
    return {
        "rotulo": rotulo,
        "avaliados": av,
        "persistidas": int(r.get("associacoesPersistidas") or 0),
        "atualizadas": int(r.get("associacoesAtualizadas") or 0),
        "duracao_s": round(dur, 3),
        "ms_por_evento": round(dur * 1000 / max(av, 1), 3),
        "consultas": stats["n"],
        "consultas_por_evento": round(stats["n"] / max(av, 1), 2),
        "tempo_sql_s": round(stats["tempo"], 3),
        "pico_memoria_mb": round(pico / 1024 / 1024, 2),
        "vereditos": r.get("porVeredito"),
    }


# Janela virgem: 22/09 nao tem reconciliacao (estado restaurado pre-Fase5).
DE = datetime(2025, 9, 24, 0, 0, tzinfo=UTC)
ATE = datetime(2025, 9, 24, 3, 0, tzinfo=UTC)

n_antes = qi(
    "select count(distinct e.id) from event e join reconciliation rc "
    "on rc.event_id=e.id where e.inicio >= "
    f"'{DE.isoformat()}' and e.inicio < '{ATE.isoformat()}'"
)
n_ev = qi(
    "select count(*) from event where inicio >= "
    f"'{DE.isoformat()}' and inicio < '{ATE.isoformat()}'"
)

print("=" * 78)
print("FASE 6 — MEDICAO LIMPA (janela virgem, INSERT depois UPDATE)")
print("=" * 78)
print(f"  janela  : [{DE.isoformat()}, {ATE.isoformat()})")
print(f"  eventos : {n_ev:,}")
print(f"  ja reconciliados antes: {n_antes:,}  "
      f"({'VIRGEM' if n_antes == 0 else 'ATENCAO: nao virgem'})")

print()
print("=== A. INSERT ===")
a = executar(DE, ATE, "insert")
for k in ("avaliados", "persistidas", "atualizadas", "duracao_s",
          "ms_por_evento", "consultas", "consultas_por_evento",
          "tempo_sql_s", "pico_memoria_mb"):
    print(f"  {k:22} {a[k]}")

print()
print("=== B. UPDATE (mesma janela, agora ja reconciliada) ===")
b = executar(DE, ATE, "update")
for k in ("avaliados", "persistidas", "atualizadas", "duracao_s",
          "ms_por_evento", "consultas", "consultas_por_evento",
          "tempo_sql_s", "pico_memoria_mb"):
    print(f"  {k:22} {b[k]}")

print()
print("=== COMPARACAO ===")
print(f"  INSERT: {a['ms_por_evento']} ms/evento")
print(f"  UPDATE: {b['ms_por_evento']} ms/evento")
if b["ms_por_evento"]:
    print(f"  razao UPDATE/INSERT: {a['ms_por_evento'] / b['ms_por_evento']:.2f}x mais rapido")
print(f"  consultas/evento: {a['consultas_por_evento']} -> {b['consultas_por_evento']}")

saida = RAIZ.parent / "backups" / "fase6-depois.json"
saida.write_text(
    json.dumps({"insert": a, "update": b}, indent=2, ensure_ascii=False, default=str),
    encoding="utf-8",
)
print()
print(f"salvo em {saida.name}")
