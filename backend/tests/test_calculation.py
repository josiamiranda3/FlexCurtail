"""Testes do motor de cálculo.

Os 8 testes originais da fundação são preservados (com os nomes originais) e
ampliados com os casos normativos da especificação §18.3.

Alteração deliberada em relação à fundação: `test_valores_negativos` passa a
distinguir energia (proibida) de preço (permitido), conforme correção C1.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.domain.calculation import (
    QUANTUM,
    RULES_VERSION,
    LeituraPotencia,
    calcular_duracao_horas,
    calcular_energia_mwh,
    calcular_gnra_mwh,
    calcular_valor_alocado,
    calcular_valor_referencia,
    hash_memoria,
    memoria_de_serie,
    resultado_insuficiente,
)
from app.domain.enums import CalculationStatus, DataOrigin

UTC = UTC


def dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2025, 9, 1, hour, minute, tzinfo=UTC)


def ref(energia="10.5", preco="120.25"):
    return calcular_valor_referencia(
        Decimal(energia),
        Decimal(preco),
        origem=DataOrigin.REAL,
        fonte_evento="ONS",
        versao_fonte_evento="1",
        fonte_preco="ONS",
        versao_fonte_preco="1",
        evento_id="E1",
    )


# --------------------------------------------------------------- preservados


def test_valor_referencia():
    r = calcular_valor_referencia(
        Decimal("10.5"),
        Decimal("120.25"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS",
        versao_fonte_evento="1",
        fonte_preco="CCEE",
        versao_fonte_preco="1",
        evento_id="E1",
    )
    assert r.valor_referencia == Decimal("1262.63")


def test_valor_alocado():
    r = calcular_valor_referencia(
        Decimal("10"),
        Decimal("100"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS",
        versao_fonte_evento="1",
        fonte_preco="CCEE",
        versao_fonte_preco="1",
        evento_id="E1",
    )
    a = calcular_valor_alocado(r, Decimal("25"), premissa_id="P1", origem=DataOrigin.REAL)
    assert a.valor_alocado == Decimal("250.00")


def test_precisao_e_arredondamento():
    r = calcular_valor_referencia(
        Decimal("0.333"),
        Decimal("3.333"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS",
        versao_fonte_evento="1",
        fonte_preco="CCEE",
        versao_fonte_preco="1",
        evento_id="E1",
    )
    assert r.valor_referencia == Decimal("1.11")


def test_percentual_invalido():
    r = ref()
    with pytest.raises(ValueError):
        calcular_valor_alocado(r, Decimal("101"), premissa_id="P1", origem=DataOrigin.REAL)


def test_dados_ausentes():
    with pytest.raises(ValueError):
        calcular_valor_referencia(
            None,
            Decimal("100"),
            origem=DataOrigin.REAL,
            fonte_evento="ONS",
            versao_fonte_evento="1",
            fonte_preco="CCEE",
            versao_fonte_preco="1",
            evento_id="E1",
        )


def test_valores_negativos():
    """CORREÇÃO C1 — a fundação rejeitava preço negativo; o domínio o aceita.

    Energia negativa continua sendo erro. Preço negativo é valor válido de CMO.
    """
    # energia negativa: continua inválida
    with pytest.raises(ValueError):
        ref(energia="-1", preco="100")

    # preço negativo: ACEITO (antes levantava ValueError — teste invertido)
    resultado = ref(energia="10", preco="-39.24")
    assert resultado.valor_referencia == Decimal("-392.40")
    assert resultado.status is CalculationStatus.CALCULATED


def test_reprodutibilidade():
    a = ref()
    b = ref()
    assert a == b
    assert a.hash_memoria == b.hash_memoria


def test_insuficiente():
    r = resultado_insuficiente("E1", "energia ausente", origem=DataOrigin.REAL)
    assert r.status.value == "INSUFFICIENT_DATA"
    assert r.valor_referencia is None


# ------------------------------------------------------- normalizados novos


def test_preco_negativo_produz_valor_negativo_com_limitacao():
    r = ref(energia="100", preco="-39.24")
    assert r.valor_referencia == Decimal("-3924.00")
    assert any("negativo" in lim for lim in r.memoria["limitacoes"])


def test_preco_zero_e_aceito():
    r = ref(energia="10", preco="0")
    assert r.valor_referencia == Decimal("0.00")
    assert r.status is CalculationStatus.CALCULATED


def test_energia_zero_e_aceita_e_produz_zero():
    r = ref(energia="0", preco="194.82")
    assert r.valor_referencia == Decimal("0.00")


@pytest.mark.parametrize("valor", ["NaN", "Infinity", "-Infinity"])
def test_valores_nao_finitos_rejeitados(valor):
    with pytest.raises(ValueError):
        ref(energia=valor)
    with pytest.raises(ValueError):
        ref(preco=valor)


def test_float_e_rejeitado_no_dominio():
    """Float perde precisão antes de chegar ao motor; falhar alto é correto."""
    with pytest.raises(ValueError):
        calcular_valor_referencia(
            10.0,
            Decimal("100"),
            origem=DataOrigin.REAL,
            fonte_evento="ONS",
            versao_fonte_evento="1",
            fonte_preco="ONS",
            versao_fonte_preco="1",
            evento_id="E1",
        )


def test_quantum_e_round_half_up():
    # 0.005 exato -> HALF_UP -> 0.01 ; float daria 0.005000000000000001
    r = calcular_valor_referencia(
        Decimal("1"),
        Decimal("0.005"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS",
        versao_fonte_evento="1",
        fonte_preco="ONS",
        versao_fonte_preco="1",
        evento_id="E1",
    )
    assert r.valor_referencia == Decimal("0.01")


def test_arredondamento_negativo_documentado():
    """HALF_UP é simétrico: -0.005 -> -0.01. Comportamento explícito, não acidental."""
    r = ref(energia="1", preco="-0.005")
    assert r.valor_referencia == Decimal("-0.01")


def test_quantum_declarado():
    assert Decimal("0.01") == QUANTUM


def test_versao_de_regras_gravada():
    r = ref()
    assert r.memoria["versao_regras"] == RULES_VERSION


def test_valor_alocado_sem_referencia_falha():
    r = resultado_insuficiente("E1", "sem dados", origem=DataOrigin.REAL)
    with pytest.raises(ValueError):
        calcular_valor_alocado(r, Decimal("25"), premissa_id="P1", origem=DataOrigin.REAL)


def test_percentual_zero_e_cem_sao_validos():
    r = ref()
    zero = calcular_valor_alocado(r, Decimal("0"), premissa_id="P1", origem=DataOrigin.REAL)
    cem = calcular_valor_alocado(r, Decimal("100"), premissa_id="P1", origem=DataOrigin.REAL)
    assert zero.valor_alocado == Decimal("0.00")
    assert cem.valor_alocado == r.valor_referencia


def test_limites_do_percentual():
    r = ref()
    for invalido in ("-0.01", "100.01"):
        with pytest.raises(ValueError):
            calcular_valor_alocado(
                r, Decimal(invalido), premissa_id="P1", origem=DataOrigin.REAL
            )


# ------------------------------------------------------------ duração e energia


def test_duracao_semi_horaria():
    assert calcular_duracao_horas(dt(1, 30), dt(2, 0)) == Decimal("0.5")


def test_duracao_horaria():
    assert calcular_duracao_horas(dt(1), dt(2)) == Decimal("1.0")


def test_duracao_de_quinze_minutos_nao_e_presumida():
    """A duração vem do intervalo real, nunca de uma constante de 30 minutos."""
    inicio = datetime(2025, 9, 1, 1, 0, tzinfo=UTC)
    fim = datetime(2025, 9, 1, 1, 15, tzinfo=UTC)
    assert calcular_duracao_horas(inicio, fim) == Decimal("0.25")


def test_duracao_rejeita_intervalo_invertido():
    with pytest.raises(ValueError):
        calcular_duracao_horas(dt(2), dt(1))


def test_duracao_rejeita_data_ingenuа():
    with pytest.raises(ValueError):
        calcular_duracao_horas(datetime(2025, 9, 1, 1), dt(2))


def test_energia_por_intervalo():
    """100 MWmed durante duas meias-horas = 100 MWh (não 100 × 0,5 × 2 cego)."""
    leituras = [
        LeituraPotencia(Decimal("100"), dt(1, 0), dt(1, 30)),
        LeituraPotencia(Decimal("100"), dt(1, 30), dt(2, 0)),
    ]
    assert calcular_energia_mwh(leituras) == Decimal("100.0")


def test_energia_com_potencia_variavel():
    leituras = [
        LeituraPotencia(Decimal("100"), dt(1, 0), dt(1, 30)),  # 50
        LeituraPotencia(Decimal("200"), dt(1, 30), dt(2, 0)),  # 100
    ]
    assert calcular_energia_mwh(leituras) == Decimal("150.0")


def test_energia_serie_vazia_e_zero():
    assert calcular_energia_mwh([]) == Decimal("0")


def test_energia_rejeita_potencia_negativa():
    with pytest.raises(ValueError):
        LeituraPotencia(Decimal("-1"), dt(1), dt(2))


def test_memoria_de_serie_documenta_intervalos():
    leituras = [
        LeituraPotencia(Decimal("100"), dt(1, 0), dt(1, 30)),
        LeituraPotencia(Decimal("200"), dt(1, 30), dt(2, 0)),
    ]
    energia = calcular_energia_mwh(leituras)
    memoria = memoria_de_serie(leituras, energia, "E1")
    assert memoria["quantidade_intervalos"] == 2
    assert memoria["energia_total_mwh"] == "150.0"
    assert len(memoria["intervalos"]) == 2


# ------------------------------------------------------------------- GNRA


def test_gnra_calculada():
    """GNRA = max(referência − geração, 0) × duração."""
    valor = calcular_gnra_mwh(Decimal("450"), Decimal("400"), Decimal("0.5"))
    assert valor == Decimal("25.0")


def test_gnra_calculada_nunca_e_negativa():
    valor = calcular_gnra_mwh(Decimal("400"), Decimal("450"), Decimal("0.5"))
    assert valor == Decimal("0")


def test_gnra_ausente_quando_falta_entrada():
    assert calcular_gnra_mwh(None, Decimal("400"), Decimal("0.5")) is None
    assert calcular_gnra_mwh(Decimal("450"), None, Decimal("0.5")) is None


def test_gnra_rejeita_duracao_invalida():
    with pytest.raises(ValueError):
        calcular_gnra_mwh(Decimal("450"), Decimal("400"), Decimal("0"))


# -------------------------------------------------------------- determinismo


def test_hash_de_memoria_e_estavel_entre_chamadas():
    r1 = ref()
    r2 = ref()
    assert hash_memoria(r1.memoria) == hash_memoria(r2.memoria)


def test_hash_muda_quando_entrada_muda():
    a = ref(energia="10.5")
    b = ref(energia="10.6")
    assert a.hash_memoria != b.hash_memoria


def test_cem_execucoes_produzem_o_mesmo_hash():
    hashes = {ref().hash_memoria for _ in range(100)}
    assert len(hashes) == 1
