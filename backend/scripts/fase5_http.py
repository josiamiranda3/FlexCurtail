"""FASE 5.9 — Teste de recuperacao HTTP do detalhe de reconciliacao.

Consulta GET /api/v1/reconciliations/{id} para associacoes em posicoes
estrategicas, comprovando que o endpoint nao depende da primeira pagina.

Requer um servidor apontando para o banco ISOLADO. Usa :8010.
"""

import http.cookiejar
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

BASE = os.environ.get("F5_API", "http://127.0.0.1:8010")

BIN = pathlib.Path("C:/Users/Josia Mirande/Desktop/Flexcurtail/backend/.venv")
BIN = BIN / "Lib/site-packages/pgserver/pginstall/bin"
ISO = "flexcurtail_fase2"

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


cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def get(rota: str) -> tuple[int, dict]:
    try:
        r = op.open(f"{BASE}{rota}", timeout=30)
        return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, {}


print("=" * 78)
print("FASE 5.9 — RECUPERACAO HTTP DO DETALHE")
print("=" * 78)
print(f"  API: {BASE}")

# --- confirma que a API serve o banco isolado
n_iso = int(q("select count(*) from reconciliation"))
try:
    r = op.open(f"{BASE}/health/ready", timeout=10)
    print(f"  health: {r.status}")
except Exception as exc:  # noqa: BLE001
    print(f"  health FALHOU: {exc}")
    sys.exit(2)

dados = json.dumps(
    {"email": "demo@flexcurtail.test", "senha": "demo12345"}
).encode()
req = urllib.request.Request(
    f"{BASE}/api/v1/auth/login", data=dados,
    headers={"Content-Type": "application/json"}, method="POST",
)
r = op.open(req, timeout=20)
print(f"  login: {r.status}")
if r.status != 200:
    sys.exit(2)

st, corpo = get("/api/v1/reconciliations?pageSize=1")
api_total = corpo.get("total")
print(f"  total via API: {api_total:,}")
print(f"  total no banco isolado: {n_iso:,}")

if api_total != n_iso:
    print()
    print("  ATENCAO: a API nao esta servindo o banco isolado.")
    print("  Suba o backend com FLEXCURTAIL_DATABASE_URL apontando para flexcurtail_fase2.")
    sys.exit(2)
print("  OK — API serve o banco isolado")

# --------------------------------------------- seleciona os 5 casos
print()
print("=" * 78)
print("SELECAO DOS CASOS")
print("=" * 78)

casos: list[tuple[str, str]] = []

# 1. primeira parte do periodo
primeira = q(
    "select rc.id from reconciliation rc join event e on e.id=rc.event_id "
    "order by e.inicio asc limit 1"
)
if primeira:
    casos.append(("primeira parte do periodo", primeira))

# 2. posicao intermediaria
meio = q(
    "select rc.id from reconciliation rc join event e on e.id=rc.event_id "
    f"order by e.inicio asc offset {n_iso // 2} limit 1"
)
if meio:
    casos.append(("posicao intermediaria", meio))

# 3. proximo do final
final = q(
    "select rc.id from reconciliation rc join event e on e.id=rc.event_id "
    "order by e.inicio desc limit 1"
)
if final:
    casos.append(("proximo do final", final))

# 4. cinco evidencias (todas tem, pega uma)
com5 = q(
    "select rc.id from reconciliation rc "
    "join evidence_association e on e.reconciliation_id=rc.id "
    "group by rc.id having count(*) = 5 limit 1"
)
if com5:
    casos.append(("com cinco evidencias", com5))

# 5. vereditos diferentes
for veredito in ("ASSOCIATED", "INSUFFICIENT_INFORMATION"):
    v = q(f"select id from reconciliation where veredito='{veredito}' limit 1")
    if v:
        casos.append((f"veredito {veredito}", v))

# ------------------------------- posicao real de cada um na ordenacao
print()
print("  posicao na ordenacao (inicio DESC = ordem da listagem):")
for nome, aid in casos:
    pos = q(
        "select pos from (select rc.id, row_number() over (order by e.inicio desc) pos "
        "from reconciliation rc join event e on e.id=rc.event_id) x "
        f"where id = '{aid}'"
    )
    print(f"    {nome:32} {aid}  pos={pos}")

# ------------------------------------------------------- consultas
print()
print("=" * 78)
print("CONSULTAS DE DETALHE")
print("=" * 78)

for nome, aid in casos:
    print()
    print(f"--- {nome}: {aid} ---")
    t0 = time.monotonic()
    st, corpo = get(f"/api/v1/reconciliations/{aid}")
    ms = (time.monotonic() - t0) * 1000

    ok = st == 200
    check(f"{nome}: status 200", ok, f"{st} em {ms:.0f}ms")
    if not ok:
        continue

    assoc = corpo.get("associacao", {})
    evid = corpo.get("evidencias", [])
    check(f"{nome}: id confere", assoc.get("associacao_id") == aid)
    check(f"{nome}: 5 evidencias", len(evid) == 5, f"{len(evid)}")
    tipos = {e.get("tipo") for e in evid}
    check(
        f"{nome}: 5 tipos distintos",
        tipos == {"IDENTIFIER", "PERIOD", "UNIT", "SEMANTICS", "DATA"},
        str(sorted(tipos)),
    )
    print(f"      veredito={assoc.get('veredito')} confianca={assoc.get('confianca')}")
    print(f"      evento={assoc.get('evento_id')} sub={assoc.get('subsistema')}")

# ------------------------------------------------- ident inexistente
print()
print("--- identificador inexistente ---")
st, _ = get("/api/v1/reconciliations/AS-NAOEXISTE00000000")
check("inexistente retorna 404", st == 404, f"{st}")

print()
print("=" * 78)
if falhas:
    print(f"RESULTADO: {len(falhas)} FALHA(S)")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(1)
print("RESULTADO: TODAS AS CONSULTAS PASSARAM")
print("=" * 78)
