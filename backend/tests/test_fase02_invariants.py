"""Testes de regressão da Fase 0.2 — invariantes de domínio.

Cobre:
  - 2.4 as cinco evidências obrigatórias para ASSOCIATED;
  - 3   validação Decimal padronizada em `calcular_gnra_mwh`.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.calculation import calcular_gnra_mwh
from app.domain.enums import (
    AssociationVerdict,
    Confidence,
    DataOrigin,
    EvidenceResult,
    EvidenceType,
)
from app.domain.models import AssociacaoEventoPreco, EvidenciaAssociacao

TIPOS_NORMATIVOS = (
    EvidenceType.IDENTIFIER,
    EvidenceType.PERIOD,
    EvidenceType.UNIT,
    EvidenceType.SEMANTICS,
    EvidenceType.DATA,
)


def _ev(tipo: EvidenceType, resultado: EvidenceResult = EvidenceResult.PASS,
        obrigatoria: bool = True, ordem: int = 0) -> EvidenciaAssociacao:
    return EvidenciaAssociacao(
        tipo=tipo,
        resultado=resultado,
        obrigatoria=obrigatoria,
        mensagem="ok",
        ordem=ordem,
    )


def _cinco_pass() -> tuple[EvidenciaAssociacao, ...]:
    return tuple(_ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS))


def _associacao(evidencias, veredito=AssociationVerdict.ASSOCIATED,
                observacao_id="O1") -> AssociacaoEventoPreco:
    return AssociacaoEventoPreco(
        associacao_id="A1",
        evento_id="E1",
        observacao_id=observacao_id,
        regra="R1-R5",
        origem=DataOrigin.REAL,
        veredito=veredito,
        confianca=Confidence.HIGH,
        evidencias=evidencias,
    )


# =========================================================== 2.4


def test_associated_com_cinco_evidencias_pass():
    a = _associacao(_cinco_pass())
    assert a.veredito is AssociationVerdict.ASSOCIATED
    assert len(a.evidencias) == 5


def test_associated_com_uma_evidencia_ausente():
    evidencias = tuple(_ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS[:-1]))
    with pytest.raises(ValueError, match="ausentes: DATA"):
        _associacao(evidencias)


def test_associated_com_duas_evidencias_ausentes():
    evidencias = tuple(_ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS[:3]))
    with pytest.raises(ValueError, match="ausentes"):
        _associacao(evidencias)


def test_associated_com_evidencia_duplicada():
    evidencias = tuple(_ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS))
    # substitui SEMANTICS por uma segunda DATA
    evidencias = evidencias[:3] + (_ev(EvidenceType.DATA, ordem=4), _ev(EvidenceType.DATA, ordem=4))
    with pytest.raises(ValueError, match="duplicadas"):
        _associacao(evidencias)


def test_associated_com_evidencia_em_fail():
    evidencias = list(_ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS))
    evidencias[1] = _ev(EvidenceType.PERIOD, EvidenceResult.FAIL, ordem=1)
    with pytest.raises(ValueError, match="PERIOD=FAIL"):
        _associacao(tuple(evidencias))


def test_associated_com_evidencia_em_warn():
    """WARN não é PASS: impede ASSOCIATED."""
    evidencias = list(_ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS))
    evidencias[4] = _ev(EvidenceType.DATA, EvidenceResult.WARN, ordem=4)
    with pytest.raises(ValueError, match="DATA=WARN"):
        _associacao(tuple(evidencias))


def test_associated_sem_nenhuma_evidencia():
    with pytest.raises(ValueError, match="nenhuma foi"):
        _associacao(())


def test_associated_sem_observacao():
    with pytest.raises(ValueError, match="ASSOCIATED exige observacao"):
        _associacao(_cinco_pass(), observacao_id=None)


# ---------------------------------------------------- outros vereditos


def test_insufficient_com_observacao_presente():
    """Preservado: candidato rastreável é permitido sem decisão."""
    a = _associacao(
        (_ev(EvidenceType.IDENTIFIER), _ev(EvidenceType.DATA, EvidenceResult.FAIL)),
        veredito=AssociationVerdict.INSUFFICIENT_INFORMATION,
        observacao_id="O1",
    )
    assert a.observacao_id == "O1"


def test_insufficient_sem_observacao():
    a = _associacao(
        (_ev(EvidenceType.DATA, EvidenceResult.FAIL),),
        veredito=AssociationVerdict.INSUFFICIENT_INFORMATION,
        observacao_id=None,
    )
    assert a.observacao_id is None


def test_no_match_sem_observacao():
    a = _associacao((), veredito=AssociationVerdict.NO_MATCH, observacao_id=None)
    assert a.veredito is AssociationVerdict.NO_MATCH


def test_incompatible_nao_exige_cinco_evidencias():
    """A exigência das cinco vale apenas para ASSOCIATED."""
    a = _associacao(
        (_ev(EvidenceType.PERIOD, EvidenceResult.FAIL),),
        veredito=AssociationVerdict.INCOMPATIBLE,
        observacao_id="O1",
    )
    assert a.veredito is AssociationVerdict.INCOMPATIBLE


def test_synthetic_sem_observacao():
    a = _associacao((), veredito=AssociationVerdict.SYNTHETIC, observacao_id=None)
    assert a.veredito is AssociationVerdict.SYNTHETIC


def test_evidencias_nao_obrigatorias_sao_rejeitadas():
    """Fase 0.3 — INVERSÃO DELIBERADA.

    A Fase 0.2 aceitava as cinco evidências em PASS mesmo com
    `obrigatoria=False`. Isso violava a regra normativa: se o emissor declara uma
    evidência como opcional, a associação não está integralmente fundamentada.
    O comportamento correto é rejeitar.
    """
    evidencias = tuple(
        _ev(t, obrigatoria=False, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS)
    )
    with pytest.raises(ValueError, match="marcadas obrigatoria=True"):
        _associacao(evidencias)


@pytest.mark.parametrize("indice", range(len(TIPOS_NORMATIVOS)))
def test_uma_unica_evidencia_nao_obrigatoria_rejeita(indice):
    """Basta UMA marcada como opcional para invalidar o veredito."""
    evidencias = [
        _ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS)
    ]
    tipo = TIPOS_NORMATIVOS[indice]
    evidencias[indice] = _ev(tipo, obrigatoria=False, ordem=indice)
    with pytest.raises(ValueError, match=f"opcionais: {tipo.value}"):
        _associacao(tuple(evidencias))


def test_duas_evidencias_nao_obrigatorias_rejeita():
    evidencias = [
        _ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS)
    ]
    evidencias[0] = _ev(EvidenceType.IDENTIFIER, obrigatoria=False, ordem=0)
    evidencias[2] = _ev(EvidenceType.UNIT, obrigatoria=False, ordem=2)
    with pytest.raises(ValueError, match="opcionais: IDENTIFIER, UNIT"):
        _associacao(tuple(evidencias))


def test_cinco_obrigatorias_e_aceito():
    """Contraprova: todas obrigatorias em PASS continua válido."""
    a = _associacao(tuple(_ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS)))
    assert a.veredito is AssociationVerdict.ASSOCIATED


def test_falha_em_evidencia_nao_obrigatoria_tambem_bloqueia():
    evidencias = list(_ev(t, ordem=i) for i, t in enumerate(TIPOS_NORMATIVOS))
    evidencias[3] = _ev(EvidenceType.SEMANTICS, EvidenceResult.FAIL,
                        obrigatoria=False, ordem=3)
    with pytest.raises(ValueError, match="SEMANTICS=FAIL"):
        _associacao(tuple(evidencias))


# =========================================================== 3 — GNRA


def test_gnra_decimal_valido():
    assert calcular_gnra_mwh(Decimal("450"), Decimal("400"), Decimal("0.5")) == Decimal("25.0")


def test_gnra_aceita_string_decimal():
    assert calcular_gnra_mwh("450", "400", "0.5") == Decimal("25.0")


def test_gnra_aceita_int():
    assert calcular_gnra_mwh(450, 400, 1) == Decimal("50")


def test_gnra_negativa_vira_zero():
    assert calcular_gnra_mwh(Decimal("400"), Decimal("450"), Decimal("0.5")) == Decimal("0")


def test_gnra_nan_rejeitado():
    with pytest.raises(ValueError, match="finito"):
        calcular_gnra_mwh(Decimal("NaN"), Decimal("400"), Decimal("0.5"))


def test_gnra_infinito_positivo_rejeitado():
    with pytest.raises(ValueError, match="finito"):
        calcular_gnra_mwh(Decimal("Infinity"), Decimal("400"), Decimal("0.5"))


def test_gnra_infinito_negativo_rejeitado():
    with pytest.raises(ValueError, match="finito"):
        calcular_gnra_mwh(Decimal("400"), Decimal("-Infinity"), Decimal("0.5"))


def test_gnra_float_rejeitado():
    """Float perde precisão antes de chegar ao motor."""
    with pytest.raises(ValueError, match="float"):
        calcular_gnra_mwh(450.0, Decimal("400"), Decimal("0.5"))


def test_gnra_none_em_referencia_retorna_none():
    assert calcular_gnra_mwh(None, Decimal("400"), Decimal("0.5")) is None


def test_gnra_none_em_geracao_retorna_none():
    assert calcular_gnra_mwh(Decimal("450"), None, Decimal("0.5")) is None


def test_gnra_duracao_ausente_rejeitada():
    with pytest.raises(ValueError, match="duracao_horas"):
        calcular_gnra_mwh(Decimal("450"), Decimal("400"), None)


def test_gnra_duracao_zero_rejeitada():
    with pytest.raises(ValueError, match="positiva"):
        calcular_gnra_mwh(Decimal("450"), Decimal("400"), Decimal("0"))


def test_gnra_duracao_negativa_rejeitada():
    with pytest.raises(ValueError, match="positiva"):
        calcular_gnra_mwh(Decimal("450"), Decimal("400"), Decimal("-0.5"))


def test_gnra_duracao_nan_rejeitada():
    with pytest.raises(ValueError, match="finito"):
        calcular_gnra_mwh(Decimal("450"), Decimal("400"), Decimal("NaN"))


def test_gnra_precisao_decimal_preservada():
    resultado = calcular_gnra_mwh(
        Decimal("450.123456"), Decimal("400.000001"), Decimal("0.5")
    )
    assert resultado == Decimal("25.0617275")


def test_gnra_nao_e_autoritativa():
    """Documenta: a função é diagnóstico, não substitui o valor da fonte."""
    from datetime import UTC, datetime, timedelta

    from app.domain.enums import EnergyUnit
    from app.domain.models import RegistroEvento

    inicio = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)
    fim = inicio + timedelta(minutes=30)
    calculada = calcular_gnra_mwh(Decimal("450"), Decimal("400"), Decimal("0.5"))
    evento = RegistroEvento(
        "E1", "F1", "U1", inicio, fim, Decimal("25"), EnergyUnit.MWH, "CNF",
        DataOrigin.REAL,
        gnra_fonte_mwh=Decimal("24.00"),   # valor publicado pela ONS
        gnra_calculada_mwh=calculada,      # reconstrução
    )
    assert evento.gnra_fonte_mwh == Decimal("24.00")
    assert evento.gnra_calculada_mwh == Decimal("25.0")
    assert evento.gnra_divergente is True
