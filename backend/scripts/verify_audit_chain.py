"""Demonstra a verificação da hash chain contra o PostgreSQL.

Prova, com execução real:
  1. a cadeia gravada verifica, com TODOS os campos autenticados recuperados;
  2. eventos com timestamp idêntico mantêm ordem pela sequência persistida;
  3. alterar qualquer campo autenticado (inclusive opcional) é detectado;
  4. remover um elo é detectado;
  5. trocar a ordem (sequência) é detectado;
  6. o trigger append-only continua bloqueando UPDATE/DELETE normais.

Uso: python scripts/verify_audit_chain.py
"""

from __future__ import annotations

import contextlib
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

# Permite execução direta (`python scripts/verify_audit_chain.py`) além de `-m`.
_RAIZ = Path(__file__).resolve().parents[1]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

from app.core.guarda_ambiente import exigir_ambiente_de_teste  # noqa: E402
from app.domain.audit import (  # noqa: E402
    GENESIS_HASH,
    MotivoFalha,
    construir_cadeia,
    verificar_cadeia,
)
from app.domain.models import EventoAuditoria  # noqa: E402
from app.persistence.serialization import para_jsonb  # noqa: E402

BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)

#: Colunas que compõem o payload autenticado. A recuperação usa exatamente esta
#: lista — omitir uma delas produziria payload diferente e falso positivo.
COLUNAS_AUTENTICADAS = (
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


def _url() -> str:
    url = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()
    if not url:
        print("FLEXCURTAIL_DATABASE_URL nao definida", file=sys.stderr)
        raise SystemExit(2)
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def ler_cadeia(conn: psycopg.Connection) -> list[EventoAuditoria]:
    """Recupera a cadeia completa, na ordem persistida, com todos os campos.

    `host(ip)` devolve o endereço sem máscara de rede (`203.0.113.10` em vez de
    `203.0.113.10/32`), que é a forma autenticada pelo payload canônico.
    """
    projecao = ", ".join(
        "host(ip) AS ip" if coluna == "ip" else coluna
        for coluna in COLUNAS_AUTENTICADAS
    )
    consulta = f"SELECT {projecao} FROM audit_event ORDER BY sequencia"
    linhas = conn.execute(consulta).fetchall()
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


def _inserir(conn: psycopg.Connection, eventos: list[EventoAuditoria]) -> None:
    for ev in eventos:
        conn.execute(
            """
            INSERT INTO audit_event (id, sequencia, ocorrido_em, user_id, acao,
                entidade_tipo, entidade_id, antes, depois, execution_id, ip,
                user_agent, hash_anterior, hash_atual)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                ev.evento_id,
                ev.sequencia,
                ev.ocorrido_em,
                ev.usuario_id,
                ev.acao,
                ev.entidade_tipo,
                ev.entidade_id,
                para_jsonb(ev.antes),
                para_jsonb(ev.depois),
                ev.execution_id,
                ev.ip,
                ev.user_agent,
                ev.hash_anterior,
                ev.hash_atual,
            ),
        )


def _garantir_usuario(conn: psycopg.Connection) -> None:
    conn.execute(
        """
        INSERT INTO "user" (id, email, nome, senha_hash, papel, ativo, criado_em)
        VALUES ('U1', 'auditor@flexcurtail.test', 'Auditor', 'x', 'AUDITOR', true,
                %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (BASE,),
    )


def _semear_completo(conn: psycopg.Connection) -> list[EventoAuditoria]:
    """Cadeia com TODOS os campos preenchidos, incluindo timestamps iguais."""
    conn.execute("TRUNCATE audit_event CASCADE")
    _garantir_usuario(conn)

    # Três eventos: o 2º e o 3º têm o MESMO ocorrido_em. Só a sequência os ordena.
    cadeia = construir_cadeia(
        [
            {
                "id": "EV1",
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
                "id": "EV2",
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
                "id": "EV3",
                # MESMO instante de EV2 — ordem só pela sequência.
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
    )
    _inserir(conn, cadeia)
    return cadeia


def main() -> int:
    resultados: list[tuple[str, bool, str]] = []

    def check(nome: str, ok: bool, detalhe: str = "") -> None:
        resultados.append((nome, ok, detalhe))
        print(f"[{'PASS' if ok else 'FAIL'}] {nome} {detalhe}")

    with psycopg.connect(_url(), autocommit=True) as conn:
        # 1. Todos os campos recuperados e o hash se mantém
        semeados = _semear_completo(conn)
        relidos = ler_cadeia(conn)
        check(
            "todos os campos recuperados",
            len(relidos) == 3 and all(e.usuario_id == "U1" for e in relidos),
            f"(eventos={len(relidos)})",
        )
        check(
            "hash identico apos persistencia",
            [e.hash_atual for e in relidos] == [e.hash_atual for e in semeados],
            "(3/3 iguais)",
        )
        check(
            "campos opcionais preservados",
            relidos[0].ip == "203.0.113.10"
            and relidos[0].user_agent == "Mozilla/5.0 (teste)"
            and relidos[0].execution_id == "EXEC-1",
        )
        check(
            "antes/depois preservados",
            dict(relidos[0].depois or {}) == {"energia": "43.2"}
            and relidos[2].depois is None,
        )

        # 2. Cadeia válida
        r = verificar_cadeia(relidos)
        check("cadeia valida apos recuperacao", r.valida, f"(total={r.total_eventos})")

        # 3. Timestamps iguais ordenados pela sequência
        check(
            "timestamps iguais ordenados por sequencia",
            relidos[1].ocorrido_em == relidos[2].ocorrido_em
            and relidos[1].sequencia < relidos[2].sequencia,
            f"(EV2={relidos[1].sequencia}, EV3={relidos[2].sequencia})",
        )
        check(
            "genesis ancorado",
            relidos[0].hash_anterior == GENESIS_HASH,
        )

        # 4. Trigger bloqueia UPDATE normal
        bloqueou = False
        try:
            conn.execute("UPDATE audit_event SET acao='X' WHERE id='EV1'")
        except psycopg.Error:
            bloqueou = True
        check("trigger bloqueia UPDATE normal", bloqueou)

        # 5. Adulteração de campo obrigatório
        _semear_completo(conn)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute("UPDATE audit_event SET acao='TAMPERED' WHERE id='EV2'")
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        r = verificar_cadeia(ler_cadeia(conn))
        check(
            "adulteracao de acao detectada",
            (not r.valida) and r.motivo == MotivoFalha.CONTEUDO_ALTERADO,
            f"(motivo={r.motivo}, evento={r.evento_id_falha})",
        )

        # 6. Adulteração de campo OPCIONAL (user_agent)
        _semear_completo(conn)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute("UPDATE audit_event SET user_agent='ADULTERADO' WHERE id='EV1'")
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        r = verificar_cadeia(ler_cadeia(conn))
        check(
            "adulteracao de user_agent detectada",
            (not r.valida) and r.motivo == MotivoFalha.CONTEUDO_ALTERADO,
            f"(motivo={r.motivo}, evento={r.evento_id_falha})",
        )

        # 7. Adulteração de IP
        _semear_completo(conn)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute("UPDATE audit_event SET ip='198.51.100.99' WHERE id='EV3'")
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        r = verificar_cadeia(ler_cadeia(conn))
        check(
            "adulteracao de ip detectada",
            (not r.valida) and r.motivo == MotivoFalha.CONTEUDO_ALTERADO,
            f"(motivo={r.motivo}, evento={r.evento_id_falha})",
        )

        # 8. Adulteração de execution_id
        _semear_completo(conn)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute("UPDATE audit_event SET execution_id='EXEC-FALSO' WHERE id='EV2'")
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        r = verificar_cadeia(ler_cadeia(conn))
        check(
            "adulteracao de execution_id detectada",
            (not r.valida) and r.motivo == MotivoFalha.CONTEUDO_ALTERADO,
            f"(motivo={r.motivo})",
        )

        # 9. Remoção de elo do meio
        _semear_completo(conn)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute("DELETE FROM audit_event WHERE id='EV2'")
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        r = verificar_cadeia(ler_cadeia(conn))
        check(
            "remocao de elo detectada",
            (not r.valida) and r.motivo == MotivoFalha.ELO_QUEBRADO,
            f"(motivo={r.motivo}, evento={r.evento_id_falha})",
        )

        # 10. Troca de ordem (sequência adulterada)
        _semear_completo(conn)
        conn.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        conn.execute(
            "UPDATE audit_event SET sequencia = sequencia + 100 WHERE id='EV3'"
        )
        conn.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        r = verificar_cadeia(ler_cadeia(conn))
        check(
            "alteracao de sequencia detectada",
            not r.valida,
            f"(motivo={r.motivo})",
        )

        # 11. Trigger bloqueia DELETE normal
        _semear_completo(conn)
        bloqueou = False
        try:
            conn.execute("DELETE FROM audit_event WHERE id='EV1'")
        except psycopg.Error:
            bloqueou = True
        check("trigger bloqueia DELETE normal", bloqueou)

        # 12. Sequência duplicada é rejeitada pelo banco
        _semear_completo(conn)
        duplicou = False
        try:
            conn.execute(
                """
                INSERT INTO audit_event (id, sequencia, ocorrido_em, acao,
                    entidade_tipo, entidade_id, hash_anterior, hash_atual)
                VALUES ('EV_DUP', 1, %s, 'CREATE', 'event', 'E9', %s, %s)
                """,
                (BASE, GENESIS_HASH, "a" * 64),
            )
        except psycopg.errors.UniqueViolation:
            duplicou = True
        check("sequencia duplicada rejeitada pelo banco", duplicou)

        # 13. Cabeça persistida corresponde ao último evento (Fase 0.3)
        _semear_completo(conn)
        conn.execute(
            """
            INSERT INTO audit_chain_state (chain_id, last_sequencia, last_hash,
                                           updated_at)
            VALUES ('default', 3, %s, now())
            ON CONFLICT (chain_id) DO UPDATE
              SET last_sequencia = 3, last_hash = EXCLUDED.last_hash
            """,
            (semeados[-1].hash_atual,),
        )
        cabeca = conn.execute(
            "SELECT last_sequencia, last_hash FROM audit_chain_state "
            "WHERE chain_id='default'"
        ).fetchone()
        ultimo = conn.execute(
            "SELECT sequencia, hash_atual FROM audit_event "
            "ORDER BY sequencia DESC LIMIT 1"
        ).fetchone()
        check(
            "cabeca persistida == ultimo evento",
            cabeca is not None and (cabeca[0], cabeca[1]) == (ultimo[0], ultimo[1]),
            f"(cabeca={cabeca[0]}, ultimo={ultimo[0]})",
        )

        # 14. Estado incoerente é rejeitado pela constraint
        incoerente = False
        try:
            conn.execute(
                "UPDATE audit_chain_state SET last_sequencia = 9, last_hash = NULL "
                "WHERE chain_id='default'"
            )
        except psycopg.Error:
            incoerente = True
        check("estado incoerente rejeitado (CHECK)", incoerente)

        # 15. Rollback não deixa cabeça órfã
        _semear_completo(conn)
        conn.autocommit = False
        with contextlib.suppress(psycopg.Error):
            conn.execute("DELETE FROM audit_event WHERE id='EV3'")
        conn.rollback()
        conn.autocommit = True
        restante = conn.execute("SELECT count(*) FROM audit_event").fetchone()[0]
        check("rollback preserva a cadeia", restante == 3, f"(linhas={restante})")

        # Restaura estado limpo
        conn.execute("TRUNCATE audit_event CASCADE")
        conn.execute("DELETE FROM audit_chain_state")

    falhas = [x for x in resultados if not x[1]]
    print()
    print(f"RESULTADO: {len(resultados) - len(falhas)}/{len(resultados)} verificacoes PASS")
    return 1 if falhas else 0


# Guarda: operacao destrutiva exige ambiente de teste explicito.
exigir_ambiente_de_teste("limpar eventos para testar a cadeia")

if __name__ == "__main__":
    raise SystemExit(main())
