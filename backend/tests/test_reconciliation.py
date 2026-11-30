"""Testes do motor de reconciliação.

Cobre os cinco vereditos, as cinco evidências, a ambiguidade e as proibições
explícitas da especificação §18.4:

  - proximidade temporal não cria associação;
  - nome de subsistema não é chave;
  - PLD não satisfaz evento cuja referência é CMO;
  - ASSOCIATED exige todas as obrigatórias em PASS.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from app.domain.enums import (
    AssociationVerdict,
    Confidence,
    DataOrigin,
    EvidenceResult,
    EvidenceType,
    PriceKind,
    SubsistemaCodigo,
)
from app.domain.reconciliation import (
    ORDEM_EVIDENCIAS,
    ResumoReconciliacao,
    reconciliar_evento,
)

UTC = UTC


def dt(h: int, m: int = 0) -> datetime:
    return datetime(2025, 9, 1, h, m, tzinfo=UTC)


def evidencia_por_tipo(resultado, tipo: EvidenceType):
    for e in resultado.evidencias:
        if e.tipo is tipo:
            return e
    return None


# ------------------------------------------------------------------ vereditos


def test_veredito_associated(evento_factory, preco_factory):
    evento = evento_factory()
    preco = preco_factory()

    r = reconciliar_evento(evento, [preco])

    assert r.veredito is AssociationVerdict.ASSOCIATED
    assert r.confianca is Confidence.HIGH
    assert r.associacao_valida is True
    assert r.observacao is preco


def test_veredito_no_match(evento_factory):
    """Sem candidato e com dados mínimos presentes — não há correspondência."""
    r = reconciliar_evento(evento_factory(), [])

    assert r.veredito is AssociationVerdict.NO_MATCH
    assert r.observacao is None


def test_veredito_incompatible_por_subsistema(evento_factory, preco_factory):
    evento = evento_factory(subsistema_codigo=SubsistemaCodigo.NE)
    preco = preco_factory(subsistema_codigo=SubsistemaCodigo.SE)

    r = reconciliar_evento(evento, [preco])

    assert r.veredito is AssociationVerdict.INCOMPATIBLE
    ev = evidencia_por_tipo(r, EvidenceType.IDENTIFIER)
    assert ev is not None and ev.resultado is EvidenceResult.FAIL


def test_veredito_insufficient_information(evento_factory, preco_factory):
    evento = evento_factory(energia_restringida=None)
    preco = preco_factory()

    r = reconciliar_evento(evento, [preco])

    assert r.veredito is AssociationVerdict.INSUFFICIENT_INFORMATION
    ev = evidencia_por_tipo(r, EvidenceType.DATA)
    assert ev is not None and ev.resultado is EvidenceResult.FAIL


def test_veredito_synthetic(evento_factory, preco_factory):
    evento = evento_factory(origem=DataOrigin.SYNTHETIC)
    preco = preco_factory()

    r = reconciliar_evento(evento, [preco])

    assert r.veredito is AssociationVerdict.SYNTHETIC
    assert r.observacao is None


def test_veredito_synthetic_quando_preco_e_sintetico(evento_factory, preco_factory):
    """Isolamento real/sintético vale nos dois sentidos."""
    r = reconciliar_evento(
        evento_factory(origem=DataOrigin.REAL),
        [preco_factory(origem=DataOrigin.SYNTHETIC)],
    )
    assert r.veredito is AssociationVerdict.SYNTHETIC


# ------------------------------------------------------------------ evidências


def test_cinco_evidencias_na_ordem_canonica(evento_factory, preco_factory):
    r = reconciliar_evento(evento_factory(), [preco_factory()])
    tipos = tuple(e.tipo for e in r.evidencias)
    assert tipos == ORDEM_EVIDENCIAS


def test_todas_as_evidencias_pass_no_caso_feliz(evento_factory, preco_factory):
    r = reconciliar_evento(evento_factory(), [preco_factory()])
    assert all(e.resultado is EvidenceResult.PASS for e in r.evidencias)
    assert all(e.obrigatoria for e in r.evidencias)


def test_evidencia_identificador_compara_codigo_nao_nome(evento_factory, preco_factory):
    """Nomes divergem ('Sudeste/Centro-Oeste' vs 'SUDESTE'); códigos coincidem."""
    evento = evento_factory(
        subsistema_codigo=SubsistemaCodigo.SE,
        subsistema_nome="Sudeste/Centro-Oeste",
    )
    preco = preco_factory(subsistema_codigo=SubsistemaCodigo.SE, submercado="SE")

    r = reconciliar_evento(evento, [preco])

    assert r.veredito is AssociationVerdict.ASSOCIATED
    ev = evidencia_por_tipo(r, EvidenceType.IDENTIFIER)
    assert ev is not None and ev.resultado is EvidenceResult.PASS


def test_evidencia_periodo_exige_igualdade_exata(evento_factory, preco_factory):
    """Sobreposição parcial não é associação."""
    evento = evento_factory(inicio=dt(1, 30), fim=dt(2, 0))
    preco = preco_factory(inicio=dt(1, 45), fim=dt(2, 15))

    r = reconciliar_evento(evento, [preco])

    assert r.veredito is AssociationVerdict.INCOMPATIBLE
    ev = evidencia_por_tipo(r, EvidenceType.PERIOD)
    assert ev is not None and ev.resultado is EvidenceResult.FAIL


def test_proximidade_temporal_nao_cria_associacao(evento_factory, preco_factory):
    """Proibição explícita: preço 30 min depois não é correspondência."""
    evento = evento_factory(inicio=dt(1, 30), fim=dt(2, 0))
    vizinho = preco_factory(inicio=dt(2, 0), fim=dt(2, 30))

    r = reconciliar_evento(evento, [vizinho])

    assert r.veredito is not AssociationVerdict.ASSOCIATED
    assert r.associacao_valida is False


def test_evidencia_semantica_rejeita_pld_para_cmo(evento_factory, preco_factory):
    """CMO ≠ PLD. Um preço PLD nunca satisfaz um evento de referência CMO."""
    evento = evento_factory()
    pld = preco_factory(tipo_preco=PriceKind.PLD)

    r = reconciliar_evento(evento, [pld], tipo_preco_esperado=PriceKind.CMO)

    assert r.veredito is AssociationVerdict.INCOMPATIBLE
    ev = evidencia_por_tipo(r, EvidenceType.SEMANTICS)
    assert ev is not None and ev.resultado is EvidenceResult.FAIL
    assert "não é CMO" in ev.mensagem


def test_evidencia_semantica_aceita_pld_quando_esperado(evento_factory, preco_factory):
    r = reconciliar_evento(
        evento_factory(), [preco_factory(tipo_preco=PriceKind.PLD)],
        tipo_preco_esperado=PriceKind.PLD,
    )
    assert r.veredito is AssociationVerdict.ASSOCIATED


def test_preco_negativo_gera_warn_e_confianca_media(evento_factory, preco_factory):
    """Preço negativo é válido: associa, mas sinaliza e reduz a confiança."""
    r = reconciliar_evento(evento_factory(), [preco_factory(preco=Decimal("-39.24"))])

    assert r.veredito is AssociationVerdict.ASSOCIATED
    assert r.confianca is Confidence.MEDIUM
    ev = evidencia_por_tipo(r, EvidenceType.DATA)
    assert ev is not None and ev.resultado is EvidenceResult.WARN


def test_energia_zero_impede_associacao(evento_factory, preco_factory):
    r = reconciliar_evento(
        evento_factory(energia_restringida=Decimal("0")), [preco_factory()]
    )
    assert r.veredito is AssociationVerdict.INSUFFICIENT_INFORMATION


def test_preco_nulo_impede_associacao(evento_factory, preco_factory):
    r = reconciliar_evento(evento_factory(), [preco_factory(preco=None)])
    assert r.veredito is AssociationVerdict.INSUFFICIENT_INFORMATION


# -------------------------------------------------------------------- ambiguidade


def test_ambiguidade_resulta_em_incompativel(evento_factory, preco_factory):
    """Duas observações compatíveis: o motor não escolhe arbitrariamente."""
    a = preco_factory(observacao_id="O1", preco=Decimal("100"))
    b = preco_factory(observacao_id="O2", preco=Decimal("200"))

    r = reconciliar_evento(evento_factory(), [a, b])

    assert r.veredito is AssociationVerdict.INCOMPATIBLE
    assert r.ambiguidade is True
    assert "Ambiguidade" in r.justificativa


def test_ambiguidade_nao_ocorre_com_um_candidato_incompativel(
    evento_factory, preco_factory
):
    compativel = preco_factory(observacao_id="O1")
    incompativel = preco_factory(
        observacao_id="O2", subsistema_codigo=SubsistemaCodigo.S
    )

    r = reconciliar_evento(evento_factory(), [compativel, incompativel])

    assert r.veredito is AssociationVerdict.ASSOCIATED
    assert r.ambiguidade is False
    assert r.observacao is compativel


# ------------------------------------------------------------------- justificativa


def test_justificativa_explica_rejeicao(evento_factory, preco_factory):
    evento = evento_factory(subsistema_codigo=SubsistemaCodigo.NE)
    preco = preco_factory(subsistema_codigo=SubsistemaCodigo.S)

    r = reconciliar_evento(evento, [preco])

    assert "rejeitada porque" in r.justificativa
    assert "Subsistema divergente" in r.justificativa


def test_justificativa_nunca_usa_linguagem_regulatoria(evento_factory, preco_factory):
    r = reconciliar_evento(evento_factory(), [preco_factory()])
    proibidos = ("prejuízo", "indenização", "ressarcimento", "elegibilidade")
    for termo in proibidos:
        assert termo not in r.justificativa.lower()


# ------------------------------------------------------------------- entidade


def test_materializa_entidade_com_evidencias(evento_factory, preco_factory):
    evento = evento_factory()
    r = reconciliar_evento(evento, [preco_factory()])

    entidade = r.para_entidade(evento=evento, associacao_id="REC-1")

    assert entidade.veredito is AssociationVerdict.ASSOCIATED
    assert len(entidade.evidencias) == 5
    assert entidade.evidencias_bloqueantes == ()


# ---------------------------------------------------------------------- resumo


def test_resumo_conta_por_veredito(evento_factory, preco_factory):
    resultados = [
        reconciliar_evento(evento_factory(evento_id="E1"), [preco_factory()]),
        reconciliar_evento(evento_factory(evento_id="E2"), []),
        reconciliar_evento(evento_factory(evento_id="E3", origem=DataOrigin.SYNTHETIC), []),
    ]

    resumo = ResumoReconciliacao.de_resultados(resultados)

    assert resumo.total == 3
    assert resumo.associados == 1
    assert resumo.sem_correspondencia == 1
    assert resumo.sinteticos == 1
