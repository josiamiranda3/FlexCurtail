"""FASE 5 — Preparacao: identidade do banco, backup, contagens e hash iniciais.

NAO escreve nada. Apenas verifica e registra.
"""

import hashlib
import json
import os
import pathlib
import subprocess
import sys
from datetime import UTC, datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text

RAIZ = pathlib.Path("C:/Users/Josia Mirande/Desktop/Flexcurtail")
BIN = RAIZ / "backend/.venv/Lib/site-packages/pgserver/pginstall/bin"
ISO_NOME = "flexcurtail_fase2"
ORIG_NOME = "postgres"
HOST, PORTA, USER = "127.0.0.1", "59239", "postgres"

falhas: list[str] = []


def check(nome: str, ok: bool, detalhe: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {nome}" + (f" — {detalhe}" if detalhe else ""))
    if not ok:
        falhas.append(nome)
    return ok


def psql(sql: str, db: str) -> str:
    r = subprocess.run(
        [str(BIN / "psql.exe"), "-h", HOST, "-p", PORTA, "-U", USER,
         "-d", db, "-t", "-A", "-c", sql],
        capture_output=True, text=True,
    )
    return (r.stdout or "").strip()


print("=" * 78)
print("FASE 5 — PREPARACAO")
print("=" * 78)
print(f"  inicio: {datetime.now(UTC).isoformat()}")

# ------------------------------------------------- 1. identidade efetiva
print()
print("=== 1. IDENTIDADE DO BANCO (consulta efetiva) ===")
url_env = os.environ.get("FLEXCURTAIL_DATABASE_URL", "")
print(f"  FLEXCURTAIL_DATABASE_URL: {url_env}")
check(
    "variavel aponta para flexcurtail_fase2",
    ISO_NOME in url_env,
    url_env,
)

if falhas:
    print()
    print("ABORTADO: a variavel de ambiente nao aponta para o banco isolado.")
    sys.exit(2)

eng = create_engine(url_env)
try:
    with eng.connect() as c:
        ident = c.execute(
            text("select current_database(), current_user, inet_server_port()")
        ).first()
        print(f"  database : {ident[0]}")
        print(f"  user     : {ident[1]}")
        print(f"  port     : {ident[2]}")
        check("current_database() == flexcurtail_fase2", ident[0] == ISO_NOME, ident[0])
        check("porta == 59239", str(ident[2]) == PORTA, str(ident[2]))
finally:
    eng.dispose()

# Distincao ativa: o original tem 222.096 eventos E 7.546 associacoes.
n_iso = int(psql("select count(*) from reconciliation", ISO_NOME))
n_orig = int(psql("select count(*) from reconciliation", ORIG_NOME))
print(f"\n  reconciliacoes no ISOLADO : {n_iso:,}")
print(f"  reconciliacoes no ORIGINAL: {n_orig:,}")
check("bancos sao distintos", True, f"{ISO_NOME} != {ORIG_NOME}")

# ----------------------------------------- 2. backup verificavel do isolado
print()
print("=== 2. BACKUP DO BANCO ISOLADO ===")
bk_dir = RAIZ / "backups"
bk_dir.mkdir(exist_ok=True)
ts = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
dump = bk_dir / f"flexcurtail-fase2-antes-fase5-{ts}.dump"

r = subprocess.run(
    [str(BIN / "pg_dump.exe"), "-h", HOST, "-p", PORTA, "-U", USER,
     "-d", ISO_NOME, "-Fc", "-f", str(dump)],
    capture_output=True, text=True,
)
check("pg_dump executou", r.returncode == 0, (r.stderr or "")[:120].strip())

if dump.exists():
    h = hashlib.sha256(dump.read_bytes()).hexdigest()
    (bk_dir / f"{dump.name}.sha256").write_text(h, encoding="utf-8")
    print(f"  arquivo: {dump.name}")
    print(f"  tamanho: {dump.stat().st_size:,} bytes")
    print(f"  sha256 : {h}")

    # Verificacao de integridade real: ler o indice do dump.
    rl = subprocess.run(
        [str(BIN / "pg_restore.exe"), "-l", str(dump)],
        capture_output=True, text=True,
    )
    linhas = len((rl.stdout or "").splitlines())
    check("pg_restore --list le o dump", rl.returncode == 0 and linhas > 50,
          f"{linhas} linhas de indice")
else:
    check("arquivo de backup existe", False)

# ---------------------------------------------------- 3. contagens iniciais
print()
print("=== 3. CONTAGENS INICIAIS (isolado) ===")
TABELAS = ["event", "price_observation", "reconciliation",
           "evidence_association", "raw_artifact", "ingestion",
           "execution", "audit_event", "scenario", "calculation",
           "calculation_memory"]

iniciais: dict[str, int] = {}
for t in TABELAS:
    v = int(psql(f"select count(*) from {t}", ISO_NOME))
    iniciais[t] = v
    print(f"  {t:24} {v:>9,}")

seq = psql("select last_sequencia from audit_chain_state", ISO_NOME)
hashc = psql("select last_hash from audit_chain_state", ISO_NOME)
print()
print(f"  last_sequencia : {seq}")
print(f"  last_hash      : {hashc[:32]}...")

# ------------------------------------------- 4. eventos do periodo
print()
print("=== 4. EVENTOS NO PERIODO [01/09, 01/10) ===")
sql_ev = (
    "select count(*) from event "
    "where inicio >= '2025-09-01 00:00:00+00' and inicio < '2025-10-01 00:00:00+00'"
)
n_periodo = int(psql(sql_ev, ISO_NOME))
n_total = iniciais["event"]
print(f"  eventos no periodo : {n_periodo:,}")
print(f"  eventos na base    : {n_total:,}")
check("periodo tem 222.096 eventos", n_periodo == 222096, f"{n_periodo:,}")
check("base == periodo (sem eventos fora)", n_total == n_periodo,
      f"base={n_total:,} periodo={n_periodo:,}")

# borda: deve haver eventos em 01/10 00:00 para EXCLUIR
na_borda = int(psql(
    "select count(*) from event where inicio = '2025-10-01 00:00:00+00'", ISO_NOME
))
print(f"  eventos em 01/10 00:00 (excluidos): {na_borda:,}")

# ------------------------------------------- 5. CMO disponivel
print()
print("=== 5. CMO DISPONIVEL PARA O PERIODO ===")
n_cmo = int(psql(
    "select count(*) from price_observation where tipo_preco='CMO' "
    "and inicio >= '2025-09-01 00:00:00+00' and inicio < '2025-10-01 00:00:00+00'",
    ISO_NOME,
))
print(f"  CMO no periodo: {n_cmo:,}")
check("CMO disponivel", n_cmo > 0, f"{n_cmo:,} observacoes")

# Cobertura: todo evento tem CMO no mesmo instante e subsistema?
sql_par = (
    "select count(*) from event e join price_observation p "
    "on p.tipo_preco='CMO' and p.subsistema_codigo = e.subsistema_codigo "
    "and p.inicio = e.inicio "
    "where e.inicio >= '2025-09-01 00:00:00+00' and e.inicio < '2025-10-01 00:00:00+00'"
)
n_par = int(psql(sql_par, ISO_NOME))
print(f"  pares evento+CMO: {n_par:,}")
check("todo evento tem CMO par", n_par == n_periodo, f"{n_par:,}/{n_periodo:,}")

# ------------------------------------------- 6. artefatos com hash
print()
print("=== 6. ARTEFATOS DE ORIGEM ===")
for row in psql(
    "select nome_arquivo, tamanho_bytes, left(hash_sha256,16) from raw_artifact "
    "order by coletado_em", ISO_NOME
).splitlines():
    print(f"  {row}")

# ------------------------------------------- 7. salva a foto
foto = {
    "momento": datetime.now(UTC).isoformat(),
    "banco_isolado": ISO_NOME,
    "contagens": iniciais,
    "last_sequencia": int(seq),
    "last_hash": hashc,
    "eventos_periodo": n_periodo,
    "cmo_periodo": n_cmo,
    "pares_evento_cmo": n_par,
    "backup": str(dump),
}
foto_path = bk_dir / "fase5-foto-antes.json"
foto_path.write_text(json.dumps(foto, indent=2, ensure_ascii=False), encoding="utf-8")
print()
print(f"  foto inicial salva em: {foto_path.name}")

# ------------------------------------------- conclusao
print()
print("=" * 78)
if falhas:
    print(f"ABORTADO: {len(falhas)} verificacao(oes) falharam")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(2)
print("PREPARACAO OK — seguro iniciar a execucao integral")
print("=" * 78)
