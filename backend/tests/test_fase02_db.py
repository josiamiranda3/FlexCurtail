"""Testes de banco da Fase 0.2 — hash chain com recuperação integral.

Prova o item 2.2: todos os campos autenticados por `payload_canonico()` são
recuperados do PostgreSQL, e o hash permanece idêntico após ida e volta.

Só executam com `FLEXCURTAIL_DATABASE_URL`.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from app.domain.audit import (
    GENESIS_HASH,
    MotivoFalha,
    calcular_hash_evento,
    construir_cadeia,
    payload_canonico,
    verificar_cadeia,
)
from app.domain.models import EventoAuditoria
from app.persistence.serialization import para_jsonb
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

#: Espelha exatamente `payload_canonico`. Se um campo novo for autenticado e não
#: for lido aqui, o teste de ida e volta falha.
COLUNAS = (
    "id",
    "sequencia",
    "ocorrido_em",
    "user_id",
    "acao",
    "entidade_tipo",
    "entidade_id",
    "antes",
    "depois",
    "execution_id",
    "ip",
    "user_agent",
    "hash_anterior",
    "hash_atual",
)


def _conn():
    return psycopg.connect(URL.replace("postgresql+psycopg://", "postgresql://", 1))


@pytest.fixture(scope="module", autouse=True)
def _banco_pronto():
    from tests.test_migrations_db import _alembic

    resultado = _alembic("upgrade", "head")
    assert resultado.returncode == 0, resultado.stderr[-2000:]
    return True


@pytest.fixture
def limpo():
    with _conn() as conn:
        _pular_se_nao_descartavel()
        conn.execute("TRUNCATE audit_event CASCADE")
        conn.execute(
            """
            INSERT INTO "user" (id, email, nome, senha_hash, papel, ativo, criado_em)
            VALUES ('U1', 'a@b.test', 'Auditor', 'x', 'AUDITOR', true, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (BASE,),
        )
        conn.commit()
    return True


def ler(conn: psycopg.Connection) -> list[EventoAuditoria]:
    """Recupera na ordem persistida, com todos os campos autenticados."""
    colunas = ", ".join("host(ip) AS ip" if c == "ip" else c for c in COLUNAS)
    linhas = conn.execute(
        f"SELECT {colunas} FROM audit_event ORDER BY sequencia"
    ).fetchall()
    return [
        EventoAuditoria(
            evento_id=r[0],
            sequencia=r[1],
            ocorrido_em=r[2],
            usuario_id=r[3],
            acao=r[4],
            entidade_tipo=r[5],
            entidade_id=r[6],
            antes=r[7],
            depois=r[8],
            execution_id=r[9],
            ip=r[10],
            user_agent=r[11],
            hash_anterior=r[12],
            hash_atual=r[13],
        )
        for r in linhas
    ]


