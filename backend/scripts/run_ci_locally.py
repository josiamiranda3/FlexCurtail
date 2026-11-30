"""Executa localmente a mesma sequência do job de CI.

Reproduz `quality.yml` passo a passo, contra um PostgreSQL já em execução. Serve
para provar o gate antes de abrir o PR e para diagnosticar divergência entre
local e CI.

Uso:
    python scripts/run_ci_locally.py

Requer `FLEXCURTAIL_DATABASE_URL` apontando para um banco local de teste.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PY = sys.executable

sys.path.insert(0, str(RAIZ))

from app.core.guarda_ambiente import exigir_ambiente_de_teste  # noqa: E402

# O gate inclui `alembic downgrade base`, que apaga o schema inteiro. Em
# producao isso destruiria os dados; a guarda exige ambiente de teste.
exigir_ambiente_de_teste("preparar banco para a suite (downgrade base)")

ETAPAS: list[tuple[str, list[str], dict[str, str] | None]] = [
    ("1. Versão do Python", [PY, "--version"], None),
    (
        "3. Testes unitários (sem banco)",
        [PY, "-m", "pytest", "-q", "-m", "not db"],
        {"FLEXCURTAIL_DATABASE_URL": ""},
    ),
    ("4. Ruff", [PY, "-m", "ruff", "check", "app", "tests", "migrations", "scripts"], None),
    (
        "4. Reatividade dos testes de imutabilidade",
        [PY, "scripts/verify_immutability_tests_bite.py"],
        None,
    ),
    ("4. Mypy (strict)", [PY, "-m", "mypy", "app"], None),
    ("5. Alembic upgrade head", [PY, "-m", "alembic", "upgrade", "head"], None),
    ("5. Alembic current", [PY, "-m", "alembic", "current"], None),
    ("6. Testes de integração (db only, sem skip)", [PY, "-m", "pytest", "-q", "-m", "db", "-rs"], None),
    ("6. Suíte completa", [PY, "-m", "pytest", "-q"], None),
    ("6. Verificar C1 e constraints", [PY, "scripts/verify_c1_and_constraints.py"], None),
    ("6. Verificar hash chain", [PY, "scripts/verify_audit_chain.py"], None),
    (
        "6. Verificar concorrencia da cadeia",
        [PY, "scripts/verify_chain_concurrency.py"],
        None,
    ),
    ("7. Alembic downgrade base", [PY, "-m", "alembic", "downgrade", "base"], None),
    ("8. Alembic upgrade head (reaplicação)", [PY, "-m", "alembic", "upgrade", "head"], None),
    ("8. Suíte após reaplicação", [PY, "-m", "pytest", "-q"], None),
]


def _rodar(titulo: str, comando: list[str], env_extra: dict[str, str] | None) -> tuple[bool, str]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    print(f"\n{'=' * 70}\n{titulo}\n{'=' * 70}")
    print("$ " + " ".join(comando))
    resultado = subprocess.run(
        comando, cwd=RAIZ, env=env, capture_output=True, text=True, check=False
    )
    saida = (resultado.stdout + resultado.stderr).strip()
    print(saida[-4000:] if len(saida) > 4000 else saida)
    return resultado.returncode == 0, saida


def main() -> int:
    if not os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip():
        print(
            "FLEXCURTAIL_DATABASE_URL nao definida — o gate de CI exige banco.",
            file=sys.stderr,
        )
        return 2

    falhas: list[str] = []
    for titulo, comando, env_extra in ETAPAS:
        ok, saida = _rodar(titulo, comando, env_extra)
        if not ok:
            falhas.append(titulo)
            print(f"\n>>> FALHOU: {titulo}")
            break
        # O CI proíbe skip de teste de banco.
        if "db only" in titulo and "SKIPPED" in saida:
            falhas.append(titulo + " (teve SKIPPED)")
            print(f"\n>>> FALHOU: {titulo} teve SKIPPED")
            break
        if "db only" in titulo and "no tests ran" in saida:
            falhas.append(titulo + " (nenhum teste)")
            print(f"\n>>> FALHOU: {titulo} nao executou testes")
            break

    print(f"\n{'=' * 70}")
    if falhas:
        print(f"RESULTADO: FALHOU em {falhas}")
        return 1
    print(f"RESULTADO: {len(ETAPAS)}/{len(ETAPAS)} etapas PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
