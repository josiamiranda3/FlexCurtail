"""Prova de que a correção C1 vale no BANCO, não apenas no domínio.

Executa INSERTs reais contra o PostgreSQL de teste e verifica:
  1. preço negativo é ACEITO (o CHECK foi removido em 0003);
  2. preço zero é ACEITO;
  3. preço positivo é ACEITO;
  4. energia negativa continua REJEITADA;
  5. veredito ASSOCIATED sem preço é REJEITADO;
  6. tipo de preço inválido é REJEITADO;
  7. UPDATE em audit_event é REJEITADO pelo trigger append-only.

Uso: python scripts/verify_c1_and_constraints.py
Lê FLEXCURTAIL_DATABASE_URL.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _RAIZ not in sys.path:
    sys.path.insert(0, _RAIZ)

from app.core.guarda_ambiente import exigir_ambiente_de_teste  # noqa: E402

UTC = UTC
BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)
FIM = BASE + timedelta(minutes=30)


def _url() -> str:
    url = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()
    if not url:
        print("FLEXCURTAIL_DATABASE_URL nao definida", file=sys.stderr)
        raise SystemExit(2)
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _limpar(conn: psycopg.Connection) -> None:
    conn.execute(
        "TRUNCATE evidence_association, reconciliation, calculation_memory, "
        "calculation, scenario, audit_event, validation_diagnostic, raw_artifact, "
        "ingestion, price_observation, event, execution, source_version, source, "
        '"user" CASCADE'
    )
    conn.execute(
        """
        INSERT INTO source (id, nome, tipo, url, versao, data_coleta, origem, disponivel)
        VALUES ('ONS', 'ONS', 'CKAN', 'https://dados.ons.org.br', '2026.1',
                '2025-09-01T00:00:00+00:00', 'REAL', true)
        """
    )


def _inserir_evento(conn: psycopg.Connection, evento_id: str, energia: str | None) -> None:
    conn.execute(
        """
        INSERT INTO event (id, source_id, ons_id, inicio, fim, duracao_horas,
                           energia_restringida_mwh, unidade_energia, motivo, origem,
                           versao_registro)
        VALUES (%s, 'ONS', 'CJU_MAPLN', %s, %s, 0.5, %s, 'MWh', 'CNF', 'REAL', 1)
        """,
        (evento_id, BASE, FIM, Decimal(energia) if energia is not None else None),
    )


def _inserir_preco(
    conn: psycopg.Connection,
    preco_id: str,
    preco: str | None,
    tipo: str = "CMO",
    deslocamento_min: int = 0,
) -> None:
    """Insere um preco. `deslocamento_min` evita colisao na chave natural."""
    inicio = BASE + timedelta(minutes=deslocamento_min)
    fim = inicio + timedelta(minutes=30)
    conn.execute(
        """
        INSERT INTO price_observation (id, source_id, submercado, subsistema_codigo,
                                       tipo_preco, inicio, fim, duracao_horas, preco,
                                       unidade_preco, origem, versao_registro)
        VALUES (%s, 'ONS', 'NE', 'NE', %s, %s, %s, 0.5, %s, 'BRL/MWh', 'REAL', 1)
        """,
        (preco_id, tipo, inicio, fim, Decimal(preco) if preco is not None else None),
    )


def main() -> int:
    # O script apaga linhas de audit_event para exercitar constraints.
    # Em producao isso destruiria a trilha; a guarda exige ambiente de teste.
    exigir_ambiente_de_teste("exercitar constraints apagando audit_event")
    resultados: list[tuple[str, bool, str]] = []

    def check(nome: str, ok: bool, detalhe: str = "") -> None:
        resultados.append((nome, ok, detalhe))
        print(f"[{'PASS' if ok else 'FAIL'}] {nome} {detalhe}")

    with psycopg.connect(_url(), autocommit=False) as conn:
        _limpar(conn)
        _inserir_evento(conn, "E1", "43.2")

        # 1-3: precos finitos, incluindo negativo e zero
        aceitos = True
        detalhe = ""
        for i, (pid, valor) in enumerate(
            (("O_NEG", "-39.24"), ("O_ZERO", "0"), ("O_POS", "194.82"))
        ):
            try:
                with conn.transaction():
                    _inserir_preco(conn, pid, valor, deslocamento_min=i * 30)
            except Exception as exc:  # noqa: BLE001
                aceitos = False
                detalhe = f"{pid}={valor} rejeitado: {exc}"
        check("preco negativo, zero e positivo ACEITOS", aceitos, detalhe)

        # 4: energia negativa continua rejeitada
        rejeitou = False
        try:
            with conn.transaction():
                _inserir_evento(conn, "E_NEG", "-1")
        except Exception:  # noqa: BLE001
            rejeitou = True
        check("energia negativa REJEITADA", rejeitou)

        # 5: ASSOCIATED sem preco
        rejeitou = False
        try:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO reconciliation (id, event_id, price_observation_id,
                        veredito, confianca, regra, regra_versao, justificativa, origem)
                    VALUES ('R1', 'E1', NULL, 'ASSOCIATED', 'HIGH', 'R1-R5', '2026.1',
                            'teste', 'REAL')
                    """
                )
        except Exception:  # noqa: BLE001
            rejeitou = True
        check("ASSOCIATED sem preco REJEITADO", rejeitou)

        # 6: tipo de preco invalido
        rejeitou = False
        try:
            with conn.transaction():
                _inserir_preco(conn, "O_BAD", "10", tipo="XYZ")
        except Exception:  # noqa: BLE001
            rejeitou = True
        check("tipo_preco invalido REJEITADO", rejeitou)

        # 7: UPDATE em auditoria e bloqueado pelo trigger
        rejeitou = False
        try:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO audit_event (id, ocorrido_em, acao, entidade_tipo,
                        entidade_id, hash_atual)
                    VALUES ('A1', %s, 'CREATE', 'event', 'E1', %s)
                    """,
                    (BASE, "a" * 64),
                )
        except Exception as exc:  # noqa: BLE001
            check("insercao de auditoria", False, str(exc))

        try:
            with conn.transaction():
                conn.execute("UPDATE audit_event SET acao = 'TAMPER' WHERE id = 'A1'")
        except Exception:  # noqa: BLE001
            rejeitou = True
        check("UPDATE em audit_event REJEITADO (append-only)", rejeitou)

        rejeitou = False
        try:
            with conn.transaction():
                conn.execute("DELETE FROM audit_event WHERE id = 'A1'")
        except Exception:  # noqa: BLE001
            rejeitou = True
        check("DELETE em audit_event REJEITADO (append-only)", rejeitou)

        conn.rollback()

    falhas = [r for r in resultados if not r[1]]
    print()
    print(f"RESULTADO: {len(resultados) - len(falhas)}/{len(resultados)} verificacoes PASS")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