def inserir(conn: psycopg.Connection, eventos: list[EventoAuditoria]) -> None:
    for ev in eventos:
        conn.execute(
            """
            INSERT INTO audit_event (id, sequencia, ocorrido_em, user_id, acao,
                entidade_tipo, entidade_id, antes, depois, execution_id, ip,
                user_agent, hash_anterior, hash_atual)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                ev.evento_id, ev.sequencia, ev.ocorrido_em, ev.usuario_id, ev.acao,
                ev.entidade_tipo, ev.entidade_id, para_jsonb(ev.antes),
                para_jsonb(ev.depois), ev.execution_id, ev.ip, ev.user_agent,
                ev.hash_anterior, ev.hash_atual,
            ),
        )
    conn.commit()


def _um(**extra: Any) -> list[EventoAuditoria]:
    spec: dict[str, Any] = {
        "id": "EV1",
        "ocorrido_em": BASE,
        "acao": "CREATE",
        "entidade_tipo": "event",
        "entidade_id": "E1",
    }
    spec.update(extra)
    return construir_cadeia([spec])


# ------------------------------------------------- cobertura de campos


def test_evento_sem_campos_opcionais(limpo):
    with _conn() as conn:
        semeados = _um()
        inserir(conn, semeados)
        relidos = ler(conn)
    assert relidos[0].usuario_id is None
    assert relidos[0].execution_id is None
    assert relidos[0].ip is None
    assert relidos[0].user_agent is None
    assert relidos[0].hash_atual == semeados[0].hash_atual
    assert verificar_cadeia(relidos).valida is True


def test_evento_com_user_id(limpo):
    with _conn() as conn:
        semeados = _um(usuario_id="U1")
        inserir(conn, semeados)
        relidos = ler(conn)
    assert relidos[0].usuario_id == "U1"
    assert relidos[0].hash_atual == semeados[0].hash_atual
    assert verificar_cadeia(relidos).valida is True


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("execution_id", "EXEC-42"),
        ("ip", "203.0.113.7"),
        ("user_agent", "Mozilla/5.0 (X11; Linux x86_64)"),
    ],
)
def test_evento_com_um_campo_opcional(limpo, campo, valor):
    with _conn() as conn:
        semeados = _um(**{campo: valor})
        inserir(conn, semeados)
        relidos = ler(conn)
    assert getattr(relidos[0], campo) == valor
    assert relidos[0].hash_atual == semeados[0].hash_atual
    assert verificar_cadeia(relidos).valida is True


def test_evento_com_todos_os_campos(limpo):
    with _conn() as conn:
        semeados = _um(
            usuario_id="U1",
            execution_id="EXEC-99",
            ip="198.51.100.23",
            user_agent="curl/8.5.0",
            antes={"energia": "1"},
            depois={"energia": "2"},
        )
        inserir(conn, semeados)
        relidos = ler(conn)
    e = relidos[0]
    assert (e.usuario_id, e.execution_id, e.ip, e.user_agent) == (
        "U1", "EXEC-99", "198.51.100.23", "curl/8.5.0"
    )
    assert e.hash_atual == semeados[0].hash_atual
    assert verificar_cadeia(relidos).valida is True


def test_payload_canonico_identico_antes_e_depois(limpo):
    """A prova direta do item 2.2: mesmo payload, mesmo hash."""
    with _conn() as conn:
        semeados = _um(
            usuario_id="U1",
            execution_id="EXEC-1",
            ip="203.0.113.10",
            user_agent="teste",
            depois={"a": 1},
        )
        inserir(conn, semeados)
        relidos = ler(conn)

    payload_antes = payload_canonico(semeados[0])
    payload_depois = payload_canonico(relidos[0])
    assert payload_antes == payload_depois


# ------------------------------------------------- NULL vs string vazia


def test_null_e_preservado_como_null(limpo):
    with _conn() as conn:
        semeados = _um(user_agent=None)
        inserir(conn, semeados)
        valor = conn.execute(
            "SELECT user_agent FROM audit_event WHERE id='EV1'"
        ).fetchone()[0]
        relidos = ler(conn)
    assert valor is None
    assert relidos[0].user_agent is None


def test_string_vazia_e_distinta_de_null(limpo):
    """`''` e `NULL` são valores diferentes e produzem hashes diferentes."""
    with _conn() as conn:
        com_vazio = _um(user_agent="")
        inserir(conn, com_vazio)
        relidos = ler(conn)
    assert relidos[0].user_agent == ""
    assert relidos[0].hash_atual == com_vazio[0].hash_atual
    assert verificar_cadeia(relidos).valida is True

    # E o hash de '' difere do hash de None
    h_none = calcular_hash_evento(
        sequencia=1, hash_anterior=GENESIS_HASH, evento_id="EV1",
        ocorrido_em=BASE, acao="CREATE", entidade_tipo="event",
        entidade_id="E1", user_agent=None,
    )
    h_vazio = calcular_hash_evento(
        sequencia=1, hash_anterior=GENESIS_HASH, evento_id="EV1",
        ocorrido_em=BASE, acao="CREATE", entidade_tipo="event",
        entidade_id="E1", user_agent="",
    )
    assert h_none != h_vazio


# ------------------------------------------------- ordem persistente


def test_timestamps_iguais_mantem_ordem(limpo):
    with _conn() as conn:
        cadeia = construir_cadeia(
            [
                {"id": "EV1", "ocorrido_em": BASE, "acao": "CREATE",
                 "entidade_tipo": "event", "entidade_id": "E1"},
                {"id": "EV2", "ocorrido_em": BASE, "acao": "UPDATE",
                 "entidade_tipo": "event", "entidade_id": "E1"},
                {"id": "EV3", "ocorrido_em": BASE, "acao": "DELETE",
                 "entidade_tipo": "event", "entidade_id": "E1"},
            ]
        )
        inserir(conn, cadeia)
        relidos = ler(conn)
    assert all(e.ocorrido_em == BASE for e in relidos)
    assert [e.sequencia for e in relidos] == [1, 2, 3]
    assert verificar_cadeia(relidos).valida is True


def test_sequencia_gerada_pelo_banco_sem_valor_explicito(limpo):
    """A coluna tem DEFAULT nextval: INSERT sem sequencia recebe valor."""
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO audit_event (id, ocorrido_em, acao, entidade_tipo,
                entidade_id, hash_anterior, hash_atual)
            VALUES ('EV_AUTO', %s, 'CREATE', 'event', 'E1', %s, %s)
            """,
            (BASE, GENESIS_HASH, "a" * 64),
        )
        conn.commit()
        seq = conn.execute(
            "SELECT sequencia FROM audit_event WHERE id='EV_AUTO'"
        ).fetchone()[0]
    assert seq >= 1


