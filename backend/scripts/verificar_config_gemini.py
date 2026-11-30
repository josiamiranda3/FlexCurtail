"""Verificacao LOCAL da configuracao do Gemini Analyst V1.

NAO faz chamada HTTP. NAO toca o endpoint. NAO revela a chave.
Apenas carrega o Settings real e reporta o estado.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# Garante que nenhuma var de processo mascare o .env: queremos saber o que o
# ARQUIVO entrega, que e o cenario real do backend.
HERDADAS = {}
for nome in (
    "FLEXCURTAIL_GEMINI_API_KEY",
    "FLEXCURTAIL_GEMINI_MODELO",
    "FLEXCURTAIL_GEMINI_MAX_TENTATIVAS",
):
    if nome in os.environ:
        HERDADAS[nome] = True
        del os.environ[nome]

print("=" * 72)
print("VERIFICACAO LOCAL — GEMINI ANALYST V1")
print("=" * 72)

print()
print("=== 0. ARQUIVO .env ===")
env = BACKEND / ".env"
print(f"  existe: {env.exists()}")
if env.exists():
    st = env.stat()
    import datetime

    print(f"  tamanho: {st.st_size} bytes")
    print(
        "  modificado: "
        + datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    )
    # Lista APENAS nomes de variaveis. Nunca os valores.
    nomes = []
    for linha in env.read_text(encoding="utf-8").splitlines():
        s = linha.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        nomes.append(s.split("=", 1)[0].strip())
    print(f"  variaveis definidas: {len(nomes)}")
    gemini = [n for n in nomes if "GEMINI" in n.upper()]
    print(f"  variaveis GEMINI: {gemini if gemini else 'NENHUMA'}")

print()
print(f"=== 1. VARIAVEIS DE PROCESSO HERDADAS: {HERDADAS or 'nenhuma'} ===")

from app.core.config import Settings, get_settings

s = Settings(_env_file=str(env))

print()
print("=== 2. CARREGAMENTO PELO PYDANTIC SETTINGS ===")

# --- chave
tem_chave = s.gemini_api_key is not None
print(f"  gemini_api_key definida : {tem_chave}")
if tem_chave:
    valor = s.gemini_api_key.get_secret_value()  # type: ignore[union-attr]
    print(f"  tamanho do segredo      : {len(valor)} caracteres")
    print(f"  vazia (so espacos)?     : {not valor.strip()}")
    print(f"  prefixo 'AIza'?         : {valor.strip().startswith('AIza')}")
    print("  VALOR                   : [NAO EXIBIDO]")

# --- configurado
print(f"  gemini_configurado      : {s.gemini_configurado}")

# --- modelo
print(f"  gemini_modelo           : {s.gemini_modelo}")
print(f"  modelo e o padrao?      : {s.gemini_modelo == 'gemini-2.5-flash'}")

# --- tentativas
print(f"  gemini_max_tentativas   : {s.gemini_max_tentativas}")
print(f"  tentativas == 1?        : {s.gemini_max_tentativas == 1}")

# --- demais parametros relevantes
print()
print("=== 3. PARAMETROS DE CONTENCAO ===")
print(f"  gemini_timeout_s        : {s.gemini_timeout_s}")
print(f"  gemini_max_tokens_saida : {s.gemini_max_tokens_saida}")
print(f"  gemini_temperatura      : {s.gemini_temperatura}")
print(f"  gemini_cache_ttl_s      : {s.gemini_cache_ttl_s}")
print(f"  gemini_limite_hora/dia  : {s.gemini_limite_por_hora}/{s.gemini_limite_por_dia}")
print(f"  circuito limite/espera  : {s.gemini_circuito_limite}/{s.gemini_circuito_espera_s}")

# --- o que o backend usa em runtime (sem cache de import anterior)
get_settings.cache_clear()
runtime = get_settings()
print()
print("=== 4. O QUE O BACKEND USA EM RUNTIME (get_settings) ===")
print(f"  gemini_configurado      : {runtime.gemini_configurado}")
print(f"  gemini_modelo           : {runtime.gemini_modelo}")
print(f"  gemini_max_tentativas   : {runtime.gemini_max_tentativas}")

# --- o adaptador ve a mesma coisa?
print()
print("=== 5. CLIENTE GEMINI (instanciado, SEM chamar a API) ===")
from app.infrastructure.gemini import GeminiCliente

c = GeminiCliente()
print(f"  configurado             : {c.configurado}")
print(f"  modelo                  : {c.modelo}")
print(f"  timeout                 : {c.timeout}")
print(f"  max_tentativas          : {c.max_tentativas}")
print(f"  temperatura             : {c.temperatura}")
print(f"  base_url                : {c.base_url}")

print()
print("=" * 72)
print("NENHUMA CHAMADA HTTP FOI REALIZADA")
print("=" * 72)
