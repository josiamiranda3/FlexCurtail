"""Testes da aritmética temporal exata (Fase 0.1, item 1.1).

Prova que a duração é derivada apenas de inteiros, sem `total_seconds()` e sem
float em nenhum ponto do caminho.
"""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.calculation import calcular_duracao_horas
from app.domain.enums import DataOrigin, EnergyUnit, PriceUnit
from app.domain.models import IntervaloTemporal, ObservacaoPreco, RegistroEvento
from app.domain.temporal import (
    MICROSSEGUNDOS_POR_HORA,
    duracao_horas,
    para_utc,
)

BRT = timezone(timedelta(hours=-3), "BRT")
DOMAIN = Path(__file__).resolve().parents[1] / "app" / "domain"


def dt(h: int, m: int = 0, s: int = 0, us: int = 0, tz=UTC) -> datetime:
    return datetime(2025, 9, 1, h, m, s, us, tzinfo=tz)


# ------------------------------------------------------- durações canônicas


def test_quinze_minutos():
    assert duracao_horas(dt(1, 0), dt(1, 15)) == Decimal("0.25")


def test_trinta_minutos():
    assert duracao_horas(dt(1, 0), dt(1, 30)) == Decimal("0.5")


def test_sessenta_minutos():
    assert duracao_horas(dt(1, 0), dt(2, 0)) == Decimal("1")


def test_uma_semana():
    assert duracao_horas(dt(0), dt(0) + timedelta(days=7)) == Decimal("168")


def test_segundo_exato():
    esperado = Decimal(1) / Decimal(3600)
    assert duracao_horas(dt(1), dt(1, 0, 1)) == esperado


# ------------------------------------------------------- microssegundos


def test_microssegundos_exatos():
    """1 µs = 1/3_600_000_000 h, exato em Decimal."""
    esperado = Decimal(1) / Decimal(MICROSSEGUNDOS_POR_HORA)
    assert duracao_horas(dt(1), dt(1, 0, 0, 1)) == esperado


def test_meio_segundo_com_microssegundos():
    esperado = Decimal(500_000) / Decimal(MICROSSEGUNDOS_POR_HORA)
    assert duracao_horas(dt(1), dt(1, 0, 0, 500_000)) == esperado


def test_microssegundos_nao_perdem_precisao():
    """500.000,000001 µs de diferença precisa aparecer no resultado."""
    inicio = dt(1, 0, 0, 0)
    fim = dt(1, 0, 0, 500_001)
    exato = Decimal(500_001) / Decimal(MICROSSEGUNDOS_POR_HORA)
    assert duracao_horas(inicio, fim) == exato
    # a diferença de 1 µs é detectável: dois intervalos distintos não colapsam
    outro = duracao_horas(dt(1, 0, 0, 0), dt(1, 0, 0, 500_000))
    assert duracao_horas(inicio, fim) != outro


def test_meia_hora_mais_um_microssegundo():
    base = Decimal("0.5")
    extra = Decimal(1) / Decimal(MICROSSEGUNDOS_POR_HORA)
    assert duracao_horas(dt(1), dt(1, 30, 0, 1)) == base + extra


# ------------------------------------------------------- offsets diferentes


def test_offsets_diferentes_mesmo_instante():
    """10:00-03:00 e 13:00Z são o mesmo instante; a duração não muda."""
    inicio_brt = dt(10, 0, tz=BRT)
    fim_brt = dt(10, 30, tz=BRT)
    inicio_utc = dt(13, 0)
    fim_utc = dt(13, 30)

    assert inicio_brt == inicio_utc
    assert duracao_horas(inicio_brt, fim_brt) == Decimal("0.5")
    assert duracao_horas(inicio_utc, fim_utc) == Decimal("0.5")
    assert duracao_horas(inicio_brt, fim_brt) == duracao_horas(inicio_utc, fim_utc)


