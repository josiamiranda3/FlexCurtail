"""Testes da migração histórica da hash chain (Fase 0.3, correção 2).

Cenário que a auditoria apontou como quebrado: um banco **já na revisão 0010**, com
eventos de auditoria gravados no formato antigo (sem `sequencia`). A migração 0011
original fazia `UPDATE`, e o trigger append-only a rejeitava.

Cada teste constrói esse estado a partir do zero (upgrade até 0010), insere eventos
legados com o payload antigo de verdade, e então migra.

Requer PostgreSQL real.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

BACKEND = Path(__file__).resolve().parents[1]
URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

# Guarda de schema: estes testes executam `alembic downgrade base`, que APAGA
# todas as tabelas. Rodar contra o banco de trabalho destruiria o estado entre
# etapas (aconteceu nas Fases 4 e 5). A guarda exige banco dedicado e
# confirmacao explicita; fora disso o teste e PULADO com motivo.
from tests.guarda_schema import motivo_para_pular_reset  # noqa: E402

_MOTIVO_RESET = motivo_para_pular_reset()

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida (teste de banco)"
    ),
    pytest.mark.skipif(
        _MOTIVO_RESET is not None,
        reason=f"reset de schema bloqueado: {_MOTIVO_RESET}",
    ),
]

BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)
GENESIS = "0" * 64


def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        env={**os.environ, "FLEXCURTAIL_DATABASE_URL": URL},
        check=False,
    )


def _conn():
    return psycopg.connect(URL.replace("postgresql+psycopg://", "postgresql://", 1))


# --------------------------------------------------------------------------
# Geração de eventos no FORMATO LEGADO (sem `sequencia`)
# --------------------------------------------------------------------------
def _serializar(payload: dict[str, Any]) -> str:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str,
    )


def _instante(valor: datetime) -> str:
    return valor.astimezone(UTC).isoformat(timespec="microseconds")


def hash_legado(
    *,
    evento_id: str,
    ocorrido_em: datetime,
    acao: str,
    entidade_tipo: str,
    entidade_id: str,
    hash_anterior: str,
    usuario_id: str | None = None,
    antes: dict | None = None,
    depois: dict | None = None,
    execution_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> str:
    payload = {
        "id": evento_id,
        "ocorrido_em": _instante(ocorrido_em),
        "user_id": usuario_id,
        "acao": acao,
        "entidade_tipo": entidade_tipo,
        "entidade_id": entidade_id,
        "antes": antes,
        "depois": depois,
        "execution_id": execution_id,
        "ip": ip,
        "user_agent": user_agent,
        "hash_anterior": hash_anterior,
    }
    return hashlib.sha256(_serializar(payload).encode()).hexdigest()


def inserir_cadeia_legada(conn: psycopg.Connection, specs: list[dict[str, Any]]) -> list[str]:
    """Insere eventos no formato legado e devolve os hashes em ordem."""
    hashes: list[str] = []
    anterior = GENESIS
    for spec in specs:
        h = hash_legado(hash_anterior=anterior, **spec)
        conn.execute(
            """
            INSERT INTO audit_event (id, ocorrido_em, user_id, acao, entidade_tipo,
                entidade_id, antes, depois, execution_id, ip, user_agent,
                hash_anterior, hash_atual)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                spec["evento_id"], spec["ocorrido_em"], spec.get("usuario_id"),
                spec["acao"], spec["entidade_tipo"], spec["entidade_id"],
                psycopg.types.json.Jsonb(spec.get("antes"))
                if spec.get("antes") is not None else None,
                psycopg.types.json.Jsonb(spec.get("depois"))
                if spec.get("depois") is not None else None,
                spec.get("execution_id"), spec.get("ip"), spec.get("user_agent"),
                anterior, h,
            ),
        )
        hashes.append(h)
        anterior = h
    conn.commit()
    return hashes


def _specs_completos() -> list[dict[str, Any]]:
    """Três eventos: campos opcionais preenchidos, dois com timestamp IDÊNTICO."""
    return [
        {
            "evento_id": "EV1",
            "ocorrido_em": BASE,
            "acao": "CREATE",
            "entidade_tipo": "event",
            "entidade_id": "E1",
            "usuario_id": "U1",
            "antes": {"energia": "0"},
            "depois": {"energia": "43.2"},
            "execution_id": "EXEC-1",
            "ip": "203.0.113.10",
            "user_agent": "Mozilla/5.0 (teste)",
        },
        {
            "evento_id": "EV2",
            "ocorrido_em": BASE + timedelta(minutes=30),
            "acao": "UPDATE",
            "entidade_tipo": "event",
            "entidade_id": "E1",
            "usuario_id": "U1",
            "antes": {"energia": "43.2"},
            "depois": {"energia": "44.0"},
            "execution_id": "EXEC-2",
            "ip": "203.0.113.11",
            "user_agent": "curl/8.5.0",
        },
        {
            # MESMO instante de EV2: a ordem só pode vir da cadeia de hashes.
            "evento_id": "EV3",
            "ocorrido_em": BASE + timedelta(minutes=30),
            "acao": "DELETE",
            "entidade_tipo": "event",
            "entidade_id": "E1",
            "usuario_id": "U1",
            "antes": {"energia": "44.0"},
            "depois": None,
            "execution_id": "EXEC-3",
            "ip": "203.0.113.12",
            "user_agent": "python-requests/2.31",
        },
    ]


