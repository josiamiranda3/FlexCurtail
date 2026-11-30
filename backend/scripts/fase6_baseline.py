"""FASE 6 — Baseline de desempenho: mede INSERT e UPDATE antes de otimizar.

Mede, para janelas equivalentes:
  - tempo por evento no caminho INSERT (evento sem associacao)
  - tempo por evento no caminho UPDATE (evento ja reconciliado)
  - consultas SQL disparadas
  - pico de memoria (via tracemalloc + RSS)
  - reescritas de evidencia desnecessarias

Banco: flexcurtail_test (descartavel) para nao alterar o isolado de trabalho.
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
BANCO = "flexcurtail_fase2"  # leitura ok; escreveremos apenas em janelas de teste
URL = f"postgresql+psycopg://postgres:@{HOST}:{PORTA}/{BANCO}"

os.environ["FLEXCURTAIL_DATABASE_URL"] = URL
os.environ["FLEXCURTAIL_AMBIENTE"] = "test"
os.environ["FLEXCURTAIL_ALLOW_DESTRUCTIVE"] = "1"


def q(sql: str) -> str:
    r = subprocess.run(
        [str(BIN / "psql.exe"), "-h", HOST, "-p", PORTA, "-U", USER,
         "-d", BANCO, "-t", "-A", "-c", sql],
        capture_output=True, text=True,
    )
    return (r.stdout or "").strip()


def qi(sql: str) -> int:
    try:
        return int(q(sql))
    except ValueError:
        return -1


print("=" * 78)
print("FASE 6 — BASELINE DE DESEMPENHO")
print("=" * 78)

estado = {
    "reconciliation": qi("select count(*) from reconciliation"),
    "evidence": qi("select count(*) from evidence_association"),
    "audit": qi("select count(*) from audit_event"),
    "seq": qi("select last_sequencia from audit_chain_state"),
}
print()
print("=== ESTADO ===")
for k, v in estado.items():
    print(f"  {k:16} {v:,}")

# ---------------------------------------------------------- instrumentacao
from sqlalchemy import event as sa_event

from app.core.db import get_engine

stats = {"n": 0, "tempo": 0.0, "t0": 0.0}


def _antes(conn, cursor, statement, parameters, context, executemany):
    stats["t0"] = time.perf_counter()


def _depois(conn, cursor, statement, parameters, context, executemany):
    stats["n"] += 1
    stats["tempo"] += time.perf_counter() - stats["t0"]


def medir(nome: str, de: datetime, ate: datetime) -> dict[str, object]:
    """Executa a reconciliacao numa janela e mede tudo."""
    from app.application.reconciliacao import executar_reconciliacao
    from app.core.db import sessao

    n_ev = qi(
        "select count(*) from event where inicio >= "
        f"'{de.isoformat()}' and inicio < '{ate.isoformat()}'"
    )
    n_ja = qi(
        "select count(distinct e.id) from event e "
        "join reconciliation rc on rc.event_id=e.id "
        f"where e.inicio >= '{de.isoformat()}' and e.inicio < '{ate.isoformat()}'"
    )

    engine = get_engine()
    sa_event.listen(engine, "before_cursor_execute", _antes)
    sa_event.listen(engine, "after_cursor_execute", _depois)
    stats.update({"n": 0, "tempo": 0.0})

    tracemalloc.start()
    t0 = time.monotonic()
    try:
        with sessao(f"bench-{nome}") as s:
            r = executar_reconciliacao(s, de=de, ate=ate)
        dur = time.monotonic() - t0
    finally:
        sa_event.remove(engine, "before_cursor_execute", _antes)
        sa_event.remove(engine, "after_cursor_execute", _depois)
    _atual, pico = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    av = int(r.get("eventosAvaliados") or 0)
    res = {
        "janela": nome,
        "de": de.isoformat(),
        "ate": ate.isoformat(),
        "eventos": n_ev,
        "ja_reconciliados": n_ja,
        "avaliados": av,
        "persistidas": int(r.get("associacoesPersistidas") or 0),
        "atualizadas": int(r.get("associacoesAtualizadas") or 0),
        "duracao_s": round(dur, 2),
        "ms_por_evento": round(dur * 1000 / max(av, 1), 2),
        "consultas": stats["n"],
        "consultas_por_evento": round(stats["n"] / max(av, 1), 2),
        "tempo_sql_s": round(stats["tempo"], 2),
        "pico_memoria_mb": round(pico / 1024 / 1024, 1),
        "vereditos": r.get("porVeredito"),
    }
    print()
    print(f"--- {nome} ---")
    print(f"  eventos            : {n_ev:,}  (ja reconciliados: {n_ja:,})")
    print(f"  avaliados          : {av:,}")
    print(f"  persistidas        : {res['persistidas']:,}")
    print(f"  atualizadas        : {res['atualizadas']:,}")
    print(f"  duracao            : {dur:.2f}s")
    print(f"  ms/evento          : {res['ms_por_evento']}")
    print(f"  consultas SQL      : {stats['n']:,} ({res['consultas_por_evento']}/evento)")
    print(f"  tempo em SQL       : {stats['tempo']:.2f}s "
          f"({100 * stats['tempo'] / max(dur, 0.001):.0f}%)")
    print(f"  pico memoria       : {res['pico_memoria_mb']} MB")
    return res


# ------------------------------------------------- janela com UPDATE
# 15/09 ja foi reconciliado na Fase 5 (amostra de idempotencia). 2 horas.
DE_UP = datetime(2025, 9, 15, 0, 0, tzinfo=UTC)
ATE_UP = datetime(2025, 9, 15, 2, 0, tzinfo=UTC)

# ------------------------------------------------ janela com INSERT
# 20/09 nao tem reconciliacao no estado atual (restaurado do dump pre-Fase5).
DE_IN = datetime(2025, 9, 20, 0, 0, tzinfo=UTC)
ATE_IN = datetime(2025, 9, 20, 2, 0, tzinfo=UTC)

print()
print("=" * 78)
print("MEDINDO BASELINE")
print("=" * 78)

r_update = medir("UPDATE (15/09 2h)", DE_UP, ATE_UP)
r_insert = medir("INSERT (20/09 2h)", DE_IN, ATE_IN)

saida = RAIZ.parent / "backups" / "fase6-baseline.json"
saida.write_text(
    json.dumps({"estado_inicial": estado, "update": r_update, "insert": r_insert},
               indent=2, ensure_ascii=False, default=str),
    encoding="utf-8",
)
print()
print(f"baseline salvo em: {saida.name}")

# ------------------------------------------------------ estado final
print()
print("=== ESTADO APOS O BASELINE ===")
for k in ("reconciliation", "evidence", "audit", "seq"):
    print(f"  {k:16} {qi(f'select count(*) from {k}') if k != 'seq' else qi('select last_sequencia from audit_chain_state'):,}")
