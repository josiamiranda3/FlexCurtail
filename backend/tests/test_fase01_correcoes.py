"""Testes dos itens 1.2, 1.4, 1.5 e 1.6 da Fase 0.1.

- 1.2 associação sem observação de preço (domínio + persistência)
- 1.4 evidências corretas quando não há candidato
- 1.5 divergência GNRA formal (sem atributo dinâmico)
- 1.6 proteção da memória e dos snapshots contra mutação
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.domain.audit import construir_cadeia
from app.domain.calculation import (
    calcular_valor_alocado,
    calcular_valor_referencia,
    hash_memoria,
    resultado_insuficiente,
)
from app.domain.enums import (
    AssociationVerdict,
    CalculationStatus,
    CurrencyUnit,
    DataOrigin,
    EvidenceResult,
    EvidenceType,
    SubsistemaCodigo,
    ValidationSeverity,
)
from app.domain.models import (
    AssociacaoEventoPreco,
    DiagnosticoValidacao,
    EvidenciaAssociacao,
    ExecucaoCalculo,
    FonteBase,
)
from app.domain.reconciliation import reconciliar_evento
from app.persistence.repository import InMemoryRepository


def dt(h: int, m: int = 0) -> datetime:
    return datetime(2025, 9, 1, h, m, tzinfo=UTC)


# =========================================================== 1.2


def test_associacao_aceita_observacao_none(evento_factory):
    a = AssociacaoEventoPreco(
        associacao_id="A1",
        evento_id="E1",
        observacao_id=None,
        regra="R1-R5",
        origem=DataOrigin.REAL,
        veredito=AssociationVerdict.NO_MATCH,
        justificativa="sem correspondência",
    )
    assert a.observacao_id is None


def test_associacao_recusa_string_vazia(evento_factory):
    with pytest.raises(ValueError, match="None ou um identificador nao vazio"):
        AssociacaoEventoPreco(
            associacao_id="A1",
            evento_id="E1",
            observacao_id="",
            regra="R1-R5",
            origem=DataOrigin.REAL,
            veredito=AssociationVerdict.NO_MATCH,
        )


def test_associated_exige_observacao(evento_factory, preco_factory):
    evidencias = tuple(
        EvidenciaAssociacao(
            tipo=tipo, resultado=EvidenceResult.PASS, obrigatoria=True,
            mensagem="ok", ordem=i,
        )
        for i, tipo in enumerate(EvidenceType)
    )
    with pytest.raises(ValueError, match="ASSOCIATED exige observacao"):
        AssociacaoEventoPreco(
            associacao_id="A1",
            evento_id="E1",
            observacao_id=None,
            regra="R1-R5",
            origem=DataOrigin.REAL,
            veredito=AssociationVerdict.ASSOCIATED,
            evidencias=evidencias,
        )


@pytest.mark.parametrize(
    "veredito",
    [
        AssociationVerdict.NO_MATCH,
        AssociationVerdict.INSUFFICIENT_INFORMATION,
        AssociationVerdict.SYNTHETIC,
    ],
)
def test_para_entidade_transmite_none_quando_sem_preco(evento_factory, veredito):
    evento = evento_factory()
    resultado = reconciliar_evento(evento, [])
    assert resultado.observacao is None

    entidade = resultado.para_entidade(evento=evento, associacao_id="REC-1")
    # para_entidade usa o resultado real; força o veredito para cobrir os 3 casos
    entidade_forcada = AssociacaoEventoPreco(
        associacao_id="REC-1",
        evento_id=evento.evento_id,
        observacao_id=(None if resultado.observacao is None else "X"),
        regra="R1-R5",
        origem=evento.origem,
        veredito=veredito,
        justificativa="teste",
    )
    assert entidade.observacao_id is None
    assert entidade_forcada.observacao_id is None


def test_para_entidade_nunca_usa_string_vazia(evento_factory):
    evento = evento_factory()
    resultado = reconciliar_evento(evento, [])
    entidade = resultado.para_entidade(evento=evento, associacao_id="REC-1")
    assert entidade.observacao_id is None
    assert entidade.observacao_id != ""


def test_para_entidade_associated_transmite_observacao(evento_factory, preco_factory):
    evento = evento_factory()
    preco = preco_factory()
    resultado = reconciliar_evento(evento, [preco])
    entidade = resultado.para_entidade(evento=evento, associacao_id="REC-1")
    assert entidade.observacao_id == preco.observacao_id


# --- persistência


def test_repositorio_persiste_no_match_sem_preco(evento_factory):
    r = InMemoryRepository()
    r.salvar_fonte(_fonte())
    r.salvar_evento(evento_factory())
    resultado = reconciliar_evento(evento_factory(), [])
    entidade = resultado.para_entidade(evento=evento_factory(), associacao_id="REC-1")
    r.salvar_associacao(entidade)
    assert r.associacoes["REC-1"].observacao_id is None


def test_repositorio_persiste_insufficient_sem_preco(evento_factory):
    r = InMemoryRepository()
    r.salvar_fonte(_fonte())
    evento = evento_factory(energia_restringida=None)
    r.salvar_evento(evento)
    resultado = reconciliar_evento(evento, [])
    entidade = resultado.para_entidade(evento=evento, associacao_id="REC-2")
    r.salvar_associacao(entidade)
    assert r.associacoes["REC-2"].observacao_id is None
    assert r.associacoes["REC-2"].veredito is AssociationVerdict.INSUFFICIENT_INFORMATION


def test_repositorio_persiste_synthetic_sem_preco(evento_factory):
    r = InMemoryRepository()
    r.salvar_fonte(_fonte())
    evento = evento_factory(origem=DataOrigin.SYNTHETIC)
    r.salvar_evento(evento)
    resultado = reconciliar_evento(evento, [])
    entidade = resultado.para_entidade(evento=evento, associacao_id="REC-3")
    r.salvar_associacao(entidade)
    assert r.associacoes["REC-3"].observacao_id is None
    assert r.associacoes["REC-3"].veredito is AssociationVerdict.SYNTHETIC


def test_repositorio_persiste_associated_com_preco(evento_factory, preco_factory):
    r = InMemoryRepository()
    r.salvar_fonte(_fonte())
    evento = evento_factory()
    preco = preco_factory()
    r.salvar_evento(evento)
    r.salvar_preco(preco)
    resultado = reconciliar_evento(evento, [preco])
    entidade = resultado.para_entidade(evento=evento, associacao_id="REC-4")
    r.salvar_associacao(entidade)
    assert r.associacoes["REC-4"].observacao_id == preco.observacao_id


def test_repositorio_rejeita_observacao_inexistente(evento_factory):
    r = InMemoryRepository()
    r.salvar_fonte(_fonte())
    r.salvar_evento(evento_factory())
    with pytest.raises(ValueError, match="evento ou preco inexistente"):
        r.salvar_associacao(
            AssociacaoEventoPreco(
                "A1", "E1", "O_INEXISTENTE", "R1-R5", DataOrigin.REAL,
                veredito=AssociationVerdict.INCOMPATIBLE,
            )
        )


def _fonte(fonte_id: str = "ONS"):
    """Fonte coerente com a fixture `fonte_ons` (fonte_id='ONS')."""
    return FonteBase(
        fonte_id, "ONS Dados Abertos", "https://dados.ons.org.br", "2026.1",
        dt(0), DataOrigin.REAL, tipo="CKAN",
    )


# =========================================================== 1.4


def test_subsistema_presente_e_energia_ausente(evento_factory):
    """IDENTIFIER deve PASSAR; DATA deve FALHAR por energia."""
    evento = evento_factory(energia_restringida=None, subsistema_codigo=SubsistemaCodigo.NE)
    resultado = reconciliar_evento(evento, [])

    assert resultado.veredito is AssociationVerdict.INSUFFICIENT_INFORMATION
    ident = _ev(resultado, EvidenceType.IDENTIFIER)
    data = _ev(resultado, EvidenceType.DATA)
    assert ident is not None and ident.resultado is EvidenceResult.PASS
    assert data is not None and data.resultado is EvidenceResult.FAIL
    assert "Energia restringida ausente" in data.mensagem
    assert "Subsistema ausente" not in ident.mensagem


def test_subsistema_ausente_e_energia_presente(evento_factory):
    """IDENTIFIER deve FALHAR por subsistema; DATA deve PASSAR."""
    evento = evento_factory(subsistema_codigo=None, energia_restringida=Decimal("10"))
    resultado = reconciliar_evento(evento, [])

    ident = _ev(resultado, EvidenceType.IDENTIFIER)
    data = _ev(resultado, EvidenceType.DATA)
    assert ident is not None and ident.resultado is EvidenceResult.FAIL
    assert "Subsistema ausente" in ident.mensagem
    assert data is not None and data.resultado is EvidenceResult.PASS


def test_ambos_ausentes(evento_factory):
    evento = evento_factory(subsistema_codigo=None, energia_restringida=None)
    resultado = reconciliar_evento(evento, [])

    assert resultado.veredito is AssociationVerdict.INSUFFICIENT_INFORMATION
    ident = _ev(resultado, EvidenceType.IDENTIFIER)
    data = _ev(resultado, EvidenceType.DATA)
    assert ident is not None and ident.resultado is EvidenceResult.FAIL
    assert data is not None and data.resultado is EvidenceResult.FAIL


def test_preco_ausente_com_candidato(evento_factory, preco_factory):
    """Candidato existe mas o preço é nulo: DATA falha por preço."""
    resultado = reconciliar_evento(evento_factory(), [preco_factory(preco=None)])

    assert resultado.veredito is AssociationVerdict.INSUFFICIENT_INFORMATION
    data = _ev(resultado, EvidenceType.DATA)
    assert data is not None and data.resultado is EvidenceResult.FAIL
    assert "preço ausente" in data.mensagem


def test_dados_completos_sem_candidato(evento_factory):
    """Tudo presente e nenhum candidato: NO_MATCH, não INSUFFICIENT."""
    resultado = reconciliar_evento(evento_factory(), [])
    assert resultado.veredito is AssociationVerdict.NO_MATCH
    assert resultado.evidencias == ()


def test_nao_emite_mensagem_falsa_de_subsistema(evento_factory):
    """Regressão: subsistema presente nunca produz 'Subsistema ausente'."""
    evento = evento_factory(energia_restringida=None)
    resultado = reconciliar_evento(evento, [])
    for ev in resultado.evidencias:
        assert "Subsistema ausente" not in ev.mensagem
    assert "Subsistema presente" in _ev(resultado, EvidenceType.IDENTIFIER).mensagem


def _ev(resultado, tipo):
    for e in resultado.evidencias:
        if e.tipo is tipo:
            return e
    return None


# =========================================================== 1.5


def test_gnra_divergencia_e_propriedade_derivada(evento_factory):
    evento = evento_factory(
        gnra_fonte_mwh=Decimal("25.00"),
        gnra_calculada_mwh=Decimal("24.00"),
    )
    assert evento.gnra_divergente is True
    assert evento.divergencia_gnra_mwh == Decimal("1.00")


def test_gnra_sem_divergencia(evento_factory):
    evento = evento_factory(
        gnra_fonte_mwh=Decimal("25.00"),
        gnra_calculada_mwh=Decimal("25.00"),
    )
    assert evento.gnra_divergente is False
    assert evento.divergencia_gnra_mwh == Decimal("0.00")


def test_gnra_dentro_da_tolerancia(evento_factory):
    evento = evento_factory(
        gnra_fonte_mwh=Decimal("25.000"),
        gnra_calculada_mwh=Decimal("25.005"),
    )
    assert evento.gnra_divergente is False


def test_gnra_divergente_nao_cria_atributo_dinamico(evento_factory):
    """`gnra_divergente` é property: não vai para __dict__ nem é setável."""
    evento = evento_factory(
        gnra_fonte_mwh=Decimal("25.00"),
        gnra_calculada_mwh=Decimal("24.00"),
    )
    assert "gnra_divergente" not in evento.__dict__
    with pytest.raises((AttributeError, TypeError)):
        evento.gnra_divergente = False  # type: ignore[misc]


def test_gnra_preserva_ambos_os_valores(evento_factory):
    evento = evento_factory(
        gnra_fonte_mwh=Decimal("25.00"),
        gnra_calculada_mwh=Decimal("24.00"),
    )
    assert evento.gnra_fonte_mwh == Decimal("25.00")
    assert evento.gnra_calculada_mwh == Decimal("24.00")


def test_diagnostico_gnr_divergente_pode_ser_produzido(evento_factory):
    """A camada de validação consegue materializar o diagnóstico."""
    evento = evento_factory(
        gnra_fonte_mwh=Decimal("25.00"),
        gnra_calculada_mwh=Decimal("24.00"),
    )
    assert evento.gnra_divergente is True

    diagnostico = DiagnosticoValidacao(
        diagnostico_id="D1",
        ingestion_id="I1",
        entidade="EVENT",
        codigo="GNR_DIVERGENTE",
        severidade=ValidationSeverity.WARNING,
        mensagem=(
            f"GNRA da fonte ({evento.gnra_fonte_mwh}) difere da reconstruída "
            f"({evento.gnra_calculada_mwh}) em {evento.divergencia_gnra_mwh} MWh"
        ),
        campo="gnra_fonte_mwh",
    )
    assert diagnostico.codigo == "GNR_DIVERGENTE"
    assert diagnostico.severidade is ValidationSeverity.WARNING


def test_gnra_calculada_nunca_e_autoritativa(evento_factory):
    """Documenta a regra: a fonte é o valor de relatório."""
    evento = evento_factory(
        gnra_fonte_mwh=Decimal("25.00"),
        gnra_calculada_mwh=Decimal("24.00"),
    )
    # a propriedade de divergência existe, mas não substitui a fonte
    assert evento.gnra_fonte_mwh != evento.gnra_calculada_mwh
    assert evento.gnra_fonte_mwh == Decimal("25.00")


# =========================================================== 1.6


def test_memoria_de_calculo_e_imutavel():
    r = calcular_valor_referencia(
        Decimal("10"), Decimal("100"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS", versao_fonte_evento="1",
        fonte_preco="ONS", versao_fonte_preco="1",
        evento_id="E1",
    )
    with pytest.raises(TypeError):
        r.memoria["formula"] = "adulterada"  # type: ignore[index]


def test_memoria_aninhada_e_imutavel():
    r = calcular_valor_referencia(
        Decimal("10"), Decimal("100"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS", versao_fonte_evento="1",
        fonte_preco="ONS", versao_fonte_preco="1",
        evento_id="E1",
    )
    entradas = r.memoria["entradas"]
    # FrozenMapping não é dict: não herda os operadores de escrita.
    assert not isinstance(entradas, dict)
    assert dict(entradas)["energia_mwh"] == "10"
    with pytest.raises((AttributeError, TypeError)):
        entradas["energia_mwh"] = "999"  # type: ignore[index]


def test_hash_permanece_reproduzivel_apos_tentativa_de_mutacao():
    r = calcular_valor_referencia(
        Decimal("10"), Decimal("100"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS", versao_fonte_evento="1",
        fonte_preco="ONS", versao_fonte_preco="1",
        evento_id="E1",
    )
    antes = r.hash_memoria
    with pytest.raises(TypeError):
        r.memoria["resultado"] = "0"  # type: ignore[index]
    assert r.hash_memoria == antes
    assert hash_memoria(r.memoria) == antes


def test_memoria_serializa_em_json():
    """O congelamento não pode quebrar a serialização usada pelo hash."""
    import json

    r = resultado_insuficiente("E1", "sem dados", origem=DataOrigin.REAL)
    texto = json.dumps(r.memoria, sort_keys=True, default=str)
    assert "INSUFFICIENT_DATA" in texto


def test_alocacao_preserva_memoria_congelada():
    r = calcular_valor_referencia(
        Decimal("10"), Decimal("100"),
        origem=DataOrigin.REAL,
        fonte_evento="ONS", versao_fonte_evento="1",
        fonte_preco="ONS", versao_fonte_preco="1",
        evento_id="E1",
    )
    alocado = calcular_valor_alocado(r, Decimal("25"), premissa_id="P1", origem=DataOrigin.REAL)
    with pytest.raises(TypeError):
        alocado.memoria["percentual_alocado"] = "100"  # type: ignore[index]


def test_execucao_entradas_imutaveis():
    x = ExecucaoCalculo(
        execucao_id="X1", evento_id="E1", associacao_id=None, premissa_id=None,
        status=CalculationStatus.CALCULATED,
        valor_referencia=Decimal("100.00"), valor_alocado=None,
        unidade_resultado=CurrencyUnit.BRL,
        origem=DataOrigin.REAL, entradas={"energia_mwh": "10"},
        versao_regras="2026.1", criado_em=dt(3),
    )
    with pytest.raises(TypeError):
        x.entradas["energia_mwh"] = "999"  # type: ignore[index]


def test_auditoria_antes_e_depois_imutaveis():
    cadeia = construir_cadeia(
        [
            {
                "id": "EV1",
                "ocorrido_em": dt(0),
                "acao": "UPDATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
                "antes": {"energia": "43.2"},
                "depois": {"energia": "44.0"},
            }
        ]
    )
    evento = cadeia[0]
    assert evento.antes is not None and evento.depois is not None
    with pytest.raises(TypeError):
        evento.antes["energia"] = "999.9"  # type: ignore[index]
    with pytest.raises(TypeError):
        evento.depois["energia"] = "999.9"  # type: ignore[index]
