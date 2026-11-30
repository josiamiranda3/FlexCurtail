"""FASE 5.8 — Teste de idempotencia sobre uma amostra do mes ja processado.

Reexecuta UM lote de 1 dia (e nao o mes inteiro) e confirma:
  - 0 novas associacoes
  - atualizacoes nas existentes
  - contagens globais inalteradas
  - evidencias preservadas (5 por associacao)
  - auditoria integra
"""

import os
import pathlib
import sys
import time
from datetime import UTC, datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.application.reconciliacao import executar_reconciliacao
from app.core.db import sessao

ISO = "flexcurtail_fase2"
URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "")

# Amostra: 15/09 (meio do periodo, ja processado no lote 2).
DE = datetime(2025, 9, 15, tzinfo=UTC)
ATE = datetime(2025, 9, 16, tzinfo=UTC)

falhas: list[str] = []


def check(nome: str, ok: bool, detalhe: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {nome}" + (f" — {detalhe}" if detalhe else ""))
    if not ok:
        falhas.append(nome)
    return ok


def foto() -> dict[str, int]:
    with sessao("foto-idem") as s:
        return {
            "reconciliation": s.execute(
                text("select count(*) from reconciliation")
            ).scalar_one(),
            "evidence": s.execute(
                text("select count(*) from evidence_association")
            ).scalar_one(),
            "audit": s.execute(text("select count(*) from audit_event")).scalar_one(),
            "seq": s.execute(
                text("select last_sequencia from audit_chain_state")
            ).scalar_one(),
        }


print("=" * 78)
print("FASE 5.8 — IDEMPOTENCIA (amostra de 1 dia)")
print("=" * 78)
print(f"  banco  : {URL}")
print(f"  amostra: [{DE.isoformat()}, {ATE.isoformat()})")

# --- guarda de identidade
eng_ok = ISO in URL
check("banco isolado", eng_ok, URL)
if not eng_ok:
    sys.exit(2)

with sessao("conta-evt") as s:
    n_evt = s.execute(
        text("select count(*) from event where inicio >= :d and inicio < :a"),
        {"d": DE, "a": ATE},
    ).scalar_one()
print(f"  eventos: {n_evt:,}")

antes = foto()
print()
print("=== ANTES ===")
for k, v in antes.items():
    print(f"  {k:16} {v:,}")

# --- evidencia de um caso, para comparar depois
with sessao("caso") as s:
    caso = s.execute(
        text(
            "select rc.id, rc.veredito, rc.confianca, rc.justificativa "
            "from reconciliation rc join event e on e.id = rc.event_id "
            "where e.inicio >= :d and e.inicio < :a order by rc.id limit 1"
        ),
        {"d": DE, "a": ATE},
    ).first()
print()
print(f"  caso de referencia: {caso[0]} veredito={caso[1]} conf={caso[2]}")

# --- reexecuta
print()
print("=== REEXECUTANDO (mesma janela) ===")
t0 = time.monotonic()
with sessao("idem") as s:
    r = executar_reconciliacao(s, de=DE, ate=ATE)
dur = time.monotonic() - t0

print(f"  avaliados   : {r['eventosAvaliados']:,}")
print(f"  persistidas : {r['associacoesPersistidas']:,}")
print(f"  atualizadas : {r['associacoesAtualizadas']:,}")
print(f"  tempo       : {dur:.1f}s")

depois = foto()
print()
print("=== DEPOIS ===")
for k, v in depois.items():
    print(f"  {k:16} {v:,}")

# ------------------------------------------------------- verificacoes
print()
print("=" * 78)
print("VERIFICACOES DE IDEMPOTENCIA")
print("=" * 78)

check("0 novas associacoes", r["associacoesPersistidas"] == 0,
      f"{r['associacoesPersistidas']}")
check("atualizou as existentes", r["associacoesAtualizadas"] == n_evt,
      f"{r['associacoesAtualizadas']} de {n_evt}")
check("contagem de reconciliation inalterada",
      depois["reconciliation"] == antes["reconciliation"],
      f"{antes['reconciliation']:,} -> {depois['reconciliation']:,}")
check("contagem de evidence inalterada",
      depois["evidence"] == antes["evidence"],
      f"{antes['evidence']:,} -> {depois['evidence']:,}")
check("auditoria avancou (1 evento por execucao)",
      depois["audit"] == antes["audit"] + 1,
      f"{antes['audit']} -> {depois['audit']}")
check("last_sequencia coerente com audit",
      depois["seq"] == depois["audit"],
      f"{depois['seq']} vs {depois['audit']}")

# --- duplicidades e evidencias
with sessao("pos-idem") as s:
    dup = s.execute(
        text(
            "select count(*) from (select event_id, price_observation_id, count(*) c "
            "from reconciliation group by 1,2 having count(*) > 1) x"
        )
    ).scalar_one()
    sem5 = s.execute(
        text(
            "select count(*) from (select reconciliation_id, count(*) c "
            "from evidence_association group by 1) x where c <> 5"
        )
    ).scalar_one()
    quebrados = s.execute(
        text(
            "select count(*) from (select sequencia, hash_anterior, "
            "lag(hash_atual) over (order by sequencia) as ant from audit_event) x "
            "where sequencia > 1 and hash_anterior is distinct from ant"
        )
    ).scalar_one()
    caso_depois = s.execute(
        text(
            "select veredito, confianca, justificativa from reconciliation "
            "where id = :i"
        ),
        {"i": caso[0]},
    ).first()
    art = s.execute(
        text("select count(*) from raw_artifact")
    ).scalar_one()

check("sem duplicidades apos reexecucao", dup == 0, f"{dup}")
check("5 evidencias preservadas", sem5 == 0, f"{sem5} fora do padrao")
check("cadeia de auditoria integra", quebrados == 0, f"{quebrados} elos quebrados")
check("artefatos reutilizados (nao duplicados)", art == 3, f"{art} artefatos")

print()
print("  caso de referencia apos reexecucao:")
print(f"    antes : veredito={caso[1]} conf={caso[2]}")
print(f"    depois: veredito={caso_depois[0]} conf={caso_depois[1]}")
check("veredito estavel", caso[1] == caso_depois[0],
      f"{caso[1]} == {caso_depois[0]}")
check("confianca estavel", caso[2] == caso_depois[1],
      f"{caso[2]} == {caso_depois[1]}")

print()
print("=" * 78)
if falhas:
    print(f"RESULTADO: {len(falhas)} FALHA(S)")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(1)
print("RESULTADO: IDEMPOTENCIA COMPROVADA")
print("=" * 78)