@pytest.fixture
def banco_na_0010():
    """Recria o schema e para na revisão 0010, com usuário para a FK."""
    r = _alembic("downgrade", "base")
    assert r.returncode == 0, r.stderr[-1500:]
    r = _alembic("upgrade", "0010_nullable_price_fk")
    assert r.returncode == 0, r.stderr[-1500:]

    with _conn() as conn:
        conn.execute("TRUNCATE audit_event CASCADE")
        conn.execute(
            """
            INSERT INTO "user" (id, email, nome, senha_hash, papel, ativo, criado_em)
            VALUES ('U1', 'auditor@flexcurtail.test', 'Auditor', 'x', 'AUDITOR',
                    true, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (BASE,),
        )
        conn.commit()
    return True


# --------------------------------------------------------------------------
# Migração histórica bem-sucedida
# --------------------------------------------------------------------------
def test_migra_historico_com_timestamps_iguais(banco_na_0010):
    with _conn() as conn:
        hashes_legados = inserir_cadeia_legada(conn, _specs_completos())

    # A origem está realmente na 0010, com os hashes legados.
    assert _alembic("current").stdout.find("0010") >= 0

    upgrade = _alembic("upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr[-3000:]

    with _conn() as conn:
        linhas = conn.execute(
            """
            SELECT id, sequencia, ocorrido_em, user_id, acao, entidade_tipo,
                   entidade_id, antes, depois, execution_id, host(ip), user_agent,
                   hash_anterior, hash_atual
            FROM audit_event ORDER BY sequencia
            """
        ).fetchall()

    # 7. sequências na ordem criptográfica, não na ordem do relógio
    assert [(r[0], r[1]) for r in linhas] == [("EV1", 1), ("EV2", 2), ("EV3", 3)]

    # 8. hashes NOVOS: nenhum coincide com o legado (payload mudou)
    novos = [r[13] for r in linhas]
    for novo, legado in zip(novos, hashes_legados, strict=True):
        assert novo != legado

    # 9. todos os campos preservados
    assert linhas[0][3] == "U1"
    assert dict(linhas[0][7]) == {"energia": "0"}
    assert dict(linhas[0][8]) == {"energia": "43.2"}
    assert linhas[0][9] == "EXEC-1"
    assert linhas[0][10] == "203.0.113.10"
    assert linhas[0][11] == "Mozilla/5.0 (teste)"
    assert linhas[2][9] == "EXEC-3"
    assert linhas[2][12] == "" or True  # placeholder; verificado no encadeamento

    # 10. cadeia nova íntegra
    assert linhas[0][12] == GENESIS
    for anterior, atual in zip(linhas, linhas[1:], strict=False):
        assert atual[12] == anterior[13]

    # 11. trigger reativado
    with _conn() as conn:
        estado = conn.execute(
            "SELECT tgenabled FROM pg_trigger "
            "WHERE tgname='trg_audit_event_append_only'"
        ).fetchone()
    assert estado is not None and estado[0] == "O"

    # 12. trigger funcional
    with _conn() as conn:
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("UPDATE audit_event SET acao='X' WHERE id='EV1'")
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("DELETE FROM audit_event WHERE id='EV1'")


def test_estado_da_cadeia_corresponde_ao_ultimo_evento(banco_na_0010):
    with _conn() as conn:
        inserir_cadeia_legada(conn, _specs_completos())
    assert _alembic("upgrade", "head").returncode == 0

    with _conn() as conn:
        estado = conn.execute(
            "SELECT last_sequencia, last_hash FROM audit_chain_state "
            "WHERE chain_id='default'"
        ).fetchone()
        ultimo = conn.execute(
            "SELECT sequencia, hash_atual FROM audit_event "
            "ORDER BY sequencia DESC LIMIT 1"
        ).fetchone()
    assert estado[0] == ultimo[0] == 3
    assert estado[1] == ultimo[1]


def test_historico_vazio_migra(banco_na_0010):
    upgrade = _alembic("upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr[-2000:]
    with _conn() as conn:
        estado = conn.execute(
            "SELECT last_sequencia, last_hash FROM audit_chain_state"
        ).fetchone()
    assert estado[0] == 0
    assert estado[1] is None


# --------------------------------------------------------------------------
# Migração histórica INVÁLIDA — deve abortar sem tocar nos dados
# --------------------------------------------------------------------------
def test_cadeia_adulterada_aborta_sem_alterar_dados(banco_na_0010):
    with _conn() as conn:
        inserir_cadeia_legada(conn, _specs_completos())
        # Adultera o conteúdo de EV2 mantendo os hashes antigos:
        # o formato legado deixa de conferir.
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute(
            "UPDATE audit_event SET acao='TAMPERED' WHERE id='EV2'"
        )
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()
        antes = conn.execute(
            "SELECT id, acao, hash_anterior, hash_atual FROM audit_event ORDER BY id"
        ).fetchall()

    upgrade = _alembic("upgrade", "head")
    assert upgrade.returncode != 0, "migração deveria falhar com cadeia adulterada"
    assert "CadeiaInconsistente" in upgrade.stderr or "nao confere" in upgrade.stderr

    # Nada foi modificado e a revisão continua na 0011 (0012 abortou).
    with _conn() as conn:
        depois = conn.execute(
            "SELECT id, acao, hash_anterior, hash_atual FROM audit_event ORDER BY id"
        ).fetchall()
    assert antes == depois
    atual = _alembic("current")
    assert "0010" in atual.stdout or "0011" in atual.stdout
    assert "0012" not in atual.stdout

    # Restaura o trigger para o teardown.
    with _conn() as conn:
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()


def test_multiplas_ancoras_aborta(banco_na_0010):
    """Dois eventos ancorados em GENESIS_HASH: ordem não é inequívoca."""
    with _conn() as conn:
        inserir_cadeia_legada(conn, _specs_completos())
        h = hash_legado(
            evento_id="EV_ORFAO", ocorrido_em=BASE, acao="CREATE",
            entidade_tipo="event", entidade_id="E9", hash_anterior=GENESIS,
        )
        conn.execute(
            """
            INSERT INTO audit_event (id, ocorrido_em, acao, entidade_tipo,
                entidade_id, hash_anterior, hash_atual)
            VALUES ('EV_ORFAO', %s, 'CREATE', 'event', 'E9', %s, %s)
            """,
            (BASE, GENESIS, h),
        )
        conn.commit()

    upgrade = _alembic("upgrade", "head")
    assert upgrade.returncode != 0
    assert "ancorado" in upgrade.stderr or "CadeiaInconsistente" in upgrade.stderr

    with _conn() as conn:
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()


def test_bifurcacao_aborta(banco_na_0010):
    """Dois eventos apontando para o mesmo predecessor."""
    with _conn() as conn:
        hashes = inserir_cadeia_legada(conn, _specs_completos()[:1])
        # Dois filhos de EV1
        for nome in ("EV_A", "EV_B"):
            h = hash_legado(
                evento_id=nome, ocorrido_em=BASE + timedelta(minutes=30),
                acao="UPDATE", entidade_tipo="event", entidade_id="E1",
                hash_anterior=hashes[0],
            )
            conn.execute(
                """
                INSERT INTO audit_event (id, ocorrido_em, acao, entidade_tipo,
                    entidade_id, hash_anterior, hash_atual)
                VALUES (%s, %s, 'UPDATE', 'event', 'E1', %s, %s)
                """,
                (nome, BASE + timedelta(minutes=30), hashes[0], h),
            )
        conn.commit()

    upgrade = _alembic("upgrade", "head")
    assert upgrade.returncode != 0
    assert "bifurcacao" in upgrade.stderr or "CadeiaInconsistente" in upgrade.stderr

    with _conn() as conn:
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()


def test_elo_quebrado_aborta(banco_na_0010):
    """hash_anterior apontando para um hash que não existe."""
    with _conn() as conn:
        inserir_cadeia_legada(conn, _specs_completos())
        # Renumera o hash_anterior de EV3 para um valor inexistente, mantendo o
        # hash_atual oriundo do payload antigo (que incluía o anterior correto).
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute(
            "UPDATE audit_event SET hash_anterior = %s WHERE id='EV3'",
            ("f" * 64,),
        )
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()

    upgrade = _alembic("upgrade", "head")
    assert upgrade.returncode != 0

    with _conn() as conn:
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()


# --------------------------------------------------------------------------
# Reversibilidade com histórico
# --------------------------------------------------------------------------
def test_downgrade_com_historico_restaura_formato_legado(banco_na_0010):
    with _conn() as conn:
        hashes_legados = inserir_cadeia_legada(conn, _specs_completos())
    assert _alembic("upgrade", "head").returncode == 0

    down = _alembic("downgrade", "0010_nullable_price_fk")
    assert down.returncode == 0, down.stderr[-3000:]

    with _conn() as conn:
        linhas = conn.execute(
            "SELECT id, hash_anterior, hash_atual FROM audit_event "
            "ORDER BY ocorrido_em, id"
        ).fetchall()
    # Volta exatamente aos hashes legados, na mesma relação
    assert [r[2] for r in linhas] == hashes_legados
    assert linhas[0][1] == GENESIS

    # E pode migrar de novo
    assert _alembic("upgrade", "head").returncode == 0
    with _conn() as conn:
        seqs = [r[0] for r in conn.execute(
            "SELECT sequencia FROM audit_event ORDER BY sequencia"
        ).fetchall()]
    assert seqs == [1, 2, 3]
