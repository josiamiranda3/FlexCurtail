"""Caracteriza o valor da linha GEMINI_API_KEY do .env.example SEM revela-lo.

Objetivo: decidir com seguranca se o valor e uma credencial Gemini plausivel,
sem jamais imprimir, registrar ou reproduzir o conteudo.

Nao faz chamada externa.
"""

from __future__ import annotations

import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
exemplo = BACKEND / ".env.example"

valor = ""
for linha in exemplo.read_text(encoding="utf-8").splitlines():
    s = linha.strip()
    if s.startswith("FLEXCURTAIL_GEMINI_API_KEY="):
        valor = s.split("=", 1)[1].strip()
        break

print("=" * 74)
print("CARACTERIZACAO DO VALOR (conteudo NAO exibido)")
print("=" * 74)

if not valor:
    print("  linha vazia — nada a investigar")
    raise SystemExit(0)

print(f"  comprimento            : {len(valor)}")

# ---- classes de caractere (contagens, nao conteudo)
maius = sum(1 for c in valor if c.isupper())
minus = sum(1 for c in valor if c.islower())
digitos = sum(1 for c in valor if c.isdigit())
outros = len(valor) - maius - minus - digitos
print(f"  maiusculas/minusculas  : {maius}/{minus}")
print(f"  digitos/outros         : {digitos}/{outros}")

# ---- prefixos conhecidos (booleano, nao revela)
prefixos = {
    "AIza (Google API key)": valor.startswith("AIza"),
    "AQ. (Google AI Studio novo)": valor.startswith("AQ."),
    "sk- (OpenAI)": valor.startswith("sk-"),
    "gsk_ (Groq)": valor.startswith("gsk_"),
    "ghp_ (GitHub)": valor.startswith("ghp_"),
    "xai- (xAI)": valor.startswith("xai-"),
    "re_ (Resend)": valor.startswith("re_"),
    "fc- (Firecrawl)": valor.startswith("fc-"),
    "apk_ (Devin)": valor.startswith("apk_"),
}
print("  prefixos conhecidos    :")
for nome, ok in prefixos.items():
    if ok:
        print(f"      MATCH -> {nome}")
if not any(prefixos.values()):
    print("      nenhum")

# ---- estrutura
print(f"  tem '://'              : {'://' in valor}")
print(f"  tem '/'                : {'/' in valor}")
print(f"  tem '.'                : {'.' in valor}")
print(f"  tem '-'                : {'-' in valor}")
print(f"  tem '_'                : {'_' in valor}")
print(f"  tem espaco             : {' ' in valor}")
print(f"  tem aspas              : {chr(34) in valor or chr(39) in valor}")
print(f"  tem '<' ou '>'         : {'<' in valor or '>' in valor}")
print(f"  somente [A-Za-z0-9._-] : {bool(re.fullmatch(r'[A-Za-z0-9._-]+', valor))}")

# ---- e um placeholder?
placeholders = ("troque", "sua", "your", "aqui", "example", "xxx", "placeholder",
                "fictic", "dummy", "change", "replace", "todo", "none", "null")
baixo = valor.lower()
achados = [p for p in placeholders if p in baixo]
print(f"  contem palavra de placeholder: {achados or 'nao'}")

# ---- parece JWT?
partes = valor.split(".")
print(f"  segmentos por '.'       : {len(partes)}  (JWT tem 3)")
if len(partes) == 3:
    print("      estrutura compativel com JWT")

# ---- entropia aproximada (diversidade de simbolos)
alfabeto = set(valor)
print(f"  simbolos distintos      : {len(alfabeto)} de {len(valor)} chars")

print()
print("=" * 74)
print("VEREDITO")
print("=" * 74)

# Chaves do Google AI Studio tem formatos conhecidos: AIza... (~39) ou AQ....
# (~53). O comprimento 53 e compativel com o formato novo 'AQ.'.
eh_google = valor.startswith("AIza") or valor.startswith("AQ.")
tem_placeholder = bool(achados)
so_ascii_seguro = bool(re.fullmatch(r"[A-Za-z0-9._-]+", valor))

if eh_google and so_ascii_seguro and not tem_placeholder:
    print("  VEREDITO: PLAUSIVEL credencial Google/Gemini")
    print("  -> pode ser transferida para .env")
elif tem_placeholder:
    print("  VEREDITO: PLACEHOLDER, nao e credencial")
    print("  -> NAO transferir; limpar o .env.example")
elif not so_ascii_seguro:
    print("  VEREDITO: formato atipico (caracteres inesperados)")
    print("  -> NAO transferir; pedir confirmacao ao usuario")
else:
    print("  VEREDITO: INCONCLUSIVO")
    print("  -> formato nao reconhecido como chave Google, mas tambem nao e")
    print("     placeholder obvio. NAO transferir sem confirmacao.")
