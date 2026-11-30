"""Valida o endpoint do Gemini Analyst de ponta a ponta.

Roda contra o banco ISOLADO. Verifica:
  - 401 sem autenticação
  - 404 para associação inexistente
  - 200 com CONFIGURACAO_AUSENTE quando não há chave
  - status_oficial idêntico ao do motor
  - motor segue funcionando
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("FC_API", "http://127.0.0.1:8010")
falhas: list[str] = []


def check(nome: str, ok: bool, det: str = "") -> None:
    print(f"  [{'PASS' if ok else 'FAIL'}] {nome}" + (f" — {det}" if det else ""))
    if not ok:
        falhas.append(nome)


def abrir(url: str, dados: dict | None, op, metodo: str = "GET"):
    corpo = json.dumps(dados).encode() if dados is not None else None
    req = urllib.request.Request(
        url, data=corpo, method=metodo,
        headers={"Content-Type": "application/json"} if corpo else {},
    )
    try:
        r = op.open(req, timeout=60)
        return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except Exception:
            return exc.code, {}


print("=" * 72)
print("GEMINI ANALYST — VALIDACAO DO ENDPOINT")
print("=" * 72)

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

# ---------------------------------------------- 1. sem autenticacao
st, _ = abrir(f"{BASE}/api/v1/reconciliations/AS-x/analysis",
              {"associacao_id": "AS-x"}, op, "POST")
check("401 sem autenticacao", st == 401, f"HTTP {st}")

# ---------------------------------------------- 2. login
st, corpo = abrir(f"{BASE}/api/v1/auth/login",
                  {"email": "demo@flexcurtail.test", "senha": "demo12345"},
                  op, "POST")
check("login demo", st == 200, f"HTTP {st}")

# ---------------------------------------------- 3. associacao real
st, pagina = abrir(f"{BASE}/api/v1/reconciliations?pageSize=1", None, op)
check("listar reconciliacoes", st == 200, f"HTTP {st}")
itens = pagina.get("itens") or pagina.get("items") or []
if not itens:
    check("ha associacao para testar", False, "lista vazia")
    sys.exit(1)

assoc = itens[0]["associacao_id"]
veredito_api = itens[0]["veredito"]
print(f"  associacao de teste: {assoc} (veredito={veredito_api})")

# ---------------------------------------------- 4. detalhe oficial
st, detalhe = abrir(f"{BASE}/api/v1/reconciliations/{assoc}", None, op)
check("detalhe via motor", st == 200, f"HTTP {st}")
veredito_motor = detalhe.get("associacao", {}).get("veredito")
check("veredito do motor disponivel", bool(veredito_motor), str(veredito_motor))

# ---------------------------------------------- 5. analise
st, analise = abrir(f"{BASE}/api/v1/reconciliations/{assoc}/analysis",
                    {"associacao_id": assoc, "forcar": False}, op, "POST")
check("endpoint de analise responde", st == 200, f"HTTP {st}")

if st == 200:
    estado = analise.get("estado", {}).get("estado")
    print(f"  estado da analise: {estado}")
    check("estado explicito (nao booleano)",
          estado in {
              "CONCLUIDA", "CONFIGURACAO_AUSENTE", "FALHA_PROVEDOR",
              "QUOTA_EXCEDIDA", "RESPOSTA_INVALIDA", "LIMITE_EXCEDIDO",
              "CIRCUITO_ABERTO",
          }, str(estado))

    check("status_oficial presente",
          analise.get("status_oficial") == veredito_motor,
          f"{analise.get('status_oficial')} vs {veredito_motor}")

    check("confianca_oficial presente", bool(analise.get("confianca_oficial")))
    check("justificativa_oficial presente",
          bool(analise.get("justificativa_oficial")))

    check("bloco de fatos preenchido",
          len(analise.get("fatos") or []) >= 3,
          f"{len(analise.get('fatos') or [])} fatos")
    check("evidencias retornadas",
          len(analise.get("evidencias") or []) > 0,
          f"{len(analise.get('evidencias') or [])} evidencias")

    ref = analise.get("referencia") or {}
    check("referencia rastreavel", bool(ref.get("associacao_id")) and
          bool(ref.get("regra_versao")),
          f"regra={ref.get('regra_versao')}")

    uso = analise.get("uso") or {}
    check("uso de tokens reportado", "total" in uso, str(uso.get("total")))

    # Sem chave configurada, o estado deve ser honesto e o resumo vazio.
    if estado == "CONFIGURACAO_AUSENTE":
        check("sem chave: resumo vazio", not analise.get("resumo"))
        check("sem chave: detalhe menciona ausencia",
              "ausente" in (analise.get("estado", {}).get("detalhe") or "").lower())

# ---------------------------------------------- 6. associacao inexistente
st, _ = abrir(f"{BASE}/api/v1/reconciliations/AS-nao-existe-000/analysis",
              {"associacao_id": "AS-nao-existe-000"}, op, "POST")
check("404 para associacao inexistente", st == 404, f"HTTP {st}")

# ---------------------------------------------- 7. motor intacto
st, pagina2 = abrir(f"{BASE}/api/v1/reconciliations?pageSize=1", None, op)
total2 = pagina2.get("total")
check("motor continua respondendo", st == 200 and total2 is not None,
      f"total={total2}")

st, saude = abrir(f"{BASE}/health/ready", None, op)
check("health/ready OK", st == 200, f"HTTP {st}")

print()
print("=" * 72)
if falhas:
    print(f"RESULTADO: {len(falhas)} FALHA(S)")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(1)
print("RESULTADO: ENDPOINT VALIDADO")
print("=" * 72)
