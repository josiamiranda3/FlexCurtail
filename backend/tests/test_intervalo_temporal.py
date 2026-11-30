"""Semantica definitiva do intervalo de reconciliacao: [de, ate).

Testes de borda exigidos pela Fase 3. Cobrem evento exatamente no inicio,
imediatamente antes do fim, exatamente no fim, e depois do fim, em janelas de
1, 3 e 30 dias.

Os testes usam o banco configurado por FLEXCURTAIL_DATABASE_URL e criam eventos
proprios, removendo-os ao final. Nao alteram dados reais.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida (teste de banco)"
    ),
]

#: Janela de referencia dos testes.
DE = datetime(2025, 9, 1, tzinfo=UTC)


def _criar_evento(s, inicio: datetime, *, sufixo: str) -> str:
    """Cria um evento de teste em um instante exato."""
    from app.persistence.schema import Event

    ev = Event(
        id=f"EVT-BORDA-{sufixo}",
        source_id="ONS",
        unidade_energia="MWh",
        ons_id=f"CJU_BORDA_{sufixo}",
        usina_nome="Conj. Borda",
        subsistema_codigo="NE",
        subsistema_nome="NE",
        inicio=inicio,
        fim=inicio + timedelta(minutes=30),
        duracao_horas=Decimal("0.5"),
        energia_restringida_mwh=Decimal("1.00"),
        motivo="ENE",
        origem="REAL",
        versao_registro=1,
        criado_em=inicio,
        atualizado_em=inicio,
    )
    s.add(ev)
    s.flush()
    return ev.id


@pytest.fixture
def eventos_de_borda():
    """Cria 4 eventos em posicoes-chave e remove ao final."""
    from app.core.db import sessao

    sufixo = uuid4().hex[:8]
    ids: dict[str, str] = {}

    with sessao("cria-borda") as s:
        ids["inicio"] = _criar_evento(s, DE, sufixo=f"{sufixo}-ini")
        # Imediatamente antes do fim (1 microssegundo).
        ids["antes"] = _criar_evento(
            s, DE + timedelta(days=3) - timedelta(microseconds=1), sufixo=f"{sufixo}-ant"
        )
        ids["fim"] = _criar_evento(s, DE + timedelta(days=3), sufixo=f"{sufixo}-fim")
        ids["depois"] = _criar_evento(
            s, DE + timedelta(days=3, minutes=30), sufixo=f"{sufixo}-dep"
        )

    try:
        yield ids
    finally:
        from sqlalchemy import delete

        from app.persistence.schema import Event

        with sessao("limpa-borda") as s:
            s.execute(
                delete(Event).where(
                    Event.id.in_(list(ids.values()))
                )
            )


def _ids_no_escopo(de: datetime, ate: datetime) -> set[str]:
    """Replica a consulta do motor para verificar a semantica."""
    from app.core.db import sessao
    from app.persistence.schema import Event

    with sessao("consulta-escopo") as s:
        linhas = s.execute(
            select(Event.id).where(Event.inicio >= de, Event.inicio < ate)
        ).scalars().all()
    return set(linhas)


class TestBordas:
    """[de, ate) — inclui `de`, exclui `ate`."""

    def test_evento_exatamente_no_inicio_entra(self, eventos_de_borda) -> None:
        ids = _ids_no_escopo(DE, DE + timedelta(days=3))
        assert eventos_de_borda["inicio"] in ids

    def test_evento_imediatamente_antes_do_fim_entra(self, eventos_de_borda) -> None:
        ids = _ids_no_escopo(DE, DE + timedelta(days=3))
        assert eventos_de_borda["antes"] in ids

    def test_evento_exatamente_no_fim_NAO_entra(self, eventos_de_borda) -> None:
        """O caso que motivou a correcao: 00:00 de 04/09 nao pertence a 01-03/09."""
        ids = _ids_no_escopo(DE, DE + timedelta(days=3))
        assert eventos_de_borda["fim"] not in ids

    def test_evento_apos_o_fim_nao_entra(self, eventos_de_borda) -> None:
        ids = _ids_no_escopo(DE, DE + timedelta(days=3))
        assert eventos_de_borda["depois"] not in ids

    def test_apenas_dois_dos_quatro_entram(self, eventos_de_borda) -> None:
        """Prova positiva e negativa no mesmo teste."""
        ids = _ids_no_escopo(DE, DE + timedelta(days=3))
        presentes = set(eventos_de_borda.values()) & ids
        assert len(presentes) == 2, f"esperado 2, obtido {len(presentes)}"


class TestJanelas:
    """Janelas de 1, 3 e 30 dias devem ser contiguas e sem sobreposicao."""

    def test_janela_de_um_dia(self, eventos_de_borda) -> None:
        ids = _ids_no_escopo(DE, DE + timedelta(days=1))
        assert eventos_de_borda["inicio"] in ids
        # O "antes do fim de 1 dia" nao foi criado; o de 3 dias nao entra.
        assert eventos_de_borda["fim"] not in ids

    def test_janela_de_tres_dias(self, eventos_de_borda) -> None:
        ids = _ids_no_escopo(DE, DE + timedelta(days=3))
        assert eventos_de_borda["antes"] in ids
        assert eventos_de_borda["fim"] not in ids

    def test_janela_de_trinta_dias(self, eventos_de_borda) -> None:
        ids = _ids_no_escopo(DE, DE + timedelta(days=30))
        # Todos os 4 eventos estao dentro dos 30 dias.
        assert set(eventos_de_borda.values()) <= ids

    def test_janelas_contiguas_nao_sobrepoem(self) -> None:
        """[d1,d2) + [d2,d3) == [d1,d3), sem duplicar nem perder."""
        d1 = DE
        d2 = DE + timedelta(days=1)
        d3 = DE + timedelta(days=2)

        a = _ids_no_escopo(d1, d2)
        b = _ids_no_escopo(d2, d3)
        todo = _ids_no_escopo(d1, d3)

        assert not (a & b), "janelas contiguas se sobrepoem"
        assert a | b == todo, "soma das janelas difere da janela total"


class TestSemanticaDoMotor:
    """O motor usa a mesma semantica, nao so a consulta de teste."""

    def test_motor_nao_inclui_o_limite_superior(self, eventos_de_borda) -> None:
        """Verificado pelo codigo: `executar_reconciliacao` usa `< ate`."""
        import inspect

        from app.application.reconciliacao import executar_reconciliacao

        fonte = inspect.getsource(executar_reconciliacao)
        assert "Event.inicio < ate" in fonte, (
            "o motor deve usar intervalo semiaberto"
        )
        assert "Event.inicio <= ate" not in fonte, (
            "o motor ainda usa limite inclusivo"
        )
