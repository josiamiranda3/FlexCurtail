"""Testes dos modelos de domínio.

Os 6 testes originais são preservados. `test_preco_negativo` é INVERTIDO conforme
a correção C1: preço negativo passa a ser aceito, e o que se rejeita é valor
não finito (NaN / Infinity).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.enums import (
    AssociationVerdict,
    CalculationStatus,
    Confidence,
    CurrencyUnit,
    DataOrigin,
    EnergyUnit,
    EvidenceResult,
    EvidenceType,
    PriceKind,
    RestrictionReason,
    SubsistemaCodigo,
    ValidationSeverity,
)
from app.domain.models import (
    ArtefatoBruto,
    AssociacaoEventoPreco,
    DiagnosticoValidacao,
    EvidenciaAssociacao,
    ExecucaoCalculo,
    FonteBase,
    IntervaloTemporal,
    ObservacaoPreco,
    PremissaCenario,
    RegistroEvento,
    Usuario,
)

UTC = UTC


def dt(h: int, m: int = 0) -> datetime:
    return datetime(2025, 9, 1, h, m, tzinfo=UTC)


def fonte() -> FonteBase:
    return FonteBase("F1", "ONS", "https://dados.ons.org.br", "1", dt(0), DataOrigin.REAL)


# --------------------------------------------------------------- preservados


def test_intervalo():
    i = IntervaloTemporal(dt(1), dt(2))
    assert i.duracao == timedelta(hours=1)
    assert i.duracao_horas == Decimal("1.0")


def test_evento_real():
    e = RegistroEvento(
        "E1", "F1", "U1", dt(1), dt(2), Decimal("10"), "MWh", "ENERGETICA", DataOrigin.REAL
    )
    assert e.origem == DataOrigin.REAL


def test_evento_negativo():
    with pytest.raises(ValueError):
        RegistroEvento(
            "E1", "F1", "U1", dt(1), dt(2), Decimal("-1"), "MWh", None, DataOrigin.REAL
        )


def test_preco_negativo():
    """CORREÇÃO C1 — INVERSÃO DELIBERADA do teste original.

    A fundação esperava ValueError para preço negativo. Verificado contra dados
    reais: 271 de 69.696 intervalos de CMO em 2025 são negativos (mín. -39,24).
    Preço negativo é valor válido e deve ser aceito.
    """
    preco = ObservacaoPreco(
        "O1", "F1", "SE", dt(1), dt(2), Decimal("-39.24"), "BRL/MWh", DataOrigin.REAL
    )
    assert preco.preco == Decimal("-39.24")

    # o que deve ser rejeitado é valor não finito
    with pytest.raises(ValueError):
        ObservacaoPreco(
            "O2", "F1", "SE", dt(1), dt(2), Decimal("NaN"), "BRL/MWh", DataOrigin.REAL
        )


def test_premissa_invalida():
    with pytest.raises(ValueError):
        PremissaCenario("P1", "cenario", Decimal("101"), DataOrigin.REAL)


def test_associacao():
    RegistroEvento("E1", "F1", "U1", dt(1), dt(2), Decimal("10"), "MWh", None, DataOrigin.REAL)
    ObservacaoPreco(
        "O1", "F1", "SE", dt(1), dt(2), Decimal("100"), "BRL/MWh", DataOrigin.REAL
    )
    a = AssociacaoEventoPreco("A1", "E1", "O1", "intervalo_exato", DataOrigin.REAL)
    assert a.evento_id == "E1"


# ------------------------------------------------------- invariante de preço


@pytest.mark.parametrize("preco", ["-39.24", "-0.01", "0", "0.00", "194.82", "2151.70"])
def test_preco_aceita_qualquer_valor_finito(preco):
    o = ObservacaoPreco(
        "O1", "F1", "NE", dt(1), dt(2), Decimal(preco), "BRL/MWh", DataOrigin.REAL
    )
    assert o.preco == Decimal(preco)


@pytest.mark.parametrize("valor", ["NaN", "Infinity", "-Infinity"])
def test_preco_rejeita_nao_finito(valor):
    with pytest.raises(ValueError):
        ObservacaoPreco(
            "O1", "F1", "NE", dt(1), dt(2), Decimal(valor), "BRL/MWh", DataOrigin.REAL
        )


def test_preco_nulo_e_permitido():
    o = ObservacaoPreco(
        "O1", "F1", "NE", dt(1), dt(2), None, "BRL/MWh", DataOrigin.REAL
    )
    assert o.preco is None


def test_preco_zero_aceito():
    o = ObservacaoPreco(
        "O1", "F1", "NE", dt(1), dt(2), Decimal("0"), "BRL/MWh", DataOrigin.REAL
    )
    assert o.preco == Decimal("0")


# --------------------------------------------------------------- subsistema


def test_subsistema_por_codigo():
    """A chave é o código, não o nome: 'Sudeste/Centro-Oeste' vs 'SUDESTE'."""
    e = RegistroEvento(
        "E1",
        "F1",
        "U1",
        dt(1),
        dt(2),
        Decimal("10"),
        "MWh",
        "CNF",
        DataOrigin.REAL,
        subsistema_codigo=SubsistemaCodigo.SE,
        subsistema_nome="Sudeste/Centro-Oeste",
    )
    o = ObservacaoPreco(
        "O1",
        "F1",
        "SE",
        dt(1),
        dt(2),
        Decimal("100"),
        "BRL/MWh",
        DataOrigin.REAL,
        subsistema_codigo=SubsistemaCodigo.SE,
        valor_bruto="SUDESTE",
    )
    assert e.subsistema_codigo == o.subsistema_codigo
    assert e.subsistema_nome != "SUDESTE"  # nomes divergem; códigos coincidem


def test_tipo_preco_distingue_cmo_de_pld():
    cmo = ObservacaoPreco(
        "O1", "F1", "NE", dt(1), dt(2), Decimal("100"), "BRL/MWh",
        DataOrigin.REAL, tipo_preco=PriceKind.CMO,
    )
    pld = ObservacaoPreco(
        "O2", "F1", "NE", dt(1), dt(2), Decimal("100"), "BRL/MWh",
        DataOrigin.REAL, tipo_preco=PriceKind.PLD,
    )
    assert cmo.tipo_preco is not pld.tipo_preco


# ------------------------------------------------------- duração explícita


def test_evento_duracao_horas_explicita():
    e = RegistroEvento(
        "E1", "F1", "U1", dt(1, 0), dt(1, 30), Decimal("10"), "MWh", None, DataOrigin.REAL
    )
    assert e.duracao_horas == Decimal("0.5")


def test_evento_rejeita_intervalo_invertido():
    with pytest.raises(ValueError):
        RegistroEvento(
            "E1", "F1", "U1", dt(2), dt(1), Decimal("10"), "MWh", None, DataOrigin.REAL
        )


def test_dominio_rejeita_datetime_ingenuo():
    with pytest.raises(ValueError):
        RegistroEvento(
            "E1", "F1", "U1",
            datetime(2025, 9, 1, 1), datetime(2025, 9, 1, 2),
            Decimal("10"), "MWh", None, DataOrigin.REAL,
        )


# -------------------------------------------------------------- GNRA dupla


def test_gnra_fonte_e_calculada_coexistem():
    e = RegistroEvento(
        "E1", "F1", "U1", dt(1), dt(2), Decimal("25"), "MWh", "CNF", DataOrigin.REAL,
        gnra_fonte_mwh=Decimal("25.0"),
        gnra_calculada_mwh=Decimal("25.0"),
    )
    assert e.gnra_fonte_mwh == Decimal("25.0")
    assert e.gnra_calculada_mwh == Decimal("25.0")


def test_gnra_divergente_nao_descarta_dado():
    e = RegistroEvento(
        "E1", "F1", "U1", dt(1), dt(2), Decimal("25"), "MWh", "CNF", DataOrigin.REAL,
        gnra_fonte_mwh=Decimal("25.0"),
        gnra_calculada_mwh=Decimal("24.0"),
    )
    # ambas preservadas; a divergência é sinalizada, não apagada
    assert e.gnra_fonte_mwh == Decimal("25.0")
    assert e.gnra_calculada_mwh == Decimal("24.0")


def test_gnra_negativa_rejeitada():
    with pytest.raises(ValueError):
        RegistroEvento(
            "E1", "F1", "U1", dt(1), dt(2), Decimal("25"), "MWh", None, DataOrigin.REAL,
            gnra_fonte_mwh=Decimal("-1"),
        )


# ------------------------------------------------------------------ evidencias


def test_evidencia_bloqueia_associacao():
    ev = EvidenciaAssociacao(
        tipo=EvidenceType.PERIOD,
        resultado=EvidenceResult.FAIL,
        obrigatoria=True,
        mensagem="intervalo divergente",
    )
    assert ev.bloqueia_associacao is True


def test_associacao_associated_exige_evidencias_pass():
    evidencias = tuple(
        EvidenciaAssociacao(
            tipo=tipo,
            resultado=EvidenceResult.PASS,
            obrigatoria=True,
            mensagem="ok",
            ordem=i,
        )
        for i, tipo in enumerate(EvidenceType)
    )
    a = AssociacaoEventoPreco(
        "A1", "E1", "O1", "R1-R5", DataOrigin.REAL,
        veredito=AssociationVerdict.ASSOCIATED,
        confianca=Confidence.HIGH,
        evidencias=evidencias,
    )
    assert a.veredito is AssociationVerdict.ASSOCIATED


def test_associacao_associated_com_fail_e_rejeitada():
    evidencias = (
        EvidenciaAssociacao(
            tipo=EvidenceType.PERIOD,
            resultado=EvidenceResult.FAIL,
            obrigatoria=True,
            mensagem="divergente",
        ),
    )
    with pytest.raises(ValueError):
        AssociacaoEventoPreco(
            "A1", "E1", "O1", "R1-R5", DataOrigin.REAL,
            veredito=AssociationVerdict.ASSOCIATED,
            confianca=Confidence.HIGH,
            evidencias=evidencias,
        )


def test_associacao_associated_sem_evidencias_e_rejeitada():
    with pytest.raises(ValueError):
        AssociacaoEventoPreco(
            "A1", "E1", "O1", "R1-R5", DataOrigin.REAL,
            veredito=AssociationVerdict.ASSOCIATED,
        )


# ------------------------------------------------------------------- cenario


def test_cenario_percentual_e_premissa():
    p = PremissaCenario("P1", "Cenario 25", Decimal("25"), DataOrigin.REAL)
    assert p.percentual_e_premissa is True


def test_cenario_limites_do_percentual():
    for valido in ("0", "100", "33.3333"):
        assert PremissaCenario("P", "n", Decimal(valido), DataOrigin.REAL)
    for invalido in ("-0.01", "100.01"):
        with pytest.raises(ValueError):
            PremissaCenario("P", "n", Decimal(invalido), DataOrigin.REAL)


def test_cenario_snapshot_imutavel_registrado():
    p = PremissaCenario(
        "P1", "Cenario", Decimal("25"), DataOrigin.REAL,
        associacao_id="A1",
        snapshot_energia_mwh=Decimal("43.2"),
        snapshot_preco_brl_mwh=Decimal("194.82"),
        snapshot_valor_referencia=Decimal("8416.22"),
        snapshot_em=dt(0),
    )
    assert p.snapshot_valor_referencia == Decimal("8416.22")


# ----------------------------------------------------------------- execucao


def test_execucao_calculated_exige_valor():
    with pytest.raises(ValueError):
        ExecucaoCalculo(
            "X1", "E1", None, None, CalculationStatus.CALCULATED, None, None,
            CurrencyUnit.BRL, DataOrigin.REAL, {}, "2026.1", dt(3),
        )


def test_execucao_insuficiente_nao_pode_ter_valor():
    with pytest.raises(ValueError):
        ExecucaoCalculo(
            "X1", "E1", None, None, CalculationStatus.INSUFFICIENT_DATA,
            Decimal("10"), None, CurrencyUnit.BRL, DataOrigin.REAL, {}, "2026.1", dt(3),
        )


def test_execucao_valida():
    x = ExecucaoCalculo(
        "X1", "E1", "A1", "P1", CalculationStatus.CALCULATED,
        Decimal("1000.00"), None, CurrencyUnit.BRL, DataOrigin.REAL,
        {"energia": "10"}, "2026.1", dt(3),
    )
    assert x.status is CalculationStatus.CALCULATED


# -------------------------------------------------------------- novas entidades


def test_artefato_valida_hash():
    with pytest.raises(ValueError):
        ArtefatoBruto("A1", "I1", "x.csv", "https://x", 10, "abc", dt(0), "key")
    ok = ArtefatoBruto("A1", "I1", "x.csv", "https://x", 10, "a" * 64, dt(0), "key")
    assert len(ok.hash_sha256) == 64


def test_diagnostico_exige_codigo():
    with pytest.raises(ValueError):
        DiagnosticoValidacao(
            "D1", "I1", "EVENT", "", ValidationSeverity.ERROR, "msg"
        )


def test_usuario_rejeita_papel_invalido():
    with pytest.raises(ValueError):
        Usuario("U1", "a@b.com", "Nome", "hash", "SUPERUSER")  # type: ignore[arg-type]


def test_motivo_restricao_tem_unknown():
    assert RestrictionReason.UNKNOWN.value == "UNKNOWN"
    assert RegistroEvento(
        "E1", "F1", "U1", dt(1), dt(2), Decimal("10"), EnergyUnit.MWH, None, DataOrigin.REAL
    ).razao_restricao is RestrictionReason.UNKNOWN
