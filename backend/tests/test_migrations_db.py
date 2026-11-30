"""Testes de integração com PostgreSQL real.

Só executam quando `FLEXCURTAIL_DATABASE_URL` define um banco local de teste.
Caso contrário são marcados como skipped — nunca mascarados como aprovados.

Cobrem o gate de migrations (§8) e o invariante de preço no banco (§4).
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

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

UTC = UTC
BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)
FIM = BASE + timedelta(minutes=30)


def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
    """.Executa um comando alembic contra a URL configurada."""
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        env={**os.environ, "FLEXCURTAIL_DATABASE_URL": URL},
        check=False,
    )


def _conn():
    import psycopg

    return psycopg.connect(URL.replace("postgresql+psycopg://", "postgresql://", 1))


@pytest.fixture(scope="module")
def banco_migrado():
    """Garante o schema no head antes dos testes e valida upgrade."""
    resultado = _alembic("upgrade", "head")
    assert resultado.returncode == 0, resultado.stderr[-3000:]
    return True


def test_migrations_aplicam_ate_head(banco_migrado):
    """A versão aplicada deve ser exatamente o head do script Alembic.

    Não fixa um identificador: consultar o head mantém o teste válido quando
    novas revisões são adicionadas.
    """
    cabecalho = _alembic("heads")
    assert cabecalho.returncode == 0, cabecalho.stderr[-2000:]
    head = cabecalho.stdout.strip().split(" ")[0]

    with _conn() as conn:
        versao = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        assert versao is not None
        assert versao[0] == head, f"banco em {versao[0]}, head é {head}"


def test_tabelas_normativas_presentes(banco_migrado):
    esperadas = {
        "source",
        "source_version",
        "ingestion",
        "raw_artifact",
        "event",
        "price_observation",
        "reconciliation",
        "evidence_association",
        "scenario",
        "calculation",
        "calculation_memory",
        "execution",
        "validation_diagnostic",
        "user",
        "audit_event",
    }
    with _conn() as conn:
        existentes = {
            r[0]
            for r in conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='public' AND table_type='BASE TABLE'"
            ).fetchall()
        }
    assert esperadas.issubset(existentes), esperadas - existentes


def test_check_de_preco_negativo_ausente(banco_migrado):
    """C1: nenhuma constraint pode referenciar sinal de `preco`."""
    with _conn() as conn:
        rows = conn.execute(
            """
            SELECT conname, pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'price_observation'::regclass AND contype = 'c'
            """
        ).fetchall()
    for nome, definicao in rows:
        assert "preco" not in nome or "nao_negativo" not in nome, (
            f"constraint de sinal encontrada: {nome} -> {definicao}"
        )


def test_preco_negativo_aceito_no_banco(banco_migrado):
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO source (id, nome, tipo, url, versao, data_coleta, origem, disponivel)
            VALUES ('T_ONS', 'T', 'CKAN', 'https://x', '1',
                    '2025-09-01T00:00:00+00:00', 'REAL', true)
            ON CONFLICT (id) DO NOTHING
            """
        )
        conn.execute(
            """
            INSERT INTO price_observation (id, source_id, submercado, subsistema_codigo,
                tipo_preco, inicio, fim, duracao_horas, preco, unidade_preco,
                origem, versao_registro)
            VALUES ('T_NEG', 'T_ONS', 'NE', 'NE', 'CMO', %s, %s, 0.5, %s,
                    'BRL/MWh', 'REAL', 1)
            ON CONFLICT (id) DO NOTHING
            """,
            (BASE, FIM, Decimal("-39.24")),
        )
        valor = conn.execute(
            "SELECT preco FROM price_observation WHERE id = 'T_NEG'"
        ).fetchone()[0]
        conn.rollback()
    assert valor == Decimal("-39.240000")


def test_energia_negativa_rejeitada_no_banco(banco_migrado):
    import psycopg

    with _conn() as conn, pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute(
            """
                    INSERT INTO event (id, source_id, ons_id, inicio, fim,
                        duracao_horas, energia_restringida_mwh, unidade_energia,
                        motivo, origem, versao_registro)
                    VALUES ('T_EV_NEG', 'ONS', 'X', %s, %s, 0.5, %s, 'MWh',
                            'CNF', 'REAL', 1)
                    """,
            (BASE, FIM, Decimal("-1")),
        )


def test_auditoria_e_append_only_no_banco(banco_migrado):
    import psycopg

    with _conn() as conn:
        # A sequencia do audit_event vem de `nextval('audit_event_seq')`. Quando
        # um teste anterior recria o schema (downgrade base + upgrade head), a
        # sequence volta para 1 mas o banco pode ainda ter linhas de outro teste
        # — o INSERT entao falha com UniqueViolation em `sequencia`, sem nada a
        # ver com append-only.
        #
        # Sincronizar a sequence aqui e o comportamento correto de um teste que
        # insere numa tabela com coluna gerenciada por sequence. Nao altera
        # nenhuma linha existente nem desabilita trigger.
        conn.execute(
            "SELECT setval('audit_event_seq', "
            "GREATEST((SELECT COALESCE(MAX(sequencia), 0) FROM audit_event), 1), "
            "true)"
        )
        conn.execute(
            """
            INSERT INTO audit_event (id, ocorrido_em, acao, entidade_tipo, entidade_id,
                hash_atual)
            VALUES ('T_AUD', %s, 'CREATE', 'event', 'E1', %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (BASE, "a" * 64),
        )
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("UPDATE audit_event SET acao='TAMPER' WHERE id='T_AUD'")
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("DELETE FROM audit_event WHERE id='T_AUD'")
        conn.rollback()
