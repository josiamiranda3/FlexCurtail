"""Auditoria de ambiente: Settings vs .env.example vs .env.

NAO revela valores de segredo. NAO faz chamada externa.
Compara apenas NOMES de variaveis e a presenca/ausencia de valor.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
RAIZ = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.core.config import Settings  # noqa: E402

PREFIXO = "FLEXCURTAIL_"


def ler_nomes(arquivo: Path) -> dict[str, str]:
    """Nome -> 'VAZIO' | 'PREENCHIDO'. Nunca o valor."""
    out: dict[str, str] = {}
    if not arquivo.exists():
        return out
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        s = linha.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        nome, _, valor = s.partition("=")
        nome = nome.strip()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", nome):
            continue
        out[nome] = "VAZIO" if valor.strip() == "" else "PREENCHIDO"
    return out


campos = Settings.model_fields
esperadas = {PREFIXO + n.upper() for n in campos}

exemplo = ler_nomes(BACKEND / ".env.example")
real = ler_nomes(BACKEND / ".env")
raiz_env = ler_nomes(RAIZ / ".env")

print("=" * 76)
print("AUDITORIA DE AMBIENTE")
print("=" * 76)

print()
print("=== 1. CONTAGENS ===")
print(f"  campos em Settings            : {len(campos)}")
print(f"  variaveis no .env.example     : {len(exemplo)}")
print(f"  variaveis no backend/.env     : {len(real)}")
print(f"  variaveis em .env da raiz     : {len(raiz_env)}")

print()
print("=== 2. EM Settings MAS AUSENTES NO .env.example ===")
faltando_exemplo = sorted(esperadas - set(exemplo))
if faltando_exemplo:
    for v in faltando_exemplo:
        print(f"  - {v}")
else:
    print("  (nenhuma)")

print()
print("=== 3. NO .env.example MAS NAO EM Settings ===")
sobrando_exemplo = sorted(set(exemplo) - esperadas)
if sobrando_exemplo:
    for v in sobrando_exemplo:
        print(f"  - {v}  [{exemplo[v]}]")
else:
    print("  (nenhuma)")

print()
print("=== 4. NO .env MAS NAO EM Settings ===")
sobrando_real = sorted(set(real) - esperadas)
if sobrando_real:
    for v in sobrando_real:
        print(f"  - {v}  [{real[v]}]")
else:
    print("  (nenhuma)")

print()
print("=== 5. EM Settings MAS AUSENTES NO .env (usa default) ===")
faltando_real = sorted(esperadas - set(real))
print(f"  total: {len(faltando_real)}")
for v in faltando_real:
    print(f"  - {v}")

print()
print("=== 6. VARIAVEIS DE SEGREDO: estado em cada arquivo ===")
segredos = [
    "FLEXCURTAIL_GEMINI_API_KEY",
    "FLEXCURTAIL_RESEND_API_KEY",
    "FLEXCURTAIL_FIRECRAWL_API_KEY",
    "FLEXCURTAIL_DEVIN_API_KEY",
    "FLEXCURTAIL_SECRET_KEY",
]
for v in segredos:
    print(
        f"  {v:38} exemplo={exemplo.get(v, 'AUSENTE'):11} env={real.get(v, 'AUSENTE')}"
    )

print()
print("=== 7. ALERTA: segredo PREENCHIDO no .env.example ===")
alerta = [v for v in segredos if exemplo.get(v) == "PREENCHIDO"]
if alerta:
    for v in alerta:
        print(f"  !! {v} tem VALOR no .env.example (deveria estar vazio)")
else:
    print("  (nenhum)")

print()
print("=== 8. CAMPOS GEMINI EM Settings ===")
for n in sorted(campos):
    if "gemini" in n:
        f = campos[n]
        print(f"  {PREFIXO}{n.upper():42} default={f.default!r}")

print()
print("=" * 76)
