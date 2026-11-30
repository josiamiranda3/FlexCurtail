"""Guarda de isolamento dos testes destrutivos.

## Problema que resolve

Testes de migração executam `alembic downgrade base`, que **apaga todas as
tabelas**. Como eles leem `FLEXCURTAIL_DATABASE_URL`, apontar a suíte para o
banco de trabalho (`flexcurtail_fase2`) destrói o estado entre etapas — foi o que
aconteceu duas vezes nas Fases 4 e 5, quebrando o E2E seguinte de forma
silenciosa.

## Regra

Testes que alteram schema (`downgrade base`, `upgrade head`) só rodam se:

1. A URL apontar para um banco cujo nome contenha `test` ou `pytest`; **e**
2. A variável `FLEXCURTAIL_ALLOW_SCHEMA_RESET=1` estiver definida.

Fora disso, o teste é **pulado com motivo explícito** — nunca falha em silêncio,
nunca destrói o banco de trabalho.

Um banco chamado `flexcurtail_fase2` não contém `test`, então a suíte completa
não o destrói.
"""

from __future__ import annotations

import os
from urllib.parse import urlparse

__all__ = [
    "url_banco",
    "nome_banco",
    "eh_banco_descartavel",
    "motivo_para_pular_reset",
    "pode_resetar_schema",
]


def url_banco() -> str:
    """URL efetiva do banco usada pelos testes."""
    return os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()


def nome_banco(url: str | None = None) -> str:
    """Extrai o nome do banco da URL. Vazio se não for possível."""
    alvo = url if url is not None else url_banco()
    if not alvo:
        return ""
    # SQLAlchemy usa `postgresql+psycopg://`; urlparse não conhece o sufixo.
    limpa = alvo.replace("postgresql+psycopg", "postgresql")
    try:
        caminho = urlparse(limpa).path or ""
    except ValueError:
        return ""
    return caminho.lstrip("/").strip()


def eh_banco_descartavel(url: str | None = None) -> bool:
    """O banco é dedicado a teste?

    Considera descartável o nome que contém `test` ou `pytest`. O banco de
    trabalho (`flexcurtail_fase2`) e o de demonstração (`postgres`) **não** são.
    """
    nome = nome_banco(url).lower()
    if not nome:
        return False
    return "test" in nome or "pytest" in nome


def motivo_para_pular_reset() -> str | None:
    """Devolve o motivo do skip, ou None se o reset é permitido."""
    url = url_banco()
    if not url:
        return "FLEXCURTAIL_DATABASE_URL nao definida"
    if not eh_banco_descartavel(url):
        return (
            f"banco {nome_banco(url)!r} nao e descartavel; "
            "testes de schema exigem banco dedicado (nome com 'test')"
        )
    if os.environ.get("FLEXCURTAIL_ALLOW_SCHEMA_RESET", "").strip() != "1":
        return (
            "FLEXCURTAIL_ALLOW_SCHEMA_RESET != '1'; "
            "reset de schema exige confirmacao explicita"
        )
    return None


def pode_resetar_schema() -> bool:
    return motivo_para_pular_reset() is None
