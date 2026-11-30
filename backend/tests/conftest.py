"""Fixtures compartilhadas do domínio.

Todas as datas são timezone-aware em UTC; o domínio rejeita datas ingênuas.
O intervalo canônico é semi-horário (00:00 → 00:30), com duração de 0,5 h.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.enums import (
    DataOrigin,
    EnergyUnit,
    PriceKind,
    PriceUnit,
    SubsistemaCodigo,
)
from app.domain.models import FonteBase, ObservacaoPreco, RegistroEvento

UTC = UTC


def dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2025, 9, 1, hour, minute, tzinfo=UTC)


@pytest.fixture
def fonte_ons() -> FonteBase:
    return FonteBase(
        fonte_id="ONS",
        nome="ONS Dados Abertos",
        url="https://dados.ons.org.br",
        versao="2026.1",
        data_coleta=dt(0),
        origem=DataOrigin.REAL,
        tipo="CKAN",
    )


@pytest.fixture
def evento_factory(fonte_ons: FonteBase):
    """Cria um RegistroEvento válido, sobrescrevendo campos conforme necessário."""

    def _make(**overrides) -> RegistroEvento:
        base = dict(
            evento_id="E1",
            fonte_id=fonte_ons.fonte_id,
            identificador_ativo="CJU_MAPLN",
            inicio=dt(1, 30),
            fim=dt(2, 0),
            energia_restringida=Decimal("43.2"),
            unidade_energia=EnergyUnit.MWH,
            motivo="CNF",
            origem=DataOrigin.REAL,
            subsistema_codigo=SubsistemaCodigo.NE,
            subsistema_nome="Nordeste",
            ons_id="CJU_MAPLN",
            usina_nome="Conj. Paulino Neves",
        )
        base.update(overrides)
        return RegistroEvento(**base)

    return _make


@pytest.fixture
def preco_factory(fonte_ons: FonteBase):
    """Cria uma ObservacaoPreco válida, sobrescrevendo campos conforme necessário."""

    def _make(**overrides) -> ObservacaoPreco:
        base = dict(
            observacao_id="O1",
            fonte_id=fonte_ons.fonte_id,
            submercado="NE",
            inicio=dt(1, 30),
            fim=dt(2, 0),
            preco=Decimal("194.82"),
            unidade_preco=PriceUnit.BRL_PER_MWH,
            origem=DataOrigin.REAL,
            tipo_preco=PriceKind.CMO,
            subsistema_codigo=SubsistemaCodigo.NE,
            valor_bruto="194.82",
        )
        base.update(overrides)
        return ObservacaoPreco(**base)

    return _make


@pytest.fixture
def meia_hora() -> timedelta:
    return timedelta(minutes=30)
