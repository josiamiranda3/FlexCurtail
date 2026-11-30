"""Aritmética temporal exata do domínio.

Motivo da existência: `timedelta.total_seconds()` devolve `float`. Um float
intermediário em caminho de energia contamina o resultado com erro de
representação — exatamente o que a especificação §18.3 proíbe.

Aqui a duração é derivada apenas de inteiros (`timedelta.days`,
`timedelta.seconds`, `timedelta.microseconds`) convertidos para `Decimal`, sem
nenhum float em nenhum ponto.

Normalização para UTC: `datetime` com `tzinfo` distintos são comparados pelo
instante absoluto, mas converter explicitamente para UTC elimina qualquer
dependência de implementação de `tzinfo` customizado e documenta a intenção. Um
intervalo de 10:00-03:00 a 10:30-03:00 e outro de 13:00+00:00 a 13:30+00:00
representam o mesmo intervalo e produzem a mesma duração.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

__all__ = [
    "MICROSSEGUNDOS_POR_HORA",
    "SEGUNDOS_POR_HORA",
    "duracao_horas",
    "exigir_aware",
    "para_utc",
]

SEGUNDOS_POR_HORA = 3600
MICROSSEGUNDOS_POR_SEGUNDO = 1_000_000
MICROSSEGUNDOS_POR_HORA = SEGUNDOS_POR_HORA * MICROSSEGUNDOS_POR_SEGUNDO

_DECIMAL_MICROSSEGUNDOS_POR_HORA = Decimal(MICROSSEGUNDOS_POR_HORA)


def exigir_aware(value: datetime, field_name: str) -> datetime:
    """Exige `datetime` com fuso. Data ingênua é erro de domínio."""
    if not isinstance(value, datetime):
        raise ValueError(f"{field_name} deve ser datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} deve ter fuso horario (timezone-aware)")
    return value


def para_utc(value: datetime) -> datetime:
    """Converte para UTC preservando o mesmo instante."""
    exigir_aware(value, "instante")
    return value.astimezone(UTC)


def _microssegundos_de(delta: timedelta) -> int:
    """Microssegundos totais como inteiro exato.

    `timedelta` é normalizado em dias/segundos/microssegundos — todos inteiros.
    Não há passagem por `total_seconds()`, portanto não há float.
    """
    return (
        (delta.days * 86_400 + delta.seconds) * MICROSSEGUNDOS_POR_SEGUNDO
        + delta.microseconds
    )


def duracao_horas(inicio: datetime, fim: datetime) -> Decimal:
    """Duração em horas como `Decimal` exato.

    Rejeita intervalo nulo ou invertido. Não presume granularidade: um intervalo
    de 15 min produz `0.25`, um de 30 min produz `0.5`, um de 1 h produz `1`.
    """
    exigir_aware(inicio, "inicio")
    exigir_aware(fim, "fim")

    inicio_utc = para_utc(inicio)
    fim_utc = para_utc(fim)

    if fim_utc == inicio_utc:
        raise ValueError("intervalo nulo: fim deve ser posterior ao inicio")
    if fim_utc < inicio_utc:
        raise ValueError("intervalo invertido: fim deve ser posterior ao inicio")

    microssegundos = _microssegundos_de(fim_utc - inicio_utc)
    if microssegundos <= 0:  # pragma: no cover - defesa contra tzinfo exótico
        raise ValueError("duracao deve ser positiva")

    return Decimal(microssegundos) / _DECIMAL_MICROSSEGUNDOS_POR_HORA
