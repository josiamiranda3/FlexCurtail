"""Testes de banco das correções da Fase 0.1.

Cobrem, contra PostgreSQL real:
  - 1.2 associação persistida sem observação de preço (FK íntegra, NULL aceito);
  - 1.3 hash chain verificada a partir de linhas lidas do banco;
  - 1.5 diagnóstico GNR_DIVERGENTE materializável.

Só executam com `FLEXCURTAIL_DATABASE_URL`.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from decimal import Decimal

import psycopg
import pytest

from app.domain.audit import (
    GENESIS_HASH,
    MotivoFalha,
    construir_cadeia,
    verificar_cadeia,
)
from app.domain.enums import (
    AssociationVerdict,
    DataOrigin,
    EnergyUnit,
    SubsistemaCodigo,
    ValidationSeverity,
)
from app.domain.models import (
    DiagnosticoValidacao,
    EventoAuditoria,
    RegistroEvento,
)
from app.domain.reconciliation import reconciliar_evento
from tests.guarda_destrutiva import motivo_para_pular_destrutivo

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

#: Este modulo executa `TRUNCATE ... CASCADE` em 13 tabelas — ele APAGA
#: tudo. Em 29/11/2026 apagou 26.844 reconciliacoes do banco de trabalho porque
#: a unica guarda era `skipif(not URL)`. Ver `guarda_destrutiva`.
_MOTIVO_DESTRUTIVO = motivo_para_pular_destrutivo()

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
    pytest.mark.skipif(
        _MOTIVO_DESTRUTIVO is not None,
        reason=_MOTIVO_DESTRUTIVO or "",
    ),
]

BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)
FIM = datetime(2025, 9, 1, 2, 0, tzinfo=UTC)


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
        # Segunda barreira: mesmo que alguem remova o skip, abortamos aqui,
        # antes de qualquer SQL destrutivo.
        _pular_se_nao_descartavel()
        conn.execute(
            "TRUNCATE evidence_association, reconciliation, calculation_memory, "
            "calculation, scenario, audit_event, validation_diagnostic, raw_artifact, "
            "ingestion, price_observation, event, execution, source_version "
            "CASCADE"
        )
        conn.execute(
            """
            INSERT INTO source (id, nome, tipo, url, versao, data_coleta, origem,
                                disponivel)
            VALUES ('ONS', 'ONS', 'CKAN', 'https://dados.ons.org.br', '2026.1',
                    '2025-09-01T00:00:00+00:00', 'REAL', true)
            ON CONFLICT (id) DO NOTHING
            """
        )
        conn.commit()
    return True


def _inserir_evento(conn, evento_id: str = "E1", energia: str | None = "43.2") -> None:
    conn.execute(
        """
        INSERT INTO event (id, source_id, ons_id, inicio, fim, duracao_horas,
                           energia_restringida_mwh, unidade_energia, motivo, origem,
                           versao_registro)
        VALUES (%s, 'ONS', 'CJU_MAPLN', %s, %s, 0.5, %s, 'MWh', 'CNF', 'REAL', 1)
        """,
        (evento_id, BASE, FIM, Decimal(energia) if energia is not None else None),
    )


def _inserir_preco(conn, preco_id: str = "O1", preco: str = "194.82") -> None:
    conn.execute(
        """
        INSERT INTO price_observation (id, source_id, submercado, subsistema_codigo,
            tipo_preco, inicio, fim, duracao_horas, preco, unidade_preco, origem,
            versao_registro)
        VALUES (%s, 'ONS', 'NE', 'NE', 'CMO', %s, %s, 0.5, %s, 'BRL/MWh', 'REAL', 1)
        """,
        (preco_id, BASE, FIM, Decimal(preco)),
    )


# ----------------------------------------------------------- 1.2 no banco


def test_persiste_no_match_sem_preco(limpo):
    """NO_MATCH com price_observation_id NULL é aceito pela FK."""
    with _conn() as conn:
        _inserir_evento(conn)
        conn.execute(
            """
            INSERT INTO reconciliation (id, event_id, price_observation_id, veredito,
                confianca, regra, regra_versao, justificativa, origem)
            VALUES ('R_NO_MATCH', 'E1', NULL, 'NO_MATCH', 'LOW', 'R1-R5', '2026.1',
                    'sem correspondência', 'REAL')
            """
        )
        valor = conn.execute(
            "SELECT price_observation_id FROM reconciliation WHERE id='R_NO_MATCH'"
        ).fetchone()[0]
        conn.commit()
    assert valor is None


@pytest.mark.parametrize(
    "veredito",
    ["INSUFFICIENT_INFORMATION", "SYNTHETIC"],
)
def test_persiste_outros_vereditos_sem_preco(limpo, veredito):
    with _conn() as conn:
        _inserir_evento(conn)
        conn.execute(
            """
            INSERT INTO reconciliation (id, event_id, price_observation_id, veredito,
                confianca, regra, regra_versao, justificativa, origem)
            VALUES (%s, 'E1', NULL, %s, 'LOW', 'R1-R5', '2026.1', 'teste', 'REAL')
            """,
            (f"R_{veredito}", veredito),
        )
        conn.commit()


def test_associated_sem_preco_rejeitado_pela_constraint(limpo):
    """A regra de negócio está no banco, não só no Python."""
    with _conn() as conn:
        _inserir_evento(conn)
        conn.commit()
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute(
                """
                    INSERT INTO reconciliation (id, event_id, price_observation_id,
                        veredito, confianca, regra, regra_versao, justificativa, origem)
                    VALUES ('R_BAD', 'E1', NULL, 'ASSOCIATED', 'HIGH', 'R1-R5',
                            '2026.1', 'teste', 'REAL')
                    """
            )


def test_associated_com_preco_aceito(limpo):
    with _conn() as conn:
        _inserir_evento(conn)
        _inserir_preco(conn)
        conn.execute(
            """
            INSERT INTO reconciliation (id, event_id, price_observation_id, veredito,
                confianca, regra, regra_versao, justificativa, origem)
            VALUES ('R_OK', 'E1', 'O1', 'ASSOCIATED', 'HIGH', 'R1-R5', '2026.1',
                    'ok', 'REAL')
            """
        )
        conn.commit()


def test_fk_impede_preco_inexistente(limpo):
    with _conn() as conn:
        _inserir_evento(conn)
        conn.commit()
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute(
                """
                    INSERT INTO reconciliation (id, event_id, price_observation_id,
                        veredito, confianca, regra, regra_versao, justificativa, origem)
                    VALUES ('R_FK', 'E1', 'NAO_EXISTE', 'INCOMPATIBLE', 'LOW',
                            'R1-R5', '2026.1', 'teste', 'REAL')
                    """
            )


def test_string_vazia_e_normalizada_para_null(limpo):
    """A migração 0010 converte legado '' em NULL antes de validar."""
    with _conn() as conn:
        _inserir_evento(conn)
        conn.commit()
        with (
            pytest.raises(
                (psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)
            ),
            conn.transaction(),
        ):
            conn.execute(
                """
                INSERT INTO reconciliation (id, event_id, price_observation_id,
                    veredito, confianca, regra, regra_versao, justificativa, origem)
                VALUES ('R_EMPTY', 'E1', '', 'INCOMPATIBLE', 'LOW', 'R1-R5',
                        '2026.1', 'teste', 'REAL')
                """
            )


# ----------------------------------------------------------- 1.3 no banco


def test_hash_chain_lida_do_banco_verifica(limpo):
    """A cadeia gravada e relida do banco continua verificável.

    Fase 0.2: este teste antes lia apenas 9 colunas (omitindo user_id,
    execution_id, ip e user_agent) e reconstruía o evento com sequencia=0. Isso
    produzia payload diferente do autenticado e um FALSO positivo de adulteração.
    Agora a recuperação usa o leitor canônico de `test_fase02_db`, que traz todas
    as colunas autenticadas e a sequência persistida.
    """
    from tests.test_fase02_db import inserir as inserir_canonico
    from tests.test_fase02_db import ler as ler_canonico

    cadeia = construir_cadeia(
        [
            {
                "id": "EV1",
                "ocorrido_em": BASE,
                "acao": "CREATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
                "depois": {"energia": "43.2"},
            },
            {
                "id": "EV2",
                "ocorrido_em": FIM,
                "acao": "UPDATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
                "antes": {"energia": "43.2"},
                "depois": {"energia": "44.0"},
            },
        ]
    )
    with _conn() as conn:
        inserir_canonico(conn, cadeia)
        relida = ler_canonico(conn)

    resultado = verificar_cadeia(relida)
    assert resultado.valida is True, resultado
    assert resultado.total_eventos == 2
    assert [e.hash_atual for e in relida] == [e.hash_atual for e in cadeia]


def test_hash_chain_do_banco_detecta_adulteracao_sql(limpo):
    """Alteração feita por SQL direto é detectada na releitura.

    O trigger bloqueia UPDATE, então a adulteração é feita desabilitando-o
    (`ALTER TABLE ... DISABLE TRIGGER`), que é justamente o cenário de atacante
    com privilégio — exatamente o que a hash chain existe para cobrir.
    """
    cadeia = construir_cadeia(
        [
            {
                "id": "EV1",
                "ocorrido_em": BASE,
                "acao": "CREATE",
                "entidade_tipo": "event",
                "entidade_id": "E1",
            }
        ]
    )
    with _conn() as conn:
        for ev in cadeia:
            conn.execute(
                """
                INSERT INTO audit_event (id, ocorrido_em, acao, entidade_tipo,
                    entidade_id, hash_anterior, hash_atual)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    ev.evento_id, ev.ocorrido_em, ev.acao, ev.entidade_tipo,
                    ev.entidade_id, ev.hash_anterior, ev.hash_atual,
                ),
            )
        conn.commit()

        # Desabilita o trigger (privilégio de superusuário) e adultera.
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute("UPDATE audit_event SET acao='TAMPERED' WHERE id='EV1'")
        conn.commit()
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        conn.commit()

        linha = conn.execute(
            "SELECT id, ocorrido_em, acao, entidade_tipo, entidade_id, hash_anterior, "
            "hash_atual FROM audit_event WHERE id='EV1'"
        ).fetchone()

    relido = EventoAuditoria(
        evento_id=linha[0], ocorrido_em=linha[1], acao=linha[2],
        entidade_tipo=linha[3], entidade_id=linha[4],
        hash_anterior=linha[5], hash_atual=linha[6],
    )
    resultado = verificar_cadeia([relido])
    assert resultado.valida is False
    assert resultado.motivo == MotivoFalha.CONTEUDO_ALTERADO