def test_intervalo_atravessando_offset():
    """Início em BRT e fim em UTC, atravessando a meia-noite UTC.

    2025-09-01 23:30 BRT == 2025-09-02 02:30Z; até 2025-09-02 03:00Z são 30 min.
    """
    inicio = datetime(2025, 9, 1, 23, 30, tzinfo=BRT)
    fim = datetime(2025, 9, 2, 3, 0, tzinfo=UTC)
    assert inicio.astimezone(UTC) == datetime(2025, 9, 2, 2, 30, tzinfo=UTC)
    assert duracao_horas(inicio, fim) == Decimal("0.5")


def test_para_utc_preserva_instante():
    valor = dt(10, 0, tz=BRT)
    convertido = para_utc(valor)
    assert convertido == valor
    assert convertido.utcoffset() == timedelta(0)


# ------------------------------------------------------- rejeições


def test_intervalo_nulo_rejeitado():
    with pytest.raises(ValueError, match="nulo"):
        duracao_horas(dt(1), dt(1))


def test_intervalo_invertido_rejeitado():
    with pytest.raises(ValueError, match="invertido"):
        duracao_horas(dt(2), dt(1))


def test_intervalo_nulo_com_offsets_diferentes_rejeitado():
    """Mesmo instante expresso em fusos diferentes continua sendo intervalo nulo."""
    with pytest.raises(ValueError, match="nulo"):
        duracao_horas(dt(10, 0, tz=BRT), dt(13, 0))


def test_data_ingenuа_rejeitada():
    with pytest.raises(ValueError, match="fuso"):
        duracao_horas(datetime(2025, 9, 1, 1), dt(2))


def test_data_ingenuа_no_fim_rejeitada():
    with pytest.raises(ValueError, match="fuso"):
        duracao_horas(dt(1), datetime(2025, 9, 1, 2))


# ------------------------------------------------------- integração no domínio


def test_intervalo_temporal_usa_aritmetica_exata():
    i = IntervaloTemporal(dt(1), dt(1, 15))
    assert i.duracao_horas == Decimal("0.25")


def test_evento_usa_aritmetica_exata():
    e = RegistroEvento(
        "E1", "F1", "U1", dt(1), dt(1, 30), Decimal("10"),
        EnergyUnit.MWH, None, DataOrigin.REAL,
    )
    assert e.duracao_horas == Decimal("0.5")


def test_preco_usa_aritmetica_exata():
    o = ObservacaoPreco(
        "O1", "F1", "NE", dt(1), dt(1, 15), Decimal("100"),
        PriceUnit.BRL_PER_MWH, DataOrigin.REAL,
    )
    assert o.duracao_horas == Decimal("0.25")


def test_calcular_duracao_horas_delega_para_aritmetica_exata():
    assert calcular_duracao_horas(dt(1), dt(1, 15)) == Decimal("0.25")


# ------------------------------------------------------- ausência de float


def test_nenhum_total_seconds_no_caminho_de_duracao():
    """Prova estática: `total_seconds` não é chamado em código de produção."""
    for arquivo in (DOMAIN / "temporal.py", DOMAIN / "models.py", DOMAIN / "calculation.py"):
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
        for node in ast.walk(arvore):
            if isinstance(node, ast.Attribute):
                assert node.attr != "total_seconds", (
                    f"{arquivo.name} chama total_seconds() — introduz float"
                )


def test_nenhum_float_no_modulo_temporal():
    """`float()` não é chamado no módulo temporal."""
    arvore = ast.parse((DOMAIN / "temporal.py").read_text(encoding="utf-8"))
    for node in ast.walk(arvore):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "float", "float() proibido no módulo temporal"


def test_duracao_e_sempre_decimal():
    for inicio, fim in (
        (dt(1), dt(1, 15)),
        (dt(1), dt(1, 30)),
        (dt(1), dt(2)),
        (dt(1), dt(1, 0, 0, 1)),
    ):
        assert isinstance(duracao_horas(inicio, fim), Decimal)
