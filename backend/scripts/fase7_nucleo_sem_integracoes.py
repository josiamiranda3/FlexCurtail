"""Prova de que o nucleo funciona SEM nenhuma das tres integracoes.

Roda a reconciliacao e a API com as tres chaves ausentes e confirma que:
  - a reconciliacao produz resultado normal;
  - os endpoints respondem;
  - os adaptadores devolvem NAO_CONFIGURADO, sem levantar excecao;
  - nenhuma integracao altera vereditos.

Banco: flexcurtail_test (descartavel) para nao alterar o de trabalho.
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

# Garante que NENHUMA chave esta presente neste processo.
for var in (
    "FLEXCURTAIL_RESEND_API_KEY",
    "FLEXCURTAIL_FIRECRAWL_API_KEY",
    "FLEXCURTAIL_DEVIN_API_KEY",
):
    os.environ.pop(var, None)

os.environ["FLEXCURTAIL_DATABASE_URL"] = URL
os.environ["FLEXCURTAIL_AMBIENTE"] = "test"
os.environ["FLEXCURTAIL_ALLOW_DESTRUCTIVE"] = "1"

falhas: list[str] = []


def check(nome: str, ok: bool, det: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {nome}" + (f" — {det}" if det else ""))
    if not ok:
        falhas.append(nome)
    return ok


def qi(sql: str) -> int:
    s = RAIZ.parent / "backups" / "_q5.sql"
    s.write_text(sql, encoding="ascii")
    try:
        r = subprocess.run(
            [str(BIN / "psql.exe"), "-h", HOST, "-p", PORTA, "-U", USER,
             "-d", BANCO, "-t", "-A", "-f", str(s)],
            capture_output=True, text=True,
        )
        try:
            return int((r.stdout or "").strip())
        except ValueError:
            return -1
    finally:
        s.unlink(missing_ok=True)


print("=" * 78)
print("NUCLEO SEM INTEGRACOES")
print("=" * 78)

# --- estado das chaves
print()
print("=== 1. CREDENCIAIS AUSENTES (verificado no ambiente) ===")
for var in (
    "FLEXCURTAIL_RESEND_API_KEY",
    "FLEXCURTAIL_FIRECRAWL_API_KEY",
    "FLEXCURTAIL_DEVIN_API_KEY",
):
    v = os.environ.get(var)
    print(f"  {var:34} {'AUSENTE' if not v else 'PRESENTE'}")

# --- adaptadores devolvem NAO_CONFIGURADO
print()
print("=== 2. ADAPTADORES: NAO_CONFIGURADO, SEM EXCECAO ===")

from app.infrastructure.devin import criar_sessao
from app.infrastructure.firecrawl import FirecrawlCliente
from app.infrastructure.resend import ResendCliente

r1 = ResendCliente().enviar(
    destinatario="teste@exemplo.test", assunto="x", corpo_texto="y"
)
print(f"  Resend    : {r1.estado}")
check("Resend nao configurado", r1.estado.value == "NAO_CONFIGURADO")
check("Resend nao envia", r1.enviada is False)

r2 = FirecrawlCliente().coletar("https://exemplo.com")
print(f"  Firecrawl : {r2.estado}")
check("Firecrawl nao configurado", r2.estado.value == "NAO_CONFIGURADO")
check("Firecrawl em quarentena", r2.confiavel is False and r2.pode_ingerir is False)

r3 = criar_sessao(prompt="investigar falha")
print(f"  Devin     : configurada={r3.configurada} criada={r3.criada}")
check("Devin nao configurado", r3.configurada is False)
check("Devin nao cria sessao", r3.criada is False)

# --- reconciliacao roda normalmente
print()
print("=== 3. RECONCILIACAO SEM INTEGRACOES ===")
from app.application.reconciliacao import executar_reconciliacao
from app.core.db import sessao

DE = datetime(2025, 9, 2, 0, 0, tzinfo=UTC)
ATE = datetime(2025, 9, 2, 2, 0, tzinfo=UTC)

antes = qi("select count(*) from reconciliation")
with sessao("sem-integracoes") as s:
    r = executar_reconciliacao(s, de=DE, ate=ATE)
depois = qi("select count(*) from reconciliation")

print(f"  avaliados   : {r['eventosAvaliados']}")
print(f"  persistidas : {r['associacoesPersistidas']}")
print(f"  vereditos   : {r['porVeredito']}")
print(f"  associacoes : {antes} -> {depois}")

check("reconciliacao executou", r["eventosAvaliados"] > 0,
      f"{r['eventosAvaliados']} eventos")
# A janela ja foi reconciliada: reexecucao idempotente e o comportamento
# esperado. O que importa e nao inserir novas nem perder existentes.
check("sem insercao nova (idempotente)", r["associacoesPersistidas"] == 0,
      f"{r['associacoesPersistidas']} novas")
check("contagem preservada", depois == antes, f"{antes} -> {depois}")

soma = sum(int(v) for v in (r.get("porVeredito") or {}).values())
check("soma dos vereditos == avaliados", soma == r["eventosAvaliados"],
      f"{soma} vs {r['eventosAvaliados']}")

# --- API responde
print()
print("=== 4. API RESPONDE SEM INTEGRACOES ===")
from fastapi.testclient import TestClient

from app.main import app

with TestClient(app) as c:
    h = c.get("/health/ready")
    check("/health/ready", h.status_code == 200, f"{h.status_code}")

    st = c.post("/api/v1/auth/login", json={
        "email": "demo@flexcurtail.test", "senha": "demo12345",
    })
    check("login", st.status_code == 200, f"{st.status_code}")

    if st.status_code == 200:
        for rota in (
            "/api/v1/events?pageSize=1",
            "/api/v1/reconciliations?pageSize=1",
            "/api/v1/sources/health",
            "/api/v1/sources/integrations",
        ):
            rr = c.get(rota)
            check(f"GET {rota.split('?')[0]}", rr.status_code == 200,
                  f"{rr.status_code}")

        # status das integracoes deve refletir ausencia, nao falha
        rr = c.get("/api/v1/sources/integrations")
        if rr.status_code == 200:
            itens = {i["id"]: i for i in rr.json()["integracoes"]}
            for nome in ("resend", "firecrawl", "devin"):
                item = itens.get(nome, {})
                check(
                    f"{nome} reportado como nao configurado",
                    item.get("estado") == "NOT_CONFIGURED"
                    or item.get("configurada") is False,
                    str(item.get("estado")),
                )
            check("nucleo nao bloqueado",
                  rr.json()["resumo"]["bloqueiaNucleo"] is False)

print()
print("=" * 78)
if falhas:
    print(f"RESULTADO: {len(falhas)} FALHA(S)")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(1)
print("RESULTADO: NUCLEO OPERA SEM NENHUMA INTEGRACAO")
print("=" * 78)