def test_trigger_continua_bloqueando_update(limpo):
    """Preservado da Fase 0: append-only no banco."""
    cadeia = construir_cadeia(
        [{"id": "EV1", "ocorrido_em": BASE, "acao": "CREATE",
          "entidade_tipo": "event", "entidade_id": "E1"}]
    )
    with _conn() as conn:
        ev = cadeia[0]
        conn.execute(
            """
            INSERT INTO audit_event (id, ocorrido_em, acao, entidade_tipo, entidade_id,
                hash_anterior, hash_atual)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (ev.evento_id, ev.ocorrido_em, ev.acao, ev.entidade_tipo,
             ev.entidade_id, ev.hash_anterior, ev.hash_atual),
        )
        conn.commit()
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("UPDATE audit_event SET acao='X' WHERE id='EV1'")
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("DELETE FROM audit_event WHERE id='EV1'")


def test_genesis_hash_no_primeiro_evento(limpo):
    cadeia = construir_cadeia(
        [{"id": "EV1", "ocorrido_em": BASE, "acao": "CREATE",
          "entidade_tipo": "event", "entidade_id": "E1"}]
    )
    with _conn() as conn:
        ev = cadeia[0]
        conn.execute(
            """
            INSERT INTO audit_event (id, ocorrido_em, acao, entidade_tipo, entidade_id,
                hash_anterior, hash_atual)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (ev.evento_id, ev.ocorrido_em, ev.acao, ev.entidade_tipo,
             ev.entidade_id, ev.hash_anterior, ev.hash_atual),
        )
        conn.commit()
        valor = conn.execute(
            "SELECT hash_anterior FROM audit_event WHERE id='EV1'"
        ).fetchone()[0]
    assert valor == GENESIS_HASH


