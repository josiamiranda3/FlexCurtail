"""Encerramento operacional da Fase 5 — verificacoes finais."""

import http.cookiejar
import json
import pathlib
import subprocess
import sys
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

RAIZ = pathlib.Path("C:/Users/Josia Mirande/Desktop/Flexcurtail")
BIN = RAIZ / "backend/.venv/Lib/site-packages/pgserver/pginstall/bin"
ISO = "flexcurtail_fase2"
ORIG = "postgres"

falhas: list[str] = []


def check(nome: str, ok: bool, det: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {nome}" + (f" — {det}" if det else ""))
    if not ok:
        falhas.append(nome)
    return ok


def q(sql: str, db: str = ISO) -> str:
    s = RAIZ / "backups" / "_tmp_q.sql"
    s.write_text(sql, encoding="ascii")
    try:
        r = subprocess.run(
            [str(BIN / "psql.exe"), "-h", "127.0.0.1", "-p", "59239", "-U", "postgres",
             "-d", db, "-t", "-A", "-f", str(s)],
            capture_output=True, text=True,
        )
        return (r.stdout or "").strip()
    finally:
        s.unlink(missing_ok=True)


def qi(sql: str, db: str = ISO) -> int:
    try:
        return int(q(sql, db))
    except ValueError:
        return -1


print("=" * 78)
print("ENCERRAMENTO OPERACIONAL DA FASE 5")
print("=" * 78)

# ------------------------------------------------- 1. estado do isolado
print()
print("=== 1. ESTADO DO BANCO ISOLADO ===")
for t in ("event", "price_observation", "reconciliation",
          "evidence_association", "raw_artifact", "ingestion", "execution",
          "audit_event", "scenario", "calculation", "user"):
    alvo = '"user"' if t == "user" else t
    print(f"  {t:24} {qi(f'select count(*) from {alvo}'):>9,}")

seq = q("select last_sequencia from audit_chain_state")
hashc = q("select last_hash from audit_chain_state")
print(f"  {'last_sequencia':24} {seq:>9}")
print(f"  {'last_hash':24} {hashc[:32]}...")

# ------------------------------------------------- 2. integridade
print()
print("=== 2. INTEGRIDADE ===")
dup = qi("select count(*) from (select event_id, price_observation_id, "
         "count(*) c from reconciliation group by 1,2 having count(*) > 1) x")
evdup = qi("select count(*) from (select event_id, count(*) c from reconciliation "
           "group by 1 having count(*) > 1) x")
evd5 = qi("select count(*) from (select reconciliation_id, count(*) c "
          "from evidence_association group by 1) x where c <> 5")
quebrados = qi("select count(*) from (select sequencia, hash_anterior, "
               "lag(hash_atual) over (order by sequencia) as ant from audit_event) x "
               "where sequencia > 1 and hash_anterior is distinct from ant")
aud = qi("select count(*) from audit_event")

check("sem pares (evento,preco) duplicados", dup == 0, f"{dup}")
check("um resultado por evento", evdup == 0, f"{evdup}")
check("5 evidencias por associacao", evd5 == 0, f"{evd5} fora do padrao")
check("cadeia de auditoria integra", quebrados == 0, f"{quebrados} elos")
check("audit_event == last_sequencia", aud == int(seq), f"{aud} vs {seq}")

# evidencias totais == 5 * reconciliacoes
n_rec = qi("select count(*) from reconciliation")
n_evd = qi("select count(*) from evidence_association")
check("evidencias == 5 x associacoes", n_evd == n_rec * 5,
      f"{n_evd:,} vs {n_rec * 5:,}")

# coerencia veredito x evidencia
inv = qi("select count(*) from reconciliation rc where rc.veredito='ASSOCIATED' "
         "and exists (select 1 from evidence_association e "
         "where e.reconciliation_id=rc.id and e.obrigatoria and e.resultado='FAIL')")
check("ASSOCIATED sem obrigatoria FAIL", inv == 0, f"{inv}")

# ------------------------------------------------- 3. cobertura
print()
print("=== 3. COBERTURA DO PERIODO ===")
n_periodo = qi("select count(*) from event where inicio >= '2025-09-01 00:00:00+00' "
               "and inicio < '2025-10-01 00:00:00+00'")
n_aval = qi("select count(distinct e.id) from event e join reconciliation rc "
            "on rc.event_id = e.id where e.inicio >= '2025-09-01 00:00:00+00' "
            "and e.inicio < '2025-10-01 00:00:00+00'")
print(f"  eventos no periodo : {n_periodo:,}")
print(f"  eventos avaliados  : {n_aval:,}")
print(f"  cobertura          : {100 * n_aval / max(n_periodo,1):.2f}%")

# ------------------------------------------------- 4. autenticacao demo
print()
print("=== 4. AUTENTICACAO DEMO ===")
# sobe backend temporario no isolado
proc = subprocess.Popen(
    ["cmd.exe", "/c",
     f"set FLEXCURTAIL_DATABASE_URL=postgresql+psycopg://postgres:@127.0.0.1:59239/{ISO}&& "
     "set FLEXCURTAIL_AMBIENTE=test&& "
     ".venv\\Scripts\\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8020"],
    cwd=str(RAIZ / "backend"),
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)

import time

ok = False
for _ in range(40):
    time.sleep(0.5)
    try:
        with urllib.request.urlopen("http://127.0.0.1:8020/health/ready", timeout=3):
            ok = True
            break
    except Exception:  # noqa: BLE001
        pass

if not ok:
    check("backend de verificacao subiu", False)
else:
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    dados = json.dumps(
        {"email": "demo@flexcurtail.test", "senha": "demo12345"}
    ).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:8020/api/v1/auth/login", data=dados,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        r = op.open(req, timeout=15)
        st = r.status
    except urllib.error.HTTPError as exc:
        st = exc.code

    check("login demo autentica", st == 200, f"HTTP {st}")

    if st == 200:
        r = op.open("http://127.0.0.1:8020/api/v1/me", timeout=10)
        eu = json.loads(r.read())
        print(f"      usuario: {eu.get('email')} papel={eu.get('papel')}")
        r = op.open("http://127.0.0.1:8020/api/v1/reconciliations?pageSize=1", timeout=20)
        corpo = json.loads(r.read())
        print(f"      total de reconciliacoes via API: {corpo.get('total'):,}")
        check("API serve o isolado", corpo.get("total") == n_rec,
              f"{corpo.get('total')} vs {n_rec}")

    # detalhe por id (posicao alta)
    aid = q("select rc.id from reconciliation rc join event e on e.id=rc.event_id "
            "order by e.inicio asc limit 1")
    try:
        r = op.open(f"http://127.0.0.1:8020/api/v1/reconciliations/{aid}", timeout=15)
        st2 = r.status
        corpo2 = json.loads(r.read())
        n_ev = len(corpo2.get("evidencias", []))
    except urllib.error.HTTPError as exc:
        st2, n_ev = exc.code, 0
    check("detalhe por id responde", st2 == 200, f"HTTP {st2}, {n_ev} evidencias")

proc.terminate()
subprocess.run(["taskkill", "/PID", str(proc.pid), "/F", "/T"],
               capture_output=True)

# ------------------------------------------------- 5. original intacto
print()
print("=== 5. BANCO ORIGINAL ===")
for t in ("event", "price_observation", "reconciliation", "scenario",
          "calculation", "audit_event"):
    v = qi(f"select count(*) from {t}", ORIG)
    print(f"  {t:24} {v:>9,}")
oh = q("select last_hash from audit_chain_state", ORIG)
print(f"  {'last_hash':24} {oh[:32]}...")

ESPERADO = {
    "event": 222096, "price_observation": 101664, "reconciliation": 7546,
    "scenario": 2, "calculation": 2, "audit_event": 20,
}
ok_orig = all(qi(f"select count(*) from {t}", ORIG) == v for t, v in ESPERADO.items())
check("original intacto", ok_orig, "6 grandezas conferidas")
check("hash do original inalterado",
      oh.startswith("9c146e0cdf9a413d"), oh[:16])

print()
print("=" * 78)
if falhas:
    print(f"RESULTADO: {len(falhas)} FALHA(S)")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(1)
print("ENCERRAMENTO OK — Fase 5 operacionalmente concluida")
print("=" * 78)
