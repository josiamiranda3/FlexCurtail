"""Testes da verificação criptográfica da trilha de auditoria (Fase 0.1, item 1.3).

Distingue duas garantias que o trigger append-only do banco NÃO dá:
  - detecção de alteração de conteúdo;
  - detecção de remoção de evento do meio da cadeia.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from app.domain.audit import (
    GENESIS_HASH,
    MotivoFalha,
    calcular_hash_evento,
    construir_cadeia,
    payload_canonico,
    recalcular_hash,
    serializar_canonico,
    verificar_cadeia,
)
from app.domain.models import EventoAuditoria

BRT = timezone(timedelta(hours=-3), "BRT")


def dt(h: int, m: int = 0) -> datetime:
    return datetime(2025, 9, 1, h, m, tzinfo=UTC)


def _tres_eventos() -> list[dict[str, Any]]:
    return [
        {
            "id": "EV1",
            "ocorrido_em": dt(0),
            "acao": "CREATE",
            "entidade_tipo": "event",
            "entidade_id": "E1",
            "depois": {"energia": "43.2"},
        },
        {
            "id": "EV2",
            "ocorrido_em": dt(1),
            "acao": "UPDATE",
            "entidade_tipo": "event",
            "entidade_id": "E1",
            "antes": {"energia": "43.2"},
            "depois": {"energia": "44.0"},
        },
        {
            "id": "EV3",
            "ocorrido_em": dt(2),
            "acao": "DELETE",
            "entidade_tipo": "event",
            "entidade_id": "E1",
            "antes": {"energia": "44.0"},
        },
    ]


def _clonar(evento: EventoAuditoria, **mudancas: Any) -> EventoAuditoria:
    """Cria uma cópia do evento com campos alterados (sem recalcular o hash)."""
    dados = {
        "evento_id": evento.evento_id,
        "ocorrido_em": evento.ocorrido_em,
        "acao": evento.acao,
        "entidade_tipo": evento.entidade_tipo,
        "entidade_id": evento.entidade_id,
        "hash_anterior": evento.hash_anterior,
        "hash_atual": evento.hash_atual,
        "usuario_id": evento.usuario_id,
        "antes": dict(evento.antes) if evento.antes is not None else None,
        "depois": dict(evento.depois) if evento.depois is not None else None,
        "execution_id": evento.execution_id,
        "ip": evento.ip,
        "user_agent": evento.user_agent,
    }
    dados.update(mudancas)
    return EventoAuditoria(**dados)


# ------------------------------------------------------------ serialização


def test_serializacao_canonica_e_estavel():
    payload = {"b": 1, "a": 2, "c": {"y": 1, "x": 2}}
    assert serializar_canonico(payload) == serializar_canonico(dict(reversed(list(payload.items()))))
    assert serializar_canonico(payload) == '{"a":2,"b":1,"c":{"x":2,"y":1}}'


def test_payload_exclui_hash_atual():
    """Incluir o próprio hash no payload seria circular."""
    evento = construir_cadeia(_tres_eventos())[0]
    assert "hash_atual" not in payload_canonico(evento)


def test_payload_inclui_hash_anterior():
    evento = construir_cadeia(_tres_eventos())[1]
    assert payload_canonico(evento)["hash_anterior"] == evento.hash_anterior


# ------------------------------------------------------------ cadeia válida


def test_cadeia_valida():
    cadeia = construir_cadeia(_tres_eventos())
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is True
    assert resultado.total_eventos == 3
    assert resultado.motivo is None


def test_cadeia_vazia_e_valida():
    assert verificar_cadeia([]).valida is True


def test_primeiro_evento_ancora_no_genesis():
    cadeia = construir_cadeia(_tres_eventos())
    assert cadeia[0].hash_anterior == GENESIS_HASH


def test_cada_hash_e_sha256_hex():
    for evento in construir_cadeia(_tres_eventos()):
        assert len(evento.hash_atual) == 64
        int(evento.hash_atual, 16)


def test_hash_e_deterministico():
    a = construir_cadeia(_tres_eventos())
    b = construir_cadeia(_tres_eventos())
    assert [e.hash_atual for e in a] == [e.hash_atual for e in b]


def test_offsets_diferentes_produzem_mesmo_hash():
    """O instante canônico é UTC: fuso de origem não altera o hash."""
    utc_chain = construir_cadeia(
        [{"id": "EV1", "ocorrido_em": dt(13), "acao": "CREATE",
          "entidade_tipo": "event", "entidade_id": "E1"}]
    )
    brt_chain = construir_cadeia(
        [{"id": "EV1", "ocorrido_em": dt(13).astimezone(BRT), "acao": "CREATE",
          "entidade_tipo": "event", "entidade_id": "E1"}]
    )
    assert utc_chain[0].hash_atual == brt_chain[0].hash_atual


# ------------------------------------------------------------ adulterações


def test_detecta_alteracao_de_conteudo():
    cadeia = construir_cadeia(_tres_eventos())
    cadeia[1] = _clonar(cadeia[1], acao="TAMPERED")
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.CONTEUDO_ALTERADO
    assert resultado.evento_id_falha == "EV2"
    assert resultado.posicao_falha == 1


def test_detecta_alteracao_de_payload_aninhado():
    cadeia = construir_cadeia(_tres_eventos())
    alterado = dict(cadeia[0].depois or {})
    alterado["energia"] = "999.9"
    cadeia[0] = _clonar(cadeia[0], depois=alterado)
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.CONTEUDO_ALTERADO


def test_detecta_hash_invalido():
    """Simula uma linha corrompida no banco: hash com formato inválido.

    O construtor recusa hash fora de 64 caracteres, então a corrupção é injetada
    diretamente no objeto (`object.__setattr__`) — é exatamente o cenário de um
    registro alterado fora da aplicação.
    """
    cadeia = construir_cadeia(_tres_eventos())
    object.__setattr__(cadeia[2], "hash_atual", "nao-hex")
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.HASH_INVALIDO
    assert resultado.posicao_falha == 2


def test_detecta_elo_quebrado():
    """hash_anterior trocado por valor arbitrário de 64 hex."""
    cadeia = construir_cadeia(_tres_eventos())
    cadeia[2] = _clonar(cadeia[2], hash_anterior="f" * 64)
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is False
    # o conteúdo também mudou (hash_anterior faz parte do payload), então a
    # adulteração é detectada antes mesmo do elo
    assert resultado.motivo in (MotivoFalha.CONTEUDO_ALTERADO, MotivoFalha.ELO_QUEBRADO)


def test_detecta_remocao_de_evento_do_meio():
    """Remover EV2 deixa EV3 apontando para um hash que não é mais o anterior."""
    cadeia = construir_cadeia(_tres_eventos())
    sem_meio = [cadeia[0], cadeia[2]]
    resultado = verificar_cadeia(sem_meio)
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.ELO_QUEBRADO
    assert resultado.evento_id_falha == "EV3"
    assert resultado.posicao_falha == 1


def test_detecta_reordenacao():
    cadeia = construir_cadeia(_tres_eventos())
    reordenada = [cadeia[1], cadeia[0], cadeia[2]]
    resultado = verificar_cadeia(reordenada)
    assert resultado.valida is False
    assert resultado.motivo in (
        MotivoFalha.ELO_QUEBRADO,
        MotivoFalha.GENESIS_INVALIDO,
        MotivoFalha.ORDEM_INVALIDA,
    )


def test_detecta_genesis_substituido():
    """Primeiro evento com hash_anterior arbitrário, conteúdo coerente com ele."""
    hash_anterior = "e" * 64
    hash_atual = calcular_hash_evento(
        sequencia=1,
        hash_anterior=hash_anterior,
        evento_id="EV1",
        ocorrido_em=dt(0),
        acao="CREATE",
        entidade_tipo="event",
        entidade_id="E1",
    )
    forjado = EventoAuditoria(
        evento_id="EV1",
        sequencia=1,
        ocorrido_em=dt(0),
        acao="CREATE",
        entidade_tipo="event",
        entidade_id="E1",
        hash_anterior=hash_anterior,
        hash_atual=hash_atual,
    )
    resultado = verificar_cadeia([forjado])
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.GENESIS_INVALIDO


def test_ordem_cronologica_regressiva_nao_invalida():
    """Fase 0.3 — COMPORTAMENTO REVISTO.

    A cadeia criptograficamente íntegra NÃO é invalidada por `ocorrido_em`
    regressivo. Isso acontece legitimamente sob concorrência: duas transações podem
    confirmar na ordem inversa à do instante que declararam.

    A verificação da ORDEM pertence à sequência persistida, não ao relógio.
    """
    t0 = dt(0)
    especificacoes = [
        {"id": "EV1", "ocorrido_em": t0 + timedelta(hours=2), "acao": "CREATE"},
        {"id": "EV2", "ocorrido_em": t0, "acao": "UPDATE"},
        {"id": "EV3", "ocorrido_em": t0 + timedelta(hours=1), "acao": "DELETE"},
    ]

    cadeia: list[EventoAuditoria] = []
    hash_anterior = GENESIS_HASH
    for indice, spec in enumerate(especificacoes, start=1):
        hash_atual = calcular_hash_evento(
            sequencia=indice,
            hash_anterior=hash_anterior,
            evento_id=spec["id"],
            ocorrido_em=spec["ocorrido_em"],
            acao=spec["acao"],
            entidade_tipo="event",
            entidade_id="E1",
        )
        cadeia.append(
            EventoAuditoria(
                evento_id=spec["id"],
                sequencia=indice,
                ocorrido_em=spec["ocorrido_em"],
                acao=spec["acao"],
                entidade_tipo="event",
                entidade_id="E1",
                hash_anterior=hash_anterior,
                hash_atual=hash_atual,
            )
        )
        hash_anterior = hash_atual

    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is True, resultado
    # Os instantes não são monotônicos, mas a sequência é.
    assert [e.sequencia for e in cadeia] == [1, 2, 3]
    assert cadeia[1].ocorrido_em < cadeia[0].ocorrido_em


# ------------------------------------------------------------ recomputação


def test_recalcular_hash_reproduz_o_gravado():
    for evento in construir_cadeia(_tres_eventos()):
        assert recalcular_hash(evento) == evento.hash_atual


def test_congelamento_do_payload_torna_alteracao_impossivel():
    """Alterar `antes`/`depois` após a criação é bloqueado na origem."""
    evento = construir_cadeia(_tres_eventos())[0]
    assert evento.depois is not None
    with pytest.raises(TypeError):
        evento.depois["energia"] = "999.9"  # type: ignore[index]
    # e o hash continua íntegro
    assert recalcular_hash(evento) == evento.hash_atual


def test_verificacao_retorna_falso_em_booleano():
    cadeia = construir_cadeia(_tres_eventos())
    assert bool(verificar_cadeia(cadeia)) is True
    cadeia[0] = _clonar(cadeia[0], acao="X")
    assert bool(verificar_cadeia(cadeia)) is False
