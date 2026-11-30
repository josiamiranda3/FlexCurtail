"""Verificação meta: os testes de substituição realmente detectam a regressão?

Um teste que passa mesmo quando a proteção é removida não prova nada. Este script
remove temporariamente o bloqueio de `__setattr__`, roda a suíte de imutabilidade e
exige que os testes **específicos de substituição de `_proxy`** apareçam como
`FAILED`.

## Por que `returncode != 0` não basta

Qualquer erro de importação, de configuração ou de ambiente faz o pytest sair com
código diferente de zero. Aceitar isso como prova seria um falso positivo: o script
"passaria" mesmo que os testes nunca tivessem rodado.

## Critérios de PASS (todos obrigatórios)

1. a transformação alterou de fato o conteúdo do arquivo;
2. o pytest executou a suíte (há contagem de testes coletados);
3. o pytest terminou com código diferente de zero;
4. os testes nomeados de substituição aparecem explicitamente como `FAILED`;
5. nenhuma falha é exclusivamente de coleta/importação/configuração;
6. o arquivo é restaurado em `finally`;
7. o conteúdo restaurado é **idêntico** ao original (comparação byte a byte).
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ALVO = RAIZ / "app" / "domain" / "immutability.py"
ARQUIVO_TESTES = "tests/test_fase03_immutability.py"

#: Trecho exato que será neutralizado.
ORIGINAL_BLOCO = (
    "    def __setattr__(self, nome: str, valor: object) -> None:\n"
    "        raise TypeError(_MENSAGEM_ATRIBUTO)\n"
    "\n"
    "    def __delattr__(self, nome: str) -> None:\n"
    "        raise TypeError(_MENSAGEM_ATRIBUTO)\n"
)

#: Mesmo par de métodos, porém delegando a atribuição — o defeito da Fase 0.3.
SABOTADO_BLOCO = (
    "    def __setattr__(self, nome: str, valor: object) -> None:\n"
    "        object.__setattr__(self, nome, valor)\n"
    "\n"
    "    def __delattr__(self, nome: str) -> None:\n"
    "        object.__delattr__(self, nome)\n"
)

#: Testes que DEVEM falhar. São a prova de que a proteção é necessária.
TESTES_EXIGIDOS = (
    "test_substituicao_direta_do_armazenamento_bloqueada",
    "test_substituicao_via_setattr_bloqueada",
)

#: Marcadores de falha de infraestrutura, não de comportamento.
PADROES_INFRA = (
    "ERROR collecting",
    "errors during collection",
    "ImportError",
    "ModuleNotFoundError",
    "SyntaxError",
    "IndentationError",
    "fixture '",
    "no tests ran",
    "INTERNALERROR",
)


def _sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def main() -> int:
    original = ALVO.read_text(encoding="utf-8")
    hash_original = _sha256(original)

    # ---- 1. A transformação é aplicável? --------------------------------
    if ORIGINAL_BLOCO not in original:
        print("[FAIL] bloco original de __setattr__/__delattr__ NAO encontrado")
        print("       o codigo mudou de forma; revise o marcador deste script")
        return 2

    sabotado = original.replace(ORIGINAL_BLOCO, SABOTADO_BLOCO, 1)
    if sabotado == original:
        print("[FAIL] transformacao nao alterou o conteudo")
        return 2
    if _sha256(sabotado) == hash_original:
        print("[FAIL] conteudo identico apos transformacao")
        return 2

    print(f"[PASS] transformacao aplicada (hash {hash_original[:12]} -> {_sha256(sabotado)[:12]})")

    resultado = None
    saida = ""
    try:
        ALVO.write_text(sabotado, encoding="utf-8")
        # Confirma que o arquivo em disco realmente contém a sabotagem.
        em_disco = ALVO.read_text(encoding="utf-8")
        if em_disco != sabotado:
            print("[FAIL] escrita em disco nao corresponde a transformacao")
            return 2
        print("[PASS] arquivo em disco contem o bloqueio neutralizado")

        resultado = subprocess.run(
            [sys.executable, "-m", "pytest", ARQUIVO_TESTES, "-q", "--no-header", "-rf"],
            cwd=RAIZ, capture_output=True, text=True, check=False,
        )
        saida = resultado.stdout + resultado.stderr
    finally:
        ALVO.write_text(original, encoding="utf-8")

    # ---- 6/7. Restauração verificada -----------------------------------
    restaurado = ALVO.read_text(encoding="utf-8")
    if _sha256(restaurado) != hash_original:
        print("[FAIL] arquivo NAO foi restaurado ao conteudo original")
        return 2
    if restaurado != original:
        print("[FAIL] conteudo restaurado difere do original")
        return 2
    print(f"[PASS] arquivo restaurado (sha256={hash_original[:12]})")

    assert resultado is not None

    # ---- 3. Código de saída --------------------------------------------
    if resultado.returncode == 0:
        print("[FAIL] pytest passou com o bloqueio neutralizado: os testes nao protegem")
        return 1
    print(f"[PASS] pytest falhou como esperado (returncode={resultado.returncode})")

    # ---- 5. Não pode ser falha de infraestrutura -----------------------
    infra = [p for p in PADROES_INFRA if p in saida]
    if infra:
        print(f"[FAIL] falha de infraestrutura, nao de comportamento: {infra}")
        print(saida[-2000:])
        return 1

    # ---- 2. A suíte realmente executou? --------------------------------
    coletados = re.search(r"(\d+) (?:tests? collected|passed|failed)", saida)
    if not coletados:
        print("[FAIL] nao foi possivel confirmar que a suite executou")
        print(saida[-2000:])
        return 1
    print(f"[PASS] suite executou ({coletados.group(0)})")

    # ---- 4. Os testes exigidos falharam NOMINALMENTE -------------------
    falhados = set(re.findall(r"^FAILED [^:]+::(\w+)", saida, re.MULTILINE))
    ausentes = [t for t in TESTES_EXIGIDOS if t not in falhados]
    if ausentes:
        print("[FAIL] testes de substituicao NAO falharam apos a neutralizacao:")
        for t in ausentes:
            print(f"       - {t}")
        print(f"       falhas observadas: {sorted(falhados) or '(nenhuma)'}")
        print(saida[-2000:])
        return 1

    print(f"[PASS] testes de substituicao falharam: {list(TESTES_EXIGIDOS)}")
    print(f"[INFO] total de falhas observadas: {len(falhados)}")
    for nome in sorted(falhados):
        print(f"       FAILED {nome}")

    print()
    print("RESULTADO: PASS (os testes detectam a regressao e o arquivo foi restaurado)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
