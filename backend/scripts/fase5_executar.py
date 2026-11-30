"""FASE 5 — Execucao integral de setembro/2025.

Processa [01/09/2025 00:00 UTC, 01/10/2025 00:00 UTC) em lotes contiguos,
registrando progresso por lote. Sem lacunas, sem sobreposicao.

Banco: flexcurtail_fase2 (verificado por current_database()).
"""

import json
import os
import pathlib
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text

RAIZ = pathlib.Path("C:/Users/Josia Mirande/Desktop/Flexcurtail")
BIN = RAIZ / "backend/.venv/Lib/site-packages/pgserver/pginstall/bin"
ISO = "flexcurtail_fase2"

DE = datetime(2025, 9, 1, tzinfo=UTC)
ATE = datetime(2025, 10, 1, tzinfo=UTC)  # EXCLUSIVO

# Limite da API e 31 dias; usamos 4 lotes de ~7-8 dias para granularidade
# de progresso e recuperacao. Contiguos, sem sobreposicao.
LIMITE_LOTE_DIAS = 8

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "")
print("=" * 78)
print("FASE 5 — EXECUCAO INTEGRAL DE SETEMBRO/2025")
print("=" * 78)
print(f"  periodo : [{DE.isoformat()}, {ATE.isoformat()})")
print(f"  banco   : {URL}")

# ------------------------------------------------- guarda de identidade
eng = create_engine(URL)
try:
    with eng.connect() as c:
        nome = c.execute(text("select current_database()")).scalar_one()
finally:
    eng.dispose()

if nome != ISO:
    print(f"\nABORTADO: banco efetivo e {nome!r}, esperado {ISO!r}")
    sys.exit(2)
print(f"  identity: current_database() = {nome}  OK")

# ------------------------------------------------ registros ja existentes
def psql(sql: str) -> str:
    r = subprocess.run(
        [str(BIN / "psql.exe"), "-h", "127.0.0.1", "-p", "59239", "-U", "postgres",
         "-d", ISO, "-t", "-A", "-c", sql],
        capture_output=True, text=True,
    )
    return (r.stdout or "").strip()


print()
print("=== ESTADO INICIAL ===")
n_rec_ini = int(psql("select count(*) from reconciliation"))
n_evd_ini = int(psql("select count(*) from evidence_association"))
seq_ini = psql("select last_sequencia from audit_chain_state")
print(f"  reconciliation       : {n_rec_ini:,}")
print(f"  evidence_association : {n_evd_ini:,}")
print(f"  last_sequencia        : {seq_ini}")

# ----------------------------------------------------- monta os lotes
lotes: list[tuple[datetime, datetime]] = []
cursor = DE
while cursor < ATE:
    fim = min(cursor + timedelta(days=LIMITE_LOTE_DIAS), ATE)
    lotes.append((cursor, fim))
    cursor = fim

print()
print(f"=== LOTES ({len(lotes)}, contiguos, sem sobreposicao) ===")
for i, (d, a) in enumerate(lotes, 1):
    n = int(
        psql(
            "select count(*) from event where inicio >= "
            f"'{d.isoformat()}' and inicio < '{a.isoformat()}'"
        )
    )
    dias = (a - d).total_seconds() / 86400
    print(f"  lote {i}: [{d.date()}, {a.date()})  {dias:.0f} dias  {n:>7,} eventos")

# Verifica que a soma dos lotes == total do periodo.
soma = 0
for d, a in lotes:
    soma += int(
        psql(
            "select count(*) from event where inicio >= "
            f"'{d.isoformat()}' and inicio < '{a.isoformat()}'"
        )
    )
n_periodo = int(
    psql(
        "select count(*) from event where inicio >= "
        f"'{DE.isoformat()}' and inicio < '{ATE.isoformat()}'"
    )
)
print()
print(f"  soma dos lotes : {soma:,}")
print(f"  total periodo  : {n_periodo:,}")
if soma != n_periodo:
    print("ABORTADO: os lotes nao cobrem o periodo exatamente.")
    sys.exit(2)
print("  contiguidade: OK (soma == total)")

# ---------------------------------------------------------- execucao
# Imports apos a guarda de identidade do banco: se o alvo estiver errado,
# o script aborta ANTES de importar qualquer coisa que escreva.
from app.application.reconciliacao import executar_reconciliacao  # noqa: E402
from app.core.db import sessao  # noqa: E402

print()
print("=" * 78)
print("EXECUTANDO")
print("=" * 78)

resultados: list[dict[str, object]] = []
t_global = time.monotonic()

