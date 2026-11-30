"""Serialização transacional da hash chain.

## Por que SEQUENCE + UNIQUE não bastam

`nextval()` é **não transacional**: reserva um valor e não o devolve no rollback.
Pior para a cadeia, ele não impõe ordem de *commit*:

    T1: nextval() -> 10          (ainda não commitou)
    T2: nextval() -> 11          (commitou primeiro)
    T1: commit                    (agora 10 aparece depois de 11)

Se cada transação calculasse o hash sobre "o que ela acha que é a cabeça", duas
transações concorrentes produziriam dois eventos apontando para o mesmo predecessor:
uma **bifurcação** — a cadeia deixa de ser uma cadeia.

## Solução: linha de estado com bloqueio exclusivo

Uma linha única (`audit_chain_state`) guarda a cabeça confirmada:

    chain_id = 'default' (PK) | last_sequencia | last_hash | updated_at

O registro de um evento executa, na mesma transação:

    1. SELECT ... FOR UPDATE            -- bloqueia a linha de estado
    2. lê last_sequencia / last_hash    -- a cabeça REALMENTE confirmada
    3. sequencia = last_sequencia + 1
    4. monta payload canônico e calcula hash_atual sobre last_hash
    5. INSERT audit_event
    6. UPDATE audit_chain_state SET last_sequencia, last_hash
    7. COMMIT                           -- libera o lock e publica cabeça+evento

O `FOR UPDATE` serializa os escritores: a segunda transação **espera** o commit da
primeira e então lê a cabeça já atualizada. Como o lock é mantido até o commit, não
existe janela em que dois eventos leiam a mesma cabeça.

`INSERT` do evento e `UPDATE` da cabeça são atômicos entre si: ou ambos entram, ou
nenhum. A cabeça nunca aponta para evento inexistente.

## Papéis

O cálculo do payload e do hash permanece no **domínio** (`app.domain.audit`). Esta
camada só orquestra transação e bloqueio — não conhece `payload_canonico`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.domain.audit import GENESIS_HASH, recalcular_hash
from app.domain.models import EventoAuditoria
from app.persistence.schema import AuditChainState, AuditEvent
from app.persistence.serialization import descongelar

__all__ = [
    "CHAIN_ID_PADRAO",
    "CabecaCadeia",
    "garantir_estado_inicial",
    "ler_cabeca",
    "proxima_posicao",
    "registrar_evento",
    "verificar_cabeca",
]

#: Identificador da cadeia única do sistema. Um dia pode haver cadeias por tenant;
#: hoje há exatamente uma, e a PK garante isso.
CHAIN_ID_PADRAO = "default"


@dataclass(frozen=True)
class CabecaCadeia:
    """Cabeça confirmada da cadeia."""

    chain_id: str
    last_sequencia: int
    last_hash: str | None

    @property
    def proxima_sequencia(self) -> int:
        return self.last_sequencia + 1

    @property
    def hash_para_encadear(self) -> str:
        return self.last_hash if self.last_hash is not None else GENESIS_HASH

    @property
    def vazia(self) -> bool:
        return self.last_sequencia == 0


def garantir_estado_inicial(session: Session) -> CabecaCadeia:
    """Cria a linha de estado se não existir. Idempotente.

    `ON CONFLICT DO NOTHING` evita corrida na criação inicial.
    """
    session.execute(
        text(
            """
            INSERT INTO audit_chain_state (chain_id, last_sequencia, last_hash,
                                           updated_at)
            VALUES (:chain_id, 0, NULL, now())
            ON CONFLICT (chain_id) DO NOTHING
            """
        ),
        {"chain_id": CHAIN_ID_PADRAO},
    )
    return ler_cabeca(session, bloquear=False)


def ler_cabeca(session: Session, *, bloquear: bool = True) -> CabecaCadeia:
    """Lê a cabeça da cadeia.

    Com `bloquear=True`, emite `SELECT ... FOR UPDATE` e mantém o lock até o fim
    da transação. É isso que serializa os escritores concorrentes.
    """
    consulta = select(AuditChainState).where(
        AuditChainState.chain_id == CHAIN_ID_PADRAO
    )
    if bloquear:
        consulta = consulta.with_for_update()

    estado = session.execute(consulta).scalar_one_or_none()
    if estado is None:
        # Linha ausente: só é aceitável antes da primeira escrita.
        if bloquear:
            raise RuntimeError(
                "audit_chain_state ausente: chame garantir_estado_inicial() antes "
                "de registrar eventos"
            )
        return CabecaCadeia(CHAIN_ID_PADRAO, 0, None)

    return CabecaCadeia(
        chain_id=estado.chain_id,
        last_sequencia=estado.last_sequencia,
        last_hash=estado.last_hash,
    )


def proxima_posicao(session: Session) -> tuple[int, str]:
    """Bloqueia a cadeia e devolve (sequência, hash_anterior).

    O lock permanece até o commit/rollback da transação corrente.
    """
    cabeca = ler_cabeca(session, bloquear=True)
    return cabeca.proxima_sequencia, cabeca.hash_para_encadear


def registrar_evento(
    session: Session,
    *,
    evento_id: str,
    ocorrido_em: datetime,
    acao: str,
    entidade_tipo: str,
    entidade_id: str,
    usuario_id: str | None = None,
    antes: dict[str, Any] | None = None,
    depois: dict[str, Any] | None = None,
    execution_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> EventoAuditoria:
    """Registra um evento na cadeia, com serialização transacional.

    A função NÃO faz commit: quem chama controla a transação. Se o chamador der
    rollback, nem o evento nem a cabeça persistem — a cadeia continua consistente.

    Fluxo (tudo na mesma transação):
        1. SELECT ... FOR UPDATE na linha de estado
        2. sequência = last_sequencia + 1 ; hash_anterior = last_hash (ou genesis)
        3. cálculo do payload e do hash (domínio)
        4. INSERT em audit_event
        5. UPDATE da cabeça
    """
    if ocorrido_em.tzinfo is None or ocorrido_em.utcoffset() is None:
        raise ValueError("ocorrido_em deve ter fuso horario")

    cabeca = ler_cabeca(session, bloquear=True)
    sequencia = cabeca.proxima_sequencia
    hash_anterior = cabeca.hash_para_encadear

    # O domínio calcula; a persistência não conhece o formato do payload.
    evento = EventoAuditoria(
        evento_id=evento_id,
        sequencia=sequencia,
        ocorrido_em=ocorrido_em,
        acao=acao,
        entidade_tipo=entidade_tipo,
        entidade_id=entidade_id,
        usuario_id=usuario_id,
        antes=antes,
        depois=depois,
        execution_id=execution_id,
        ip=ip,
        user_agent=user_agent,
        hash_anterior=hash_anterior,
        hash_atual="0" * 64,  # substituído abaixo; valor válido para o construtor
    )
    # Recalculado sobre o evento já completo (inclui sequência e hash_anterior).
    hash_atual = recalcular_hash(evento)
    evento = EventoAuditoria(
        evento_id=evento.evento_id,
        sequencia=evento.sequencia,
        ocorrido_em=evento.ocorrido_em,
        acao=evento.acao,
        entidade_tipo=evento.entidade_tipo,
        entidade_id=evento.entidade_id,
        usuario_id=evento.usuario_id,
        antes=evento.antes,
        depois=evento.depois,
        execution_id=evento.execution_id,
        ip=evento.ip,
        user_agent=evento.user_agent,
        hash_anterior=evento.hash_anterior,
        hash_atual=hash_atual,
    )

    session.add(
        AuditEvent(
            id=evento.evento_id,
            sequencia=evento.sequencia,
            ocorrido_em=evento.ocorrido_em,
            user_id=evento.usuario_id,
            acao=evento.acao,
            entidade_tipo=evento.entidade_tipo,
            entidade_id=evento.entidade_id,
            # `antes`/`depois` sao colunas JSONB: o ORM aplica o dumper. Usar
            # `para_jsonb` aqui embrulharia o valor duas vezes e o driver
            # falharia com "Object of type Jsonb is not JSON serializable".
            antes=descongelar(evento.antes) if evento.antes is not None else None,
            depois=descongelar(evento.depois) if evento.depois is not None else None,
            execution_id=evento.execution_id,
            ip=evento.ip,
            user_agent=evento.user_agent,
            hash_anterior=evento.hash_anterior,
            hash_atual=evento.hash_atual,
        )
    )

    session.execute(
        update(AuditChainState)
        .where(AuditChainState.chain_id == CHAIN_ID_PADRAO)
        .values(
            last_sequencia=evento.sequencia,
            last_hash=evento.hash_atual,
            updated_at=datetime.now(UTC),
        )
    )

    return evento


def verificar_cabeca(session: Session) -> dict[str, Any]:
    """Confere que a cabeça persistida corresponde ao último evento da cadeia.

    Serve como asserção de sanidade pós-commit; é usada pelos testes de concorrência.
    """
    cabeca = ler_cabeca(session, bloquear=False)
    ultimo = session.execute(
        select(AuditEvent).order_by(AuditEvent.sequencia.desc()).limit(1)
    ).scalar_one_or_none()

    if ultimo is None:
        return {
            "ok": cabeca.last_sequencia == 0 and cabeca.last_hash is None,
            "cabeca": cabeca,
            "ultimo": None,
        }

    return {
        "ok": (
            cabeca.last_sequencia == ultimo.sequencia
            and cabeca.last_hash == ultimo.hash_atual
        ),
        "cabeca": cabeca,
        "ultimo": ultimo,
    }
