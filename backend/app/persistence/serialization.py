"""Serialização de valores de domínio para JSON/JSONB.

O domínio guarda conteúdo congelado (`FrozenMapping`/`tuple`) para que o hash seja
verificável. O driver PostgreSQL não conhece esses tipos — e não deveria: adaptar
tipos de domínio a um driver específico inverteria a direção da dependência.

A conversão acontece aqui, na borda de persistência. O conteúdo é idêntico; só a
mutabilidade muda.
"""

from __future__ import annotations

import json
from typing import Any

from app.domain.immutability import FrozenMapping

__all__ = ["descongelar", "para_jsonb", "serializar"]


def descongelar(valor: Any) -> Any:
    """Converte estruturas congeladas de domínio em `dict`/`list` comuns.

    Trata também valores já embrulhados em `Jsonb`, extraindo o conteúdo antes de
    descongelar — caso contrário o driver receberia `Jsonb` dentro de `Jsonb`.
    """
    if valor is None:
        return None

    try:
        from psycopg.types.json import Jsonb

        if isinstance(valor, Jsonb):
            valor = valor.obj
    except Exception:  # noqa: BLE001 - driver ausente
        pass

    if isinstance(valor, FrozenMapping):
        return {k: descongelar(v) for k, v in valor.items()}
    if isinstance(valor, dict):
        return {k: descongelar(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [descongelar(v) for v in valor]
    if isinstance(valor, (set, frozenset)):
        return [descongelar(v) for v in valor]
    return valor


def para_jsonb(valor: Any) -> Any:
    """Prepara um valor de domínio para gravação em coluna JSONB.

    Idempotente e seguro contra duplo embrulho. psycopg 3 não adapta `dict`
    implicitamente em placeholder `%s`; é preciso `Jsonb`.
    """
    if valor is None:
        return None

    try:
        from psycopg.types.json import Jsonb
    except Exception:  # noqa: BLE001 - driver ausente
        return descongelar(valor)

    return Jsonb(descongelar(valor))


def serializar(valor: Any) -> str:
    """JSON textual com a mesma canonização usada pelo hash."""
    return json.dumps(
        descongelar(valor),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
