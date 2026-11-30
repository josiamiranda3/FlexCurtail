"""Testes do repositório em memória.

Os 2 testes originais são preservados. Acrescentam-se os casos das novas
coleções e a integridade da cadeia de auditoria.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.domain.audit import construir_cadeia
from app.domain.enums import (
    CalculationStatus,
    CurrencyUnit,
    DataOrigin,
)
from app.domain.models import (
    ArtefatoBruto,
    AssociacaoEventoPreco,
    EventoAuditoria,
    ExecucaoCalculo,
    FonteBase,
    ObservacaoPreco,
    PremissaCenario,
    RegistroEvento,
    Usuario,
)
from app.persistence.repository import InMemoryRepository

UTC = UTC


def dt(h: int) -> datetime:
    return datetime(2025, 9, 1, h, tzinfo=UTC)


# --------------------------------------------------------------- preservados


def test_persistencia():
    r = InMemoryRepository()
    r.salvar_fonte(FonteBase("F1", "ONS", "https://dados.ons.org.br", "1", dt(0), DataOrigin.REAL))
    r.salvar_evento(
        RegistroEvento("E1", "F1", "U1", dt(1), dt(2), Decimal("10"), "MWh", None, DataOrigin.REAL)
    )
    r.salvar_preco(
        ObservacaoPreco("O1", "F1", "SE", dt(1), dt(2), Decimal("100"), "BRL/MWh", DataOrigin.REAL)
    )
    r.salvar_associacao(AssociacaoEventoPreco("A1", "E1", "O1", "intervalo_exato", DataOrigin.REAL))
    r.salvar_premissa(PremissaCenario("P1", "cenario", Decimal("25"), DataOrigin.REAL))
    r.salvar_execucao(
        ExecucaoCalculo(
            "X1", "E1", "A1", "P1", CalculationStatus.CALCULATED, Decimal("1000"), None,
            CurrencyUnit.BRL, DataOrigin.REAL, {}, "1", dt(3),
        )
    )
    assert r.recuperar_execucao("X1").evento_id == "E1"


def test_duplicidade():
    r = InMemoryRepository()
    r.salvar_fonte(FonteBase("F1", "ONS", "https://dados.ons.org.br", "1", dt(0), DataOrigin.REAL))
    with pytest.raises(ValueError):
        r.salvar_fonte(FonteBase("F1", "ONS", "https://dados.ons.org.br", "1", dt(0), DataOrigin.REAL))


# ------------------------------------------------------------------ novas


def test_evento_exige_fonte_existente():
    r = InMemoryRepository()
    with pytest.raises(ValueError):
        r.salvar_evento(
            RegistroEvento("E1", "NAO_EXISTE", "U1", dt(1), dt(2), Decimal("10"), "MWh", None, DataOrigin.REAL)
        )


def test_associacao_exige_evento_e_preco():
    r = InMemoryRepository()
    r.salvar_fonte(FonteBase("F1", "ONS", "https://x", "1", dt(0), DataOrigin.REAL))
    with pytest.raises(ValueError):
        r.salvar_associacao(AssociacaoEventoPreco("A1", "E1", "O1", "R", DataOrigin.REAL))


def test_artefato_impede_hash_duplicado():
    r = InMemoryRepository()
    h = "b" * 64
    r.salvar_artefato(ArtefatoBruto("A1", "I1", "x.csv", "https://x", 10, h, dt(0), "k1"))
    with pytest.raises(ValueError):
        r.salvar_artefato(ArtefatoBruto("A2", "I2", "y.csv", "https://y", 20, h, dt(0), "k2"))


def test_artefato_por_hash():
    r = InMemoryRepository()
    h = "c" * 64
    r.salvar_artefato(ArtefatoBruto("A1", "I1", "x.csv", "https://x", 10, h, dt(0), "k"))
    assert r.artefato_por_hash(h) is not None
    assert r.artefato_por_hash("d" * 64) is None


def test_usuario_impede_email_duplicado():
    r = InMemoryRepository()
    from app.domain.enums import Role

    r.salvar_usuario(Usuario("U1", "a@b.com", "A", "hash", Role.ANALYST))
    with pytest.raises(ValueError):
        r.salvar_usuario(Usuario("U2", "a@b.com", "B", "hash", Role.VIEWER))


def test_auditoria_valida_hash_chain():
    """A cadeia aceita só passa com hashes reais encadeados."""
    r = InMemoryRepository()
    cadeia = construir_cadeia(
        [
            {
                "id": "EV1",
                "ocorrido_em": dt(0),
                "acao": "CREATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
            },
            {
                "id": "EV2",
                "ocorrido_em": dt(1),
                "acao": "UPDATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
            },
        ]
    )
    for evento in cadeia:
        r.registrar_auditoria(evento)
    assert len(r.auditoria) == 2
    assert r.verificar_auditoria().valida is True


def test_auditoria_rejeita_quebra_de_cadeia():
    """Evento legítimo cujo hash_anterior não é o último hash_atual."""
    r = InMemoryRepository()
    cadeia = construir_cadeia(
        [
            {
                "id": "EV1",
                "ocorrido_em": dt(0),
                "acao": "CREATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
            }
        ]
    )
    r.registrar_auditoria(cadeia[0])

    intruso = EventoAuditoria(
        evento_id="EV2",
        sequencia=2,
        ocorrido_em=dt(1),
        acao="UPDATE",
        entidade_tipo="event",
        entidade_id="E1",
        hash_anterior="z" * 64,
        hash_atual="b" * 64,
    )
    with pytest.raises(ValueError, match="hash chain quebrada"):
        r.registrar_auditoria(intruso)
    assert len(r.auditoria) == 1


def test_auditoria_rejeita_hash_forjado():
    """Encadeamento correto, mas hash_atual não corresponde ao conteúdo."""
    r = InMemoryRepository()
    cadeia = construir_cadeia(
        [
            {
                "id": "EV1",
                "ocorrido_em": dt(0),
                "acao": "CREATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
            }
        ]
    )
    legitimo = cadeia[0]
    forjado = EventoAuditoria(
        evento_id=legitimo.evento_id,
        sequencia=legitimo.sequencia,
        ocorrido_em=legitimo.ocorrido_em,
        acao="DELETE",  # conteúdo diferente do que gerou o hash
        entidade_tipo=legitimo.entidade_tipo,
        entidade_id=legitimo.entidade_id,
        hash_anterior=legitimo.hash_anterior,
        hash_atual=legitimo.hash_atual,
    )
    with pytest.raises(ValueError, match="nao corresponde ao conteudo"):
        r.registrar_auditoria(forjado)


def test_auditoria_e_append_only():
    """Não existe API de remoção nem de alteração na trilha."""
    r = InMemoryRepository()
    assert not hasattr(r, "remover_auditoria")
    assert not hasattr(r, "atualizar_auditoria")
