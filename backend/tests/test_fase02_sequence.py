"""Testes de regressão da Fase 0.2 — ordem persistente (item 2.3).

A auditoria apontou que `ORDER BY ocorrido_em, id` não define ordem quando dois
eventos têm o mesmo timestamp. Estes testes provam que a ordem vem de `sequencia`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.audit import (
    GENESIS_HASH,
    MotivoFalha,
    construir_cadeia,
    payload_canonico,
    recalcular_hash,
    verificar_cadeia,
)
from app.domain.models import EventoAuditoria
from app.persistence.repository import InMemoryRepository

BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)


def _specs(quantidade: int = 3, mesmo_instante: bool = False) -> list[dict]:
    saida = []
    for i in range(quantidade):
        instante = BASE if mesmo_instante else BASE + timedelta(minutes=30 * i)
        saida.append(
            {
                "id": f"EV{i + 1}",
                "ocorrido_em": instante,
                "acao": "CREATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
            }
        )
    return saida


# ------------------------------------------------------------- sequência


def test_sequencias_consecutivas():
    cadeia = construir_cadeia(_specs(3))
    assert [e.sequencia for e in cadeia] == [1, 2, 3]


def test_sequencia_inicial_customizada():
    cadeia = construir_cadeia(_specs(2), sequencia_inicial=100)
    assert [e.sequencia for e in cadeia] == [100, 101]


def test_sequencia_entra_no_payload_autenticado():
    cadeia = construir_cadeia(_specs(1))
    assert payload_canonico(cadeia[0])["sequencia"] == 1


def test_alterar_sequencia_invalida_o_hash():
    """Renumerar é adulteração detectável."""
    cadeia = construir_cadeia(_specs(2))
    object.__setattr__(cadeia[1], "sequencia", 99)
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.CONTEUDO_ALTERADO


def test_sequencia_duplicada_detectada():
    cadeia = construir_cadeia(_specs(3))
    # Duplica a sequência do último evento, recalculando o hash para isolar o
    # efeito da ordenação da efeito do hash.
    ultimo = cadeia[2]
    novo_hash = __import__("app.domain.audit", fromlist=["calcular_hash_evento"]).calcular_hash_evento(
        sequencia=2,
        hash_anterior=ultimo.hash_anterior,
        evento_id=ultimo.evento_id,
        ocorrido_em=ultimo.ocorrido_em,
        acao=ultimo.acao,
        entidade_tipo=ultimo.entidade_tipo,
        entidade_id=ultimo.entidade_id,
    )
    cadeia[2] = EventoAuditoria(
        evento_id=ultimo.evento_id,
        sequencia=2,
        ocorrido_em=ultimo.ocorrido_em,
        acao=ultimo.acao,
        entidade_tipo=ultimo.entidade_tipo,
        entidade_id=ultimo.entidade_id,
        hash_anterior=ultimo.hash_anterior,
        hash_atual=novo_hash,
    )
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.SEQUENCIA_DUPLICADA


def test_sequencia_regressiva_detectada():
    cadeia = construir_cadeia(_specs(3))
    reordenada = [cadeia[0], cadeia[2], cadeia[1]]
    resultado = verificar_cadeia(reordenada)
    assert resultado.valida is False
    assert resultado.motivo in (
        MotivoFalha.SEQUENCIA_INVALIDA,
        MotivoFalha.ELO_QUEBRADO,
    )


def test_sequencia_nao_positiva_rejeitada_no_modelo():
    with pytest.raises(ValueError, match="sequencia"):
        EventoAuditoria(
            evento_id="EV1",
            sequencia=-1,
            ocorrido_em=BASE,
            acao="CREATE",
            entidade_tipo="event",
            entidade_id="E1",
            hash_anterior=GENESIS_HASH,
            hash_atual="a" * 64,
        )


def test_lacuna_de_sequencia_e_aceita():
    """SEQUENCE pode queimar valores em rollback; lacuna não é adulteração."""
    cadeia = construir_cadeia(_specs(3))
    # Simula lacuna: reatribui 5 mantendo encadeamento e hash coerentes
    from app.domain.audit import calcular_hash_evento

    base = cadeia[2]
    novo_hash = calcular_hash_evento(
        sequencia=5,
        hash_anterior=base.hash_anterior,
        evento_id=base.evento_id,
        ocorrido_em=base.ocorrido_em,
        acao=base.acao,
        entidade_tipo=base.entidade_tipo,
        entidade_id=base.entidade_id,
    )
    cadeia[2] = EventoAuditoria(
        evento_id=base.evento_id,
        sequencia=5,
        ocorrido_em=base.ocorrido_em,
        acao=base.acao,
        entidade_tipo=base.entidade_tipo,
        entidade_id=base.entidade_id,
        hash_anterior=base.hash_anterior,
        hash_atual=novo_hash,
    )
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is True, resultado


# ------------------------------------------------------------- timestamps iguais


def test_tres_eventos_com_timestamp_identico():
    """A ordem válida é a da sequência, não a do relógio."""
    cadeia = construir_cadeia(_specs(3, mesmo_instante=True))
    assert all(e.ocorrido_em == BASE for e in cadeia)
    assert [e.sequencia for e in cadeia] == [1, 2, 3]
    assert verificar_cadeia(cadeia).valida is True


def test_inverter_eventos_com_timestamp_identico_e_detectado():
    cadeia = construir_cadeia(_specs(3, mesmo_instante=True))
    invertida = [cadeia[1], cadeia[0], cadeia[2]]
    resultado = verificar_cadeia(invertida)
    assert resultado.valida is False


def test_timestamp_regressivo_nao_invalida_a_cadeia():
    """Fase 0.3 — COMPORTAMENTO REVISTO.

    A Fase 0.2 tratava `ocorrido_em` regressivo como ORDEM_INVALIDA. Sob
    concorrência real isso é falso positivo: duas transações podem confirmar na
    ordem inversa à do instante que declararam, e a cadeia continua íntegra.

    A ordem de registro é a sequência persistida; o relógio não a define.
    """
    cadeia = construir_cadeia(
        [
            {"id": "EV1", "ocorrido_em": BASE + timedelta(hours=2),
             "acao": "CREATE", "entidade_tipo": "event", "entidade_id": "E1"},
            {"id": "EV2", "ocorrido_em": BASE,
             "acao": "UPDATE", "entidade_tipo": "event", "entidade_id": "E1"},
        ]
    )
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is True, resultado
    # A ordem é a sequência, não o instante.
    assert [e.sequencia for e in cadeia] == [1, 2]
    assert cadeia[1].ocorrido_em < cadeia[0].ocorrido_em


# ------------------------------------------------------------- repositório


def test_repositorio_atribui_sequencia():
    r = InMemoryRepository()
    assert r.proxima_sequencia_auditoria() == 1
    for ev in construir_cadeia(_specs(3)):
        r.registrar_auditoria(ev)
    assert [e.sequencia for e in r.auditoria] == [1, 2, 3]
    assert r.proxima_sequencia_auditoria() == 4


def test_repositorio_rejeita_sequencia_fora_de_ordem():
    r = InMemoryRepository()
    cadeia = construir_cadeia(_specs(3))
    r.registrar_auditoria(cadeia[0])
    with pytest.raises(ValueError, match="sequencia invalida"):
        r.registrar_auditoria(cadeia[2])  # sequencia=3, esperado=2


def test_repositorio_rejeita_sequencia_duplicada():
    r = InMemoryRepository()
    cadeia = construir_cadeia(_specs(3))
    r.registrar_auditoria(cadeia[0])
    with pytest.raises(ValueError, match="sequencia invalida"):
        r.registrar_auditoria(cadeia[0])


def test_auditoria_ordenada_usa_sequencia():
    r = InMemoryRepository()
    cadeia = construir_cadeia(_specs(3, mesmo_instante=True))
    for ev in cadeia:
        r.registrar_auditoria(ev)
    ordenada = r.auditoria_ordenada()
    assert [e.sequencia for e in ordenada] == [1, 2, 3]
    assert r.verificar_auditoria().valida is True


def test_recalcular_hash_reproduz_com_sequencia():
    for ev in construir_cadeia(_specs(3, mesmo_instante=True)):
        assert recalcular_hash(ev) == ev.hash_atual
