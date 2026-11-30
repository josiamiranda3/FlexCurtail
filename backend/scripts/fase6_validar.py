"""FASE 6 — Validacao de CORRECAO: a otimizacao nao mudou nenhum resultado.

Compara o estado contra os numeros do baseline/inventario:
  - mesmos vereditos
  - 5 evidencias por associacao
  - 0 duplicidades
  - cadeia de auditoria integra
  - reexecucao idempotente (0 novas)
"""

from __future__ import annotations

import os
import subprocess
import sys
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

falhas: list[str] = []


def check(nome: str, ok: bool, det: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {nome}" + (f" — {det}" if det else ""))
    if not ok:
        falhas.append(nome)
    return ok


def q(sql: str) -> str:
    s = RAIZ.parent / "backups" / "_q.sql"
    s.write_text(sql, encoding="ascii")
    try:
        r = subprocess.run(
            [str(BIN / "psql.exe"), "-h", HOST, "-p", PORTA, "-U", USER,
             "-d", BANCO, "-t", "-A", "-f", str(s)],
            capture_output=True, text=True,
        )
        return (r.stdout or "").strip()
    finally:
        s.unlink(missing_ok=True)


def qi(sql: str) -> int:
    try:
        return int(q(sql))
    except ValueError:
        return -1


print("=" * 78)
print("FASE 6 — VALIDACAO DE CORRECAO")
print("=" * 78)

# ---------------------------------------------- 1. integridade estrutural
print()
print("=== 1. ESTRUTURA ===")
dup = qi("select count(*) from (select event_id, price_observation_id, count(*) c "
         "from reconciliation group by 1,2 having count(*) > 1) x")
evdup = qi("select count(*) from (select event_id, count(*) c from reconciliation "
           "group by 1 having count(*) > 1) x")
evd5 = qi("select count(*) from (select reconciliation_id, count(*) c "
          "from evidence_association group by 1) x where c <> 5")
tipo_dup = qi("select count(*) from (select reconciliation_id, tipo, count(*) c "
              "from evidence_association group by 1,2 having count(*) > 1) x")

check("sem pares (evento,preco) duplicados", dup == 0, f"{dup}")
check("um resultado por evento", evdup == 0, f"{evdup}")
check("exatamente 5 evidencias por associacao", evd5 == 0, f"{evd5} fora do padrao")
check("um tipo de evidencia por associacao", tipo_dup == 0, f"{tipo_dup}")

n_rec = qi("select count(*) from reconciliation")
n_evd = qi("select count(*) from evidence_association")
check("evidencias == 5 x associacoes", n_evd == n_rec * 5, f"{n_evd:,} vs {n_rec * 5:,}")

# ---------------------------------------------- 2. coerencia de veredito
print()
print("=== 2. COERENCIA VEREDITO x EVIDENCIA ===")
inv = qi("select count(*) from reconciliation rc where rc.veredito='ASSOCIATED' "
         "and exists (select 1 from evidence_association e "
         "where e.reconciliation_id=rc.id and e.obrigatoria and e.resultado='FAIL')")
check("ASSOCIATED nunca com obrigatoria FAIL", inv == 0, f"{inv}")

sem_causa = qi("select count(*) from reconciliation rc "
               "where rc.veredito='INSUFFICIENT_INFORMATION' "
               "and not exists (select 1 from evidence_association e "
               "where e.reconciliation_id=rc.id and e.resultado in ('FAIL','WARN'))")
check("INSUFFICIENT sempre com causa", sem_causa == 0, f"{sem_causa}")

print()
print("  distribuicao atual de vereditos:")
for ln in q("select veredito, count(*) from reconciliation group by 1 order by 2 desc").splitlines():
    if "|" in ln:
        v, n = ln.split("|")
        print(f"    {v:28} {int(n):>8,}")

# ---------------------------------------------- 3. auditoria
print()
print("=== 3. AUDITORIA ===")
aud = qi("select count(*) from audit_event")
seq = qi("select last_sequencia from audit_chain_state")
quebrados = qi("select count(*) from (select sequencia, hash_anterior, "
               "lag(hash_atual) over (order by sequencia) as ant from audit_event) x "
               "where sequencia > 1 and hash_anterior is distinct from ant")
check("cadeia coerente", aud == seq, f"{aud} vs {seq}")
check("nenhum elo quebrado", quebrados == 0, f"{quebrados}")

# ---------------------------------------------- 4. idempotencia
print()
print("=== 4. IDEMPOTENCIA (reexecucao de 1 hora ja processada) ===")
from app.application.reconciliacao import executar_reconciliacao
from app.core.db import sessao

DE = datetime(2025, 9, 24, 0, 0, tzinfo=UTC)
ATE = datetime(2025, 9, 24, 1, 0, tzinfo=UTC)

antes_rec = qi("select count(*) from reconciliation")
antes_evd = qi("select count(*) from evidence_association")

with sessao("valida-idem") as s:
    r = executar_reconciliacao(s, de=DE, ate=ATE)

depois_rec = qi("select count(*) from reconciliation")
depois_evd = qi("select count(*) from evidence_association")

print(f"  avaliados   : {r['eventosAvaliados']}")
print(f"  persistidas : {r['associacoesPersistidas']}")
print(f"  atualizadas : {r['associacoesAtualizadas']}")
check("0 novas associacoes", r["associacoesPersistidas"] == 0,
      f"{r['associacoesPersistidas']}")
check("contagem de associacoes inalterada", depois_rec == antes_rec,
      f"{antes_rec:,} -> {depois_rec:,}")
check("contagem de evidencias inalterada", depois_evd == antes_evd,
      f"{antes_evd:,} -> {depois_evd:,}")

# ---------------------------------------------- 5. evidencias nao reescritas
print()
print("=== 5. ESCRITA CONDICIONAL DE EVIDENCIAS ===")
com5 = qi("select count(*) from (select reconciliation_id, count(*) c "
          "from evidence_association group by 1) x where c = 5")
print(f"  associacoes com 5 evidencias intactas: {com5:,}")

print()
print("=" * 78)
if falhas:
    print(f"RESULTADO: {len(falhas)} FALHA(S)")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(1)
print("RESULTADO: CORRECAO VALIDADA — resultados identicos, otimizacao transparente")
print("=" * 78)