for i, (d, a) in enumerate(lotes, 1):
    print()
    print(f"--- lote {i}/{len(lotes)}: [{d.isoformat()}, {a.isoformat()}) ---", flush=True)
    t0 = time.monotonic()
    erro = None
    r: dict[str, object] = {}
    try:
        with sessao(f"f5-lote-{i}") as s:
            r = executar_reconciliacao(s, de=d, ate=a)
    except Exception as exc:  # noqa: BLE001
        erro = f"{type(exc).__name__}: {exc}"
        print(f"  ERRO: {erro}", flush=True)
    dur = time.monotonic() - t0

    if erro:
        resultados.append(
            {"lote": i, "de": d.isoformat(), "ate": a.isoformat(),
             "erro": erro, "duracao_s": round(dur, 2)}
        )
        print("  INTERROMPENDO: lote falhou. Estado preservado ate aqui.")
        break

    av = r.get("eventosAvaliados", 0)
    pv = r.get("porVeredito", {})
    resultados.append(
        {
            "lote": i,
            "de": d.isoformat(),
            "ate": a.isoformat(),
            "execucao": r.get("executionId"),
            "avaliados": av,
            "persistidas": r.get("associacoesPersistidas"),
            "atualizadas": r.get("associacoesAtualizadas"),
            "porVeredito": pv,
            "duracao_s": round(dur, 2),
            "ms_por_evento": round(dur * 1000 / max(av, 1), 2),
        }
    )
    print(f"  avaliados   : {av:,}")
    print(f"  persistidas : {r.get('associacoesPersistidas'):,}")
    print(f"  atualizadas : {r.get('associacoesAtualizadas'):,}")
    print(f"  ASSOCIATED  : {pv.get('ASSOCIATED', 0):,}")
    print(f"  INSUFFICIENT: {pv.get('INSUFFICIENT_INFORMATION', 0):,}")
    print(f"  tempo       : {dur:.1f}s ({dur * 1000 / max(av,1):.1f} ms/evento)", flush=True)

t_total = time.monotonic() - t_global

# --------------------------------------------------------- consolidado
print()
print("=" * 78)
print("RESULTADO CONSOLIDADO")
print("=" * 78)

tot_av = sum(int(r.get("avaliados", 0) or 0) for r in resultados)
tot_pers = sum(int(r.get("persistidas", 0) or 0) for r in resultados)
tot_atual = sum(int(r.get("atualizadas", 0) or 0) for r in resultados)
vereditos: dict[str, int] = {}
for r in resultados:
    for k, v in (r.get("porVeredito") or {}).items():  # type: ignore[union-attr]
        vereditos[str(k)] = vereditos.get(str(k), 0) + int(v)

print(f"  tempo total     : {t_total:.1f}s ({t_total/60:.1f} min)")
print(f"  eventos avaliados: {tot_av:,}")
print(f"  persistidas     : {tot_pers:,}")
print(f"  atualizadas     : {tot_atual:,}")
print(f"  eventos/segundo : {tot_av / t_total:,.1f}")
print(f"  ms por evento   : {t_total * 1000 / max(tot_av,1):.2f}")
print()
print("  vereditos:")
for k, v in sorted(vereditos.items()):
    print(f"    {k:28} {v:>8,}")

# --------------------------------------------------------- estado final
print()
print("=== ESTADO FINAL ===")
n_rec_fim = int(psql("select count(*) from reconciliation"))
n_evd_fim = int(psql("select count(*) from evidence_association"))
seq_fim = psql("select last_sequencia from audit_chain_state")
hash_fim = psql("select last_hash from audit_chain_state")
print(f"  reconciliation       : {n_rec_ini:,} -> {n_rec_fim:,} ({n_rec_fim - n_rec_ini:+,})")
print(f"  evidence_association : {n_evd_ini:,} -> {n_evd_fim:,} ({n_evd_fim - n_evd_ini:+,})")
print(f"  last_sequencia       : {seq_ini} -> {seq_fim}")
print(f"  last_hash            : {hash_fim[:32]}...")

# --------------------------------------------------------- salva relatorio
saida = RAIZ / "backups" / "fase5-execucao.json"
saida.write_text(
    json.dumps(
        {
            "periodo": {"de": DE.isoformat(), "ate": ATE.isoformat()},
            "lotes": resultados,
            "total": {
                "avaliados": tot_av,
                "persistidas": tot_pers,
                "atualizadas": tot_atual,
                "vereditos": vereditos,
                "duracao_s": round(t_total, 2),
                "eventos_por_segundo": round(tot_av / t_total, 1),
            },
            "estado": {
                "reconciliation_antes": n_rec_ini,
                "reconciliation_depois": n_rec_fim,
                "evidence_antes": n_evd_ini,
                "evidence_depois": n_evd_fim,
                "seq_antes": int(seq_ini),
                "seq_depois": int(seq_fim),
            },
        },
        indent=2,
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
print()
print(f"  resultado salvo em: {saida.name}")

falhou = any("erro" in r for r in resultados)
print()
print("=" * 78)
print("EXECUCAO INCOMPLETA" if falhou else "EXECUCAO COMPLETA")
print("=" * 78)
sys.exit(1 if falhou else 0)
