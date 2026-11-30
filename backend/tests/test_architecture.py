"""Testes de integridade arquitetural.

A especificação §18.1 exige que `app.domain` não importe FastAPI, SQLAlchemy,
Pydantic nem `app.persistence`. Este teste falha o build se a regra for violada,
substituindo o `import-linter` (que exigiria uma dependência adicional não
normativa nesta fase).

Também verifica as proibições de linguagem do produto (§30.2) no código de domínio
e a ausência de placeholders proibidos (§28.2 X10).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[1] / "app"
DOMAIN_ROOT = APP_ROOT / "domain"

PROIBIDOS_NO_DOMINIO = {
    "fastapi",
    "sqlalchemy",
    "pydantic",
    "alembic",
    "psycopg",
    "app.persistence",
    "app.api",
    "app.infrastructure",
}

LINGUAGEM_PROIBIDA = (
    "prejuízo comprovado",
    "indenização",
    "elegibilidade regulatória",
    "lucro cessante",
)


def arquivos_python(raiz: Path) -> list[Path]:
    return sorted(p for p in raiz.rglob("*.py") if "__pycache__" not in p.parts)


def imports_de(arquivo: Path) -> set[str]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    encontrados: set[str] = set()
    for node in ast.walk(arvore):
        if isinstance(node, ast.Import):
            for alias in node.names:
                encontrados.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                encontrados.add(node.module)
            if node.level and node.module:
                encontrados.add("." * node.level + node.module)
    return encontrados


def test_dominio_existe():
    assert DOMAIN_ROOT.is_dir()
    assert (DOMAIN_ROOT / "models.py").is_file()
    assert (DOMAIN_ROOT / "calculation.py").is_file()
    assert (DOMAIN_ROOT / "reconciliation.py").is_file()


@pytest.mark.parametrize("arquivo", arquivos_python(DOMAIN_ROOT), ids=lambda p: p.name)
def test_dominio_nao_importa_frameworks(arquivo: Path):
    for modulo in imports_de(arquivo):
        raiz = modulo.split(".")[0]
        assert modulo not in PROIBIDOS_NO_DOMINIO, (
            f"{arquivo.name} importa '{modulo}', proibido no domínio"
        )
        assert raiz not in {"fastapi", "sqlalchemy", "pydantic", "alembic"}, (
            f"{arquivo.name} importa '{modulo}', proibido no domínio"
        )


def test_dominio_nao_usa_sys_path():
    """Proibido resolver importação com caminhos improvisados (§3)."""
    for arquivo in arquivos_python(APP_ROOT):
        texto = arquivo.read_text(encoding="utf-8")
        assert "sys.path" not in texto, f"{arquivo.name} manipula sys.path"


def test_sem_placeholders_proibidos():
    """§28.2 X10: nenhum TODO/FIXME como substituto de implementação.

    O próprio arquivo de teste é excluído: ele precisa nomear os marcadores que
    proíbe. A verificação vale para o código de produção.
    """
    este_arquivo = Path(__file__).resolve()
    alvos = [
        p
        for p in arquivos_python(APP_ROOT) + arquivos_python(APP_ROOT.parent / "tests")
        if p.resolve() != este_arquivo
    ]
    assert alvos, "nenhum arquivo de produção encontrado"
    for arquivo in alvos:
        texto = arquivo.read_text(encoding="utf-8")
        for marcador in ("TODO", "FIXME", "XXX:", "NotImplementedError"):
            assert marcador not in texto, f"{arquivo.name} contém '{marcador}'"


def test_linguagem_regulatoria_ausente_do_codigo():
    """O produto não AFIRMA prejuízo, indenização ou elegibilidade.

    Menções em contexto de negação são obrigatórias (são os avisos legais exigidos
    pela especificação). O que se proíbe é a asserção afirmativa.
    """
    negacoes = ("não", "nao", "nunca", "jamais", "proibid")
    for arquivo in arquivos_python(APP_ROOT):
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            minuscula = linha.lower()
            for termo in LINGUAGEM_PROIBIDA:
                if termo not in minuscula:
                    continue
                contexto_negado = any(n in minuscula for n in negacoes)
                assert contexto_negado, (
                    f"{arquivo.name}: '{termo}' usado de forma afirmativa — "
                    f"o produto não pode declarar isso"
                )


def test_nenhum_float_no_caminho_de_calculo():
    """§18.3: nenhum float em caminho financeiro. O cast explícito é proibido."""
    fonte = (DOMAIN_ROOT / "calculation.py").read_text(encoding="utf-8")
    arvore = ast.parse(fonte)
    for node in ast.walk(arvore):
        # proíbe a chamada float(...) no motor
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "float", "float() proibido no motor de cálculo"