# ----------------------------------------------------------- 1.5 no banco


def test_diagnostico_gnr_divergente_persistido(limpo):
    """O diagnóstico GNR_DIVERGENTE é materializável e persistível."""
    evento = RegistroEvento(
        "E1", "ONS", "CJU_MAPLN", BASE, FIM, Decimal("25"), EnergyUnit.MWH,
        "CNF", DataOrigin.REAL,
        subsistema_codigo=SubsistemaCodigo.NE,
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
        mensagem=f"divergência de {evento.divergencia_gnra_mwh} MWh",
        campo="gnra_fonte_mwh",
    )

    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO ingestion (id, source_id, dataset, modo, estado, iniciado_em)
            VALUES ('I1', 'ONS', 'restricao_coff_eolica', 'IDEMPOTENT', 'COMPLETED', %s)
            """,
            (BASE,),
        )
        conn.execute(
            """
            INSERT INTO validation_diagnostic (id, ingestion_id, entidade, campo, codigo,
                severidade, mensagem)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                diagnostico.diagnostico_id, diagnostico.ingestion_id,
                diagnostico.entidade, diagnostico.campo, diagnostico.codigo,
                diagnostico.severidade.value, diagnostico.mensagem,
            ),
        )
        conn.commit()
        codigo, severidade = conn.execute(
            "SELECT codigo, severidade FROM validation_diagnostic WHERE id='D1'"
        ).fetchone()

    assert codigo == "GNR_DIVERGENTE"
    assert severidade == "WARNING"


