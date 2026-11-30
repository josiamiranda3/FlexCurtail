"""FASE 5 — Validacao da cobertura e integridade apos a execucao integral.

Somente leitura. Pode rodar enquanto a execucao acontece (le estado parcial)
ou depois (le estado final).
"""

import os
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text

RAIZ = pathlib.Path("C:/Users/Josia Mirande/Desktop/Flexcurtail")
BIN = RAIZ / "backend/.venv/Lib/site-packages/pgserver/pginstall/bin"
ISO = "flexcurtail_fase2"
URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "")

DE = "2025-09-01 00:00:00+00"
ATE = "2025-10-01 00:00:00+00"

falhas: list[str] = []


def check(nome: str, ok: bool, detalhe: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {nome}" + (f" — {detalhe}" if detalhe else ""))
    if not ok:
        falhas.append(nome)
    return ok


def q(sql: str) -> str:
    r = subprocess.run(
        [str(BIN / "psql.exe"), "-h", "127.0.0.1", "-p", "59239", "-U", "postgres",
         "-d", ISO, "-t", "-A", "-c", sql],
        capture_output=True, text=True,
    )
    return (r.stdout or "").strip()


def qi(sql: str) -> int:
    v = q(sql)
    try:
        return int(v)
    except ValueError:
        return -1


print("=" * 78)
print("FASE 5 — VALIDACAO DA COBERTURA E INTEGRIDADE")
print("=" * 78)

eng = create_engine(URL)
try:
    with eng.connect() as c:
        nome = c.execute(text("select current_database()")).scalar_one()
finally:
    eng.dispose()
if nome != ISO:
    print(f"ABORTADO: banco efetivo {nome!r}")
    sys.exit(2)
print(f"  banco: {nome}")

# ------------------------------------------------------ 1. COBERTURA
print()
print("=" * 78)
print("1. COBERTURA INTEGRAL")
print("=" * 78)

n_periodo = qi(
    f"select count(*) from event where inicio >= '{DE}' and inicio < '{ATE}'"
)
n_reconciliados = qi(
    "select count(distinct e.id) from event e "
    "join reconciliation rc on rc.event_id = e.id "
    f"where e.inicio >= '{DE}' and e.inicio < '{ATE}'"
)
n_sem = n_periodo - n_reconciliados

print(f"  eventos no periodo     : {n_periodo:,}")
print(f"  eventos com resultado  : {n_reconciliados:,}")
print(f"  eventos SEM resultado  : {n_sem:,}")
print(f"  cobertura              : {100 * n_reconciliados / max(n_periodo,1):.2f}%")

check("todos os eventos avaliados", n_sem == 0, f"{n_periodo:,}/{n_periodo:,}")
check("cobertura 222.096", n_reconciliados == 222096, f"{n_reconciliados:,}")

# fora do periodo
n_fora = qi(
    "select count(*) from reconciliation rc join event e on e.id = rc.event_id "
    f"where e.inicio < '{DE}' or e.inicio >= '{ATE}'"
)
check("nenhuma associacao fora do periodo", n_fora == 0, f"{n_fora}")

# --------------------------------------------------- 2. DISTRIBUICAO
print()
print("=" * 78)
print("2. DISTRIBUICAO DOS VEREDITOS")
print("=" * 78)
por_veredito: dict[str, int] = {}
for ln in q(
    "select veredito, count(*) from reconciliation rc "
    "join event e on e.id = rc.event_id "
    f"where e.inicio >= '{DE}' and e.inicio < '{ATE}' "
    "group by 1 order by 2 desc"
).splitlines():
    if "|" in ln:
        v, n = ln.split("|", 1)
        por_veredito[v.strip()] = int(n)
        print(f"  {v.strip():28} {int(n):>8,}")

total_v = sum(por_veredito.values())
print(f"  {'TOTAL':28} {total_v:>8,}")
check("soma dos vereditos == cobertura", total_v == n_reconciliados,
      f"{total_v:,} vs {n_reconciliados:,}")

# --------------------------------------------------- 3. EVIDENCIAS
print()
print("=" * 78)
print("3. EVIDENCIAS")
print("=" * 78)
n_sem5 = qi(
    "select count(*) from (select reconciliation_id, count(*) c "
    "from evidence_association group by 1) x where c <> 5"
)
check("todas com exatamente 5 evidencias", n_sem5 == 0, f"{n_sem5} fora do padrao")

n_evd = qi("select count(*) from evidence_association")
esperado_evd = n_reconciliados * 5
check("5 evidencias por associacao (total)", n_evd == esperado_evd,
      f"{n_evd:,} (esperado {esperado_evd:,})")

print()
print("  por tipo/resultado:")
for ln in q(
    "select tipo, resultado, count(*) from evidence_association "
    "group by 1,2 order by 1,2"
).splitlines():
    if "|" in ln:
        t, res, n = ln.split("|")
        print(f"    {t:12} {res:6} {int(n):>9,}")

# --------------------------------------------------- 4. COERENCIA
print()
print("=" * 78)
print("4. COERENCIA VEREDITO x EVIDENCIA")
print("=" * 78)
n_ok = qi(
    "select count(*) from reconciliation rc where rc.veredito='ASSOCIATED' "
    "and exists (select 1 from evidence_association e "
    "where e.reconciliation_id=rc.id and e.obrigatoria and e.resultado='FAIL')"
)
check("ASSOCIATED nunca com obrigatoria FAIL", n_ok == 0, f"{n_ok} violacoes")

n_sem_causa = qi(
    "select count(*) from reconciliation rc where rc.veredito='INSUFFICIENT_INFORMATION' "
    "and not exists (select 1 from evidence_association e "
    "where e.reconciliation_id=rc.id and e.resultado in ('FAIL','WARN'))"
)
check("INSUFFICIENT sempre com causa", n_sem_causa == 0, f"{n_sem_causa} sem causa")

# --------------------------------------------------- 5. DUPLICIDADES
print()
print("=" * 78)
print("5. DUPLICIDADES")
print("=" * 78)
d1 = qi(
    "select count(*) from (select event_id, price_observation_id, count(*) c "
    "from reconciliation group by 1,2 having count(*) > 1) x"
)
d2 = qi(
    "select count(*) from (select event_id, count(*) c "
    "from reconciliation group by 1 having count(*) > 1) x"
)
d3 = qi(
    "select count(*) from (select reconciliation_id, tipo, count(*) c "
    "from evidence_association group by 1,2 having count(*) > 1) x"
)
check("pares (evento, preco) unicos", d1 == 0, f"{d1}")
check("um resultado por evento", d2 == 0, f"{d2}")
check("um tipo de evidencia por associacao", d3 == 0, f"{d3}")

# --------------------------------------------------- 6. CMO/PLD
print()
print("=" * 78)
print("6. SEPARACAO CMO / PLD")
print("=" * 78)
crz1 = qi(
    "select count(*) from reconciliation rc "
    "join price_observation p on p.id = rc.price_observation_id "
    "where p.tipo_preco <> 'CMO'"
)
check("toda associacao usa CMO", crz1 == 0, f"{crz1} com outro tipo")

crz2 = qi(
    "select count(*) from price_observation where source_id='ONS' and tipo_preco='PLD'"
)
crz3 = qi(
    "select count(*) from price_observation where source_id='CCEE' and tipo_preco='CMO'"
)
check("PLD nao existe sob ONS", crz2 == 0, f"{crz2}")
check("CMO nao existe sob CCEE", crz3 == 0, f"{crz3}")

# --------------------------------------------------- 7. VALORES
print()
print("=" * 78)
print("7. VALORES E UNIDADES")
print("=" * 78)
n_inf = qi(
    "select count(*) from price_observation where preco is null "
    "or preco = 'NaN'::numeric or preco = 'Infinity'::numeric"
)
check("sem precos nao finitos/nulos", n_inf == 0, f"{n_inf}")

n_neg = qi("select count(*) from price_observation where preco < 0")
print(f"  precos negativos (validos, preservados): {n_neg:,}")

n_unid = qi(
    "select count(*) from price_observation where tipo_preco='CMO' "
    "and unidade_preco <> 'BRL/MWh'"
)
check("CMO em BRL/MWh", n_unid == 0, f"{n_unid} fora do padrao")

# --------------------------------------------------- 8. AUDITORIA
print()
print("=" * 78)
print("8. AUDITORIA")
print("=" * 78)
aud = qi("select count(*) from audit_event")
seq = qi("select last_sequencia from audit_chain_state")
hashc = q("select last_hash from audit_chain_state")
print(f"  audit_event    : {aud:,}")
print(f"  last_sequencia : {seq:,}")
print(f"  last_hash      : {hashc[:32]}...")
check("cadeia coerente", aud == seq, f"{aud} vs {seq}")

quebrados = qi(
    "select count(*) from (select sequencia, hash_anterior, "
    "lag(hash_atual) over (order by sequencia) as ant from audit_event) x "
    "where sequencia > 1 and hash_anterior is distinct from ant"
)
check("nenhum elo quebrado", quebrados == 0, f"{quebrados}")

# --------------------------------------------------- 9. HASHES
print()
print("=" * 78)
print("9. HASHES DOS ARTEFATOS")
print("=" * 78)
for ln in q(
    "select nome_arquivo, left(hash_sha256,16), tamanho_bytes "
    "from raw_artifact order by coletado_em"
).splitlines():
    if "|" in ln:
        nome, h, tam = ln.split("|")
        print(f"  {nome:36} {h}... {int(tam):>10,} bytes")

# eventos rastreiam o artefato?
n_rastreio = qi(
    "select count(*) from event where hash_artefato is not null"
)
check("eventos com hash do artefato", n_rastreio == n_periodo,
      f"{n_rastreio:,}/{n_periodo:,}")

# --------------------------------------------------- RESUMO
print()
print("=" * 78)
if falhas:
    print(f"RESULTADO: {len(falhas)} FALHA(S)")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(1)
print("RESULTADO: TODAS AS VERIFICACOES PASSARAM")
print("=" * 78)
