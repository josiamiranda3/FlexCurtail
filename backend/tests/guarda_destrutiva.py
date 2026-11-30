"""Guarda de operações DESTRUTIVAS em testes.

## Por que existe (incidente de 29/11/2026)

`test_fase01_db.py` executava `TRUNCATE ... CASCADE` em 13 tabelas. Tinha apenas
`skipif(not URL)` — bastava a variável existir para o teste apagar tudo.

Numa execução da suíte com `FLEXCURTAIL_DATABASE_URL` apontada para o banco de
trabalho `flexcurtail_fase2`, o TRUNCATE apagou **26.844 reconciliações** e
**134.220 evidências**. O dano só não atingiu o banco original porque a variável
apontava para o isolado.

`guarda_schema.py` já protegia `alembic downgrade base`. Ele **não** cobria DML
destrutivo — TRUNCATE/DELETE em massa não são operações de schema.

## Regra única

Uma operação destrutiva só roda se:

1. O banco tiver nome explicitamente descartável (`test` ou `pytest`); **e**
2. `FLEXCURTAIL_ALLOW_DESTRUTIVO=1` estiver definida.

Fora disso, o teste é **pulado com motivo explícito** — nunca falha em silêncio,
nunca destrói dado.

## Nomes explicitamente proibidos

Além da regra por sufixo, há uma lista negra: bancos cujo nome contenha
`fase2`, `postgres` puro, `production`, `prod` ou `original` são **sempre**
recusados, mesmo que alguém marque a variável. Defesa em profundidade: um erro
de digitação na variável não deve custar 26 mil registros.
"""

from __future__ import annotations

import os
from urllib.parse import urlparse

__all__ = [
    "nome_banco_atual",
    "eh_descartavel",
    "motivo_para_pular_destrutivo",
    "pode_destruir",
    "exigir_banco_descartavel",
]


#: Fragmentos de nome que NUNCA podem sofrer operação destrutiva.
#: Verificado em minúsculas, por substring.
_NOMES_PROIBIDOS = frozenset(
    {
        "fase2",       # banco de trabalho do isolado
        "fase3",
        "fase4",
        "fase5",
        "original",
        "producao",
        "production",
        "prod",
    }
)

#: Marcadores que identificam banco descartável.
_MARCADORES_DESCARTAVEIS = ("test", "pytest", "tmp", "temp")

#: Variável que autoriza explicitamente a operação destrutiva.
VARIAVEL_AUTORIZACAO = "FLEXCURTAIL_ALLOW_DESTRUTIVO"


def nome_banco_atual(url: str | None = None) -> str:
    """Nome do banco da URL efetiva dos testes."""
    bruta = url or os.environ.get("FLEXCURTAIL_DATABASE_URL", "")
    if not bruta:
        return ""
    # Normaliza o driver para o urlparse entender.
    normalizada = bruta.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        return (urlparse(normalizada).path or "").lstrip("/") or ""
    except ValueError:
        return ""


def eh_descartavel(url: str | None = None) -> bool:
    """O banco é explicitamente descartável?

    Exige marcador no nome **e** ausência de nome proibido.
    """
    nome = nome_banco_atual(url).lower()
    if not nome:
        return False
    if any(proibido in nome for proibido in _NOMES_PROIBIDOS):
        return False
    return any(marcador in nome for marcador in _MARCADORES_DESCARTAVEIS)


def motivo_para_pular_destrutivo(url: str | None = None) -> str | None:
    """Motivo para pular, ou `None` se a operação destrutiva é permitida.

    Devolve texto **específico** — quem lê o skip precisa saber o que fazer.
    """
    nome = nome_banco_atual(url)

    if not nome:
        return (
            "FLEXCURTAIL_DATABASE_URL nao definida: operacao destrutiva "
            "exige banco descartavel explicito"
        )

    if any(proibido in nome.lower() for proibido in _NOMES_PROIBIDOS):
        return (
            f"banco {nome!r} esta na lista de nomes PROIBIDOS para operacao "
            "destrutiva (banco de trabalho ou original). Use um banco com "
            "'test' no nome."
        )

    if not eh_descartavel(url):
        return (
            f"banco {nome!r} nao e descartavel: o nome precisa conter um de "
            f"{_MARCADORES_DESCARTAVEIS}. Operacao destrutiva bloqueada."
        )

    if os.environ.get(VARIAVEL_AUTORIZACAO, "").strip() != "1":
        return (
            f"{VARIAVEL_AUTORIZACAO}=1 nao definida: operacao destrutiva "
            "exige autorizacao explicita"
        )

    return None


def pode_destruir(url: str | None = None) -> bool:
    """A operação destrutiva pode rodar?"""
    return motivo_para_pular_destrutivo(url) is None


def exigir_banco_descartavel(url: str | None = None) -> None:
    """Levanta `RuntimeError` se o banco não for descartável.

    Use **antes** de qualquer TRUNCATE/DELETE em massa, como segunda barreira:
    mesmo que alguém remova o skip, a função aborta a transação antes do SQL.
    """
    motivo = motivo_para_pular_destrutivo(url)
    if motivo is not None:
        raise RuntimeError(f"operacao destrutiva BLOQUEADA: {motivo}")