# ----------------------------------------------------------- integração ponta a ponta


def test_reconciliacao_real_persistida_sem_preco(limpo):
    """Motor + domínio + banco no fluxo que antes quebrava."""
    evento = RegistroEvento(
        "E1", "ONS", "CJU_MAPLN", BASE, FIM, Decimal("43.2"), EnergyUnit.MWH,
        "CNF", DataOrigin.REAL,
        subsistema_codigo=SubsistemaCodigo.NE,
    )
    resultado = reconciliar_evento(evento, [])
    assert resultado.veredito is AssociationVerdict.NO_MATCH

    entidade = resultado.para_entidade(evento=evento, associacao_id="REC-E2E")
    assert entidade.observacao_id is None

    with _conn() as conn:
        _inserir_evento(conn)
        conn.execute(
            """
            INSERT INTO reconciliation (id, event_id, price_observation_id, veredito,
                confianca, regra, regra_versao, justificativa, origem)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                entidade.associacao_id,
                entidade.evento_id,
                entidade.observacao_id,
                entidade.veredito.value,
                entidade.confianca.value,
                entidade.regra,
                entidade.regra_versao,
                entidade.justificativa,
                entidade.origem.value,
            ),
        )
        conn.commit()
        persistido = conn.execute(
            "SELECT price_observation_id, veredito FROM reconciliation WHERE id='REC-E2E'"
        ).fetchone()

    assert persistido[0] is None
    assert persistido[1] == "NO_MATCH"
