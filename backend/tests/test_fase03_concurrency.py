"""Testes de concorrência real da hash chain (Fase 0.3, correção 3).

Usa PostgreSQL real, conexões independentes e transações independentes. **Não** usa
repositório em memória, SQLite ou mock — nenhum deles exercita bloqueio de linha.

O que se prova:
  - duas transações simultâneas não produzem bifurcação;
  - 10 e 20 registros concorrentes formam uma única cadeia contígua;
  - transação lenta e rápida não invertem a ordem da cadeia;
  - rollback não deixa cabeça órfã nem lacuna inconsistente;
  - a cabeça persistida corresponde ao último evento após todos os commits.

Requer `FLEXCURTAIL_DATABASE_URL`.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.domain.audit import GENESIS_HASH, verificar_cadeia
from app.domain.models import EventoAuditoria
from app.persistence.audit_chain import (
    CHAIN_ID_PADRAO,
    garantir_estado_inicial,
    ler_cabeca,
    registrar_evento,
    verificar_cabeca,
)
from app.persistence.schema import AuditEvent
from tests.guarda_destrutiva import motivo_para_pular_destrutivo

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

def _pular_se_nao_descartavel() -> None:
    """Pula o teste se o banco nao for descartavel.

    SKIP, nao ERROR: o teste nao falhou — ele apenas nao pode destruir este
    banco. Ver `tests/guarda_destrutiva.py`.
    """
    motivo = motivo_para_pular_destrutivo()
    if motivo is not None:
        pytest.skip(motivo)


pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida (teste de banco)"
    ),
]

BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)


@pytest.fixture(scope="module")
def engine():
    eng = create_engine(URL, pool_size=25, max_overflow=10, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def sessao_factory(engine):
    """Fábrica de sessões independentes (uma por thread nos testes concorrentes)."""
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


@pytest.fixture
def cadeia_limpa(sessao_factory):
    with sessao_factory() as s:
        _pular_se_nao_descartavel()
        s.execute(text("TRUNCATE audit_event CASCADE"))
        s.execute(text("DELETE FROM audit_chain_state"))
        s.commit()
        garantir_estado_inicial(s)
        s.commit()
    return True


def _ler_cadeia(sessao_factory) -> list[EventoAuditoria]:
    with sessao_factory() as s:
        linhas = s.execute(
            text(
                """
                SELECT id, sequencia, ocorrido_em, user_id, acao, entidade_tipo,
                       entidade_id, antes, depois, execution_id, host(ip),
                       user_agent, hash_anterior, hash_atual
                FROM audit_event ORDER BY sequencia
                """
            )
        ).fetchall()
    return [
        EventoAuditoria(
            evento_id=r[0], sequencia=r[1], ocorrido_em=r[2], usuario_id=r[3],
            acao=r[4], entidade_tipo=r[5], entidade_id=r[6], antes=r[7],
            depois=r[8], execution_id=r[9], ip=r[10], user_agent=r[11],
            hash_anterior=r[12], hash_atual=r[13],
        )
        for r in linhas
    ]


def _registrar(sessao: Session, indice: int, *, atraso: float = 0.0) -> EventoAuditoria:
    if atraso:
        time.sleep(atraso)
    return registrar_evento(
        sessao,
        evento_id=f"EV-{indice:03d}",
        ocorrido_em=BASE + timedelta(seconds=indice),
        acao="CREATE",
        entidade_tipo="event",
        entidade_id=f"E{indice}",
    )


# --------------------------------------------------------------------------
# Duas transações simultâneas
# --------------------------------------------------------------------------
def test_duas_transacoes_simultaneas(cadeia_limpa, sessao_factory):
    """Duas conexões registram ao mesmo tempo; a cadeia não bifurca."""
    erros: list[BaseException] = []
    barreira = threading.Barrier(2)

    def trabalhar(indice: int) -> None:
        try:
            with sessao_factory() as s:
                barreira.wait(timeout=30)
                _registrar(s, indice)
                s.commit()
        except BaseException as exc:  # noqa: BLE001
            erros.append(exc)

    threads = [threading.Thread(target=trabalhar, args=(i,)) for i in (1, 2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=60)

    assert not erros, erros
    cadeia = _ler_cadeia(sessao_factory)
    assert len(cadeia) == 2
    assert [e.sequencia for e in cadeia] == [1, 2]
    assert verificar_cadeia(cadeia).valida is True


# --------------------------------------------------------------------------
# 10 e 20 registros concorrentes
# --------------------------------------------------------------------------
@pytest.mark.parametrize("quantidade", [10, 20])
def test_registros_concorrentes(cadeia_limpa, sessao_factory, quantidade):
    """N conexões independentes, todas disputando a mesma cabeça."""
    erros: list[BaseException] = []
    barreira = threading.Barrier(quantidade)

    def trabalhar(indice: int) -> None:
        try:
            with sessao_factory() as s:
                barreira.wait(timeout=60)
                _registrar(s, indice)
                s.commit()
        except BaseException as exc:  # noqa: BLE001
            erros.append(exc)

    threads = [
        threading.Thread(target=trabalhar, args=(i,)) for i in range(quantidade)
    ]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=180)

    assert not erros, erros

    cadeia = _ler_cadeia(sessao_factory)
    # 13. sequência única e contígua
    assert len(cadeia) == quantidade
    assert [e.sequencia for e in cadeia] == list(range(1, quantidade + 1))
    # 12. ausência de bifurcação: cada hash_anterior é único
    anteriores = [e.hash_anterior for e in cadeia]
    assert len(set(anteriores)) == quantidade
    # 16. cadeia completa
    resultado = verificar_cadeia(cadeia)
    assert resultado.valida is True, resultado
    # 17. sem hashes órfãos
    assert cadeia[0].hash_anterior == GENESIS_HASH

    # 14. cabeça persistida == último evento
    with sessao_factory() as s:
        estado = verificar_cabeca(s)
    assert estado["ok"] is True, estado


# --------------------------------------------------------------------------
# Transação lenta x rápida + rollback
# --------------------------------------------------------------------------
def test_transacao_lenta_e_rapida_com_rollback(cadeia_limpa, sessao_factory):
    """T1 bloqueia a cadeia e demora; T2 espera. T1 sofre rollback.

    O evento de T1 não pode existir; o de T2 deve ocupar a sequência 1, porque a
    cabeça nunca foi avançada por T1.
    """
    ordem: list[str] = []
    erros: list[BaseException] = []

    def lenta() -> None:
        try:
            with sessao_factory() as s:
                evento = registrar_evento(
                    s,
                    evento_id="EV-LENTA",
                    ocorrido_em=BASE,
                    acao="CREATE",
                    entidade_tipo="event",
                    entidade_id="E_LENTA",
                )
                ordem.append(f"lenta: sequencia={evento.sequencia}")
                # Mantém o lock e depois desiste.
                time.sleep(2.0)
                s.rollback()
                ordem.append("lenta: rollback")
        except BaseException as exc:  # noqa: BLE001
            erros.append(exc)

    def rapida() -> None:
        try:
            time.sleep(0.5)  # começa depois, deve esperar o lock
            inicio = time.monotonic()
            with sessao_factory() as s:
                evento = registrar_evento(
                    s,
                    evento_id="EV-RAPIDA",
                    ocorrido_em=BASE + timedelta(seconds=1),
                    acao="CREATE",
                    entidade_tipo="event",
                    entidade_id="E_RAPIDA",
                )
                s.commit()
            espera = time.monotonic() - inicio
            ordem.append(f"rapida: sequencia={evento.sequencia} espera={espera:.2f}s")
        except BaseException as exc:  # noqa: BLE001
            erros.append(exc)

    t1 = threading.Thread(target=lenta)
    t2 = threading.Thread(target=rapida)
    t1.start()
    t2.start()
    t1.join(timeout=60)
    t2.join(timeout=60)

    assert not erros, erros
    # T2 esperou o lock de T1 (espera >= ~1s)
    linha_rapida = [o for o in ordem if o.startswith("rapida")][0]
    espera = float(linha_rapida.split("espera=")[1].rstrip("s"))
    assert espera > 0.8, f"T2 nao esperou o lock: {ordem}"

    cadeia = _ler_cadeia(sessao_factory)
    # Só o evento de T2 existe, e ocupa a sequência 1
    assert [e.evento_id for e in cadeia] == ["EV-RAPIDA"]
    assert cadeia[0].sequencia == 1
    assert cadeia[0].hash_anterior == GENESIS_HASH
    assert verificar_cadeia(cadeia).valida is True

    with sessao_factory() as s:
        estado = verificar_cabeca(s)
    assert estado["ok"] is True
    assert estado["cabeca"].last_sequencia == 1


def test_falha_apos_insercao_antes_da_cabeca_nao_persiste(cadeia_limpa, sessao_factory):
    """Rollback depois de INSERT + UPDATE da cabeça desfaz ambos."""
    with sessao_factory() as s:
        registrar_evento(
            s,
            evento_id="EV-ROLLBACK",
            ocorrido_em=BASE,
            acao="CREATE",
            entidade_tipo="event",
            entidade_id="E1",
        )
        # Estado dentro da transação: existe
        assert s.execute(text("SELECT count(*) FROM audit_event")).scalar() == 1
        s.rollback()

    # Após rollback: nem evento, nem cabeça
    with sessao_factory() as s:
        assert s.execute(text("SELECT count(*) FROM audit_event")).scalar() == 0
        cabeca = ler_cabeca(s, bloquear=False)
        assert cabeca.last_sequencia == 0
        assert cabeca.last_hash is None

    # E o próximo registro usa a sequência 1
    with sessao_factory() as s:
        evento = _registrar(s, 1)
        s.commit()
        assert evento.sequencia == 1


def test_cabeca_nunca_aponta_para_evento_inexistente(cadeia_limpa, sessao_factory):
    """Invariante central: last_hash só avança junto com o INSERT."""
    for i in range(1, 6):
        with sessao_factory() as s:
            _registrar(s, i)
            s.commit()
            estado = verificar_cabeca(s)
            assert estado["ok"] is True

    with sessao_factory() as s:
        cabeca = ler_cabeca(s, bloquear=False)
        existe = s.execute(
            select(AuditEvent.id).where(AuditEvent.hash_atual == cabeca.last_hash)
        ).scalar_one_or_none()
    assert existe is not None


# --------------------------------------------------------------------------
# Serialização: sem dois eventos na mesma posição
# --------------------------------------------------------------------------
def test_nenhuma_sequencia_repetida_sob_concorrencia(cadeia_limpa, sessao_factory):
    erros: list[BaseException] = []
    quantidade = 12
    barreira = threading.Barrier(quantidade)

    def trabalhar(indice: int) -> None:
        try:
            with sessao_factory() as s:
                barreira.wait(timeout=60)
                _registrar(s, indice)
                s.commit()
        except BaseException as exc:  # noqa: BLE001
            erros.append(exc)

    threads = [threading.Thread(target=trabalhar, args=(i,)) for i in range(quantidade)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=180)
    assert not erros, erros

    with sessao_factory() as s:
        seqs = [r[0] for r in s.execute(
            text("SELECT sequencia FROM audit_event ORDER BY sequencia")
        ).fetchall()]
    assert len(seqs) == len(set(seqs)) == quantidade


def test_estado_da_cadeia_tem_registro_unico(cadeia_limpa, sessao_factory):
    with sessao_factory() as s:
        total = s.execute(
            text("SELECT count(*) FROM audit_chain_state WHERE chain_id = :c"),
            {"c": CHAIN_ID_PADRAO},
        ).scalar()
        ids = s.execute(text("SELECT chain_id FROM audit_chain_state")).fetchall()
    assert total == 1
    assert [r[0] for r in ids] == [CHAIN_ID_PADRAO]


def test_constraint_impede_estado_incoerente(cadeia_limpa, sessao_factory):
    """`last_sequencia > 0` exige `last_hash` não nulo."""
    import psycopg
    from sqlalchemy.exc import IntegrityError

    with pytest.raises((psycopg.errors.CheckViolation, IntegrityError)), sessao_factory() as s:
        s.execute(
            text(
                "UPDATE audit_chain_state SET last_sequencia = 5, last_hash = NULL "
                "WHERE chain_id = :c"
            ),
            {"c": CHAIN_ID_PADRAO},
        )
        s.commit()