def test_sequencia_duplicada_rejeitada_pelo_banco(limpo):
    with _conn() as conn:
        cadeia = _um()
        inserir(conn, cadeia)
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute(
                """
                    INSERT INTO audit_event (id, sequencia, ocorrido_em, acao,
                        entidade_tipo, entidade_id, hash_anterior, hash_atual)
                    VALUES ('EV_DUP', %s, %s, 'CREATE', 'event', 'E1', %s, %s)
                    """,
                (cadeia[0].sequencia, BASE, GENESIS_HASH, "b" * 64),
            )


# ------------------------------------------------- adulteração campo a campo


@pytest.mark.parametrize(
    "campo,sql_valor",
    [
        ("acao", "'ADULTERADO'"),
        ("entidade_id", "'E_FALSO'"),
        ("execution_id", "'EXEC-FALSO'"),
        ("user_agent", "'ADULTERADO'"),
        ("ip", "'198.51.100.99'"),
    ],
)
def test_adulteracao_de_cada_campo_e_detectada(limpo, campo, sql_valor):
    with _conn() as conn:
        cadeia = _um(
            usuario_id="U1",
            execution_id="EXEC-1",
            ip="203.0.113.10",
            user_agent="original",
        )
        inserir(conn, cadeia)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute(f"UPDATE audit_event SET {campo} = {sql_valor} WHERE id='EV1'")
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()
        relidos = ler(conn)

    resultado = verificar_cadeia(relidos)
    assert resultado.valida is False, f"adulteração de {campo} não detectada"
    assert resultado.motivo == MotivoFalha.CONTEUDO_ALTERADO


def test_adulteracao_de_antes_e_detectada(limpo):
    with _conn() as conn:
        cadeia = _um(antes={"energia": "1"}, depois={"energia": "2"})
        inserir(conn, cadeia)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute(
            "UPDATE audit_event SET antes = %s WHERE id='EV1'",
            (para_jsonb({"energia": "999"}),),
        )
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()
        relidos = ler(conn)
    resultado = verificar_cadeia(relidos)
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.CONTEUDO_ALTERADO


def test_adulteracao_de_sequencia_e_detectada(limpo):
    with _conn() as conn:
        cadeia = construir_cadeia(
            [
                {"id": "EV1", "ocorrido_em": BASE, "acao": "CREATE",
                 "entidade_tipo": "event", "entidade_id": "E1"},
                {"id": "EV2", "ocorrido_em": BASE + timedelta(minutes=30),
                 "acao": "UPDATE", "entidade_tipo": "event", "entidade_id": "E1"},
            ]
        )
        inserir(conn, cadeia)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute("UPDATE audit_event SET sequencia=7 WHERE id='EV2'")
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()
        relidos = ler(conn)
    resultado = verificar_cadeia(relidos)
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.CONTEUDO_ALTERADO


# ------------------------------------------------- integridade da cadeia


def test_cadeia_de_tres_verifica(limpo):
    with _conn() as conn:
        cadeia = construir_cadeia(
            [
                {"id": f"EV{i}", "ocorrido_em": BASE + timedelta(minutes=30 * i),
                 "acao": "CREATE", "entidade_tipo": "event", "entidade_id": "E1"}
                for i in range(3)
            ]
        )
        inserir(conn, cadeia)
        relidos = ler(conn)
    assert verificar_cadeia(relidos).valida is True
    assert relidos[0].hash_anterior == GENESIS_HASH


def test_remocao_de_elo_do_meio_detectada(limpo):
    with _conn() as conn:
        cadeia = construir_cadeia(
            [
                {"id": f"EV{i}", "ocorrido_em": BASE + timedelta(minutes=30 * i),
                 "acao": "CREATE", "entidade_tipo": "event", "entidade_id": "E1"}
                for i in range(3)
            ]
        )
        inserir(conn, cadeia)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute("DELETE FROM audit_event WHERE id='EV1'")
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()
        relidos = ler(conn)
    resultado = verificar_cadeia(relidos)
    assert resultado.valida is False
    assert resultado.motivo in (MotivoFalha.ELO_QUEBRADO, MotivoFalha.GENESIS_INVALIDO)


def test_trigger_bloqueia_update_e_delete(limpo):
    with _conn() as conn:
        inserir(conn, _um())
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("UPDATE audit_event SET acao='X' WHERE id='EV1'")
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("DELETE FROM audit_event WHERE id='EV1'")
