"""Transfere a credencial Gemini do .env.example para o .env.

REGRAS DE SEGURANCA:
  - O valor e lido e escrito SEM nunca ser impresso, logado ou ecoado.
  - Preserva integralmente o restante do .env (linha a linha).
  - Preserva comentarios e ordem do .env.example.
  - Idempotente: rodar duas vezes nao duplica nem corrompe.
  - Nao faz chamada externa.

Uso:
    python scripts/transferir_chave_gemini.py          # aplica
    python scripts/transferir_chave_gemini.py --dry    # so relata
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
EXEMPLO = BACKEND / ".env.example"
REAL = BACKEND / ".env"

VAR = "FLEXCURTAIL_GEMINI_API_KEY"
DRY = "--dry" in sys.argv

# ---------------------------------------------------------------- leitura
def ler_valor(arquivo: Path, nome: str) -> str | None:
    if not arquivo.exists():
        return None
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        s = linha.strip()
        if s.startswith(nome + "="):
            return s.split("=", 1)[1].strip()
    return None


valor = ler_valor(EXEMPLO, VAR) or ""

print("=" * 74)
print("TRANSFERENCIA DA CREDENCIAL GEMINI")
print("=" * 74)
print(f"  origem  : {EXEMPLO.name}")
print(f"  destino : {REAL.name}")
print(f"  variavel: {VAR}")
print(f"  valor encontrado na origem: {'SIM' if valor else 'NAO'} "
      f"(tamanho {len(valor)}, conteudo NAO exibido)")
print(f"  modo    : {'DRY-RUN (nada sera escrito)' if DRY else 'APLICAR'}")

if not valor:
    print("\n  Nada a transferir: a origem ja esta vazia.")
    raise SystemExit(0)

if DRY:
    print("\n  [dry-run] encerrando sem escrever.")
    raise SystemExit(0)

# ------------------------------------------------------- 1. escrever no .env
texto_real = REAL.read_text(encoding="utf-8")
linhas_real = texto_real.splitlines()

# Remove qualquer ocorrencia previa (idempotencia) e reescreve no fim do bloco
# de integracoes, que e onde as demais chaves estao.
linhas_sem = [ln for ln in linhas_real if not ln.strip().startswith(VAR + "=")]

# Localiza a linha de DEVIN_API_KEY para inserir logo depois, mantendo o bloco
# de integracoes agrupado.
idx_dev = next(
    (i for i, ln in enumerate(linhas_sem)
     if ln.strip().startswith("FLEXCURTAIL_DEVIN_API_KEY=")),
    None,
)

novas_gemini = [
    "",
    "# --- Gemini Analyst (IA) ---",
    f"{VAR}={valor}",
    "FLEXCURTAIL_GEMINI_MODELO=gemini-2.5-flash",
    "FLEXCURTAIL_GEMINI_MAX_TENTATIVAS=1",
]

if idx_dev is not None:
    saida = linhas_sem[: idx_dev + 1] + novas_gemini + linhas_sem[idx_dev + 1:]
else:
    saida = linhas_sem + novas_gemini

REAL.write_text("\n".join(saida) + "\n", encoding="utf-8")
print(f"\n  [1/2] .env atualizado ({len(linhas_real)} -> {len(saida)} linhas)")

# --------------------------------------------- 2. limpar o .env.example
texto_ex = EXEMPLO.read_text(encoding="utf-8")
linhas_ex = []
limpas = 0
for ln in texto_ex.splitlines():
    if ln.strip().startswith(VAR + "="):
        linhas_ex.append(f"{VAR}=")
        limpas += 1
    else:
        linhas_ex.append(ln)

EXEMPLO.write_text("\n".join(linhas_ex) + "\n", encoding="utf-8")
print(f"  [2/2] .env.example limpo ({limpas} linha(s) esvaziada(s))")

# ------------------------------------------------------------ verificacao
print()
print("=" * 74)
print("VERIFICACAO POS-TRANSFERENCIA (sem exibir valores)")
print("=" * 74)

v_real = ler_valor(REAL, VAR) or ""
v_ex = ler_valor(EXEMPLO, VAR) or ""

print(f"  .env            : {'PREENCHIDO' if v_real else 'VAZIO'} "
      f"(tamanho {len(v_real)})")
print(f"  .env.example    : {'PREENCHIDO <-- ERRO' if v_ex else 'VAZIO (correto)'}")
print(f"  valores iguais? : {v_real == valor and bool(v_real)}")
print(f"  exemplo vazio?  : {v_ex == ''}")
