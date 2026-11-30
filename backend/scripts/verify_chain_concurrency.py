"""Evidência de concorrência real da hash chain (Fase 0.3).

Executa cenários com conexões e transações independentes contra PostgreSQL real e
imprime o resultado observado. Complementa os testes de `test_fase03_concurrency.py`
com números explícitos (conexões, registros, tempos).

Uso: python scripts/verify_chain_concurrency.py
"""

from __future__ import annotations

import os
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

_RAIZ = Path(__file__).resolve().parents[1]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

from app.domain.audit import GENESIS_HASH, verificar_cadeia  # noqa: E402
from app.domain.models import EventoAuditoria  # noqa: E402
from app.persistence.audit_chain import (  # noqa: E402
    garantir_estado_inicial,
    ler_cabeca,
    registrar_evento,
    verificar_cabeca,
)

BASE = datetime(2025, 9, 1, 1, 30, tzinfo=UTC)


def _url() -> str:
    url = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()
    if not url:
        print("FLEXCURTAIL_DATABASE_URL nao definida", file=sys.stderr)
        raise SystemExit(2)
    return url


def _ler(sessoes) -> list[EventoAuditoria]:
    with sessoes() as s:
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


def main() -> int:
    resultados: list[tuple[str, bool, str]] = []

    def check(nome: str, ok: bool, detalhe: str = "") -> None:
        resultados.append((nome, ok, detalhe))
        print(f"[{'PASS' if ok else 'FAIL'}] {nome} {detalhe}")

    engine = create_engine(_url(), pool_size=30, max_overflow=10, future=True)
    sessoes = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with sessoes() as s:
        s.execute(text("TRUNCATE audit_event CASCADE"))
        s.execute(text("DELETE FROM audit_chain_state"))
        s.commit()
        garantir_estado_inicial(s)
        s.commit()

    # ---- Cenário A: 10 conexões simultâneas ------------------------------
    def concorrente(quantidade: int, rotulo: str) -> None:
        erros: list[BaseException] = []
        barreira = threading.Barrier(quantidade)

        def trabalho(i: int) -> None:
            try:
                with sessoes() as s:
                    barreira.wait(timeout=60)
                    registrar_evento(
                        s,
                        evento_id=f"{rotulo}-{i:03d}",
                        ocorrido_em=BASE + timedelta(seconds=i),
                        acao="CREATE",
                        entidade_tipo="event",
                        entidade_id=f"E{i}",
                    )
                    s.commit()
            except BaseException as exc:  # noqa: BLE001
                erros.append(exc)

        threads = [threading.Thread(target=trabalho, args=(i,)) for i in range(quantidade)]
        inicio = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=300)
        duracao = time.monotonic() - inicio

        cadeia = _ler(sessoes)
        resultado = verificar_cadeia(cadeia)
        seqs = [e.sequencia for e in cadeia]
        anteriores = {e.hash_anterior for e in cadeia}

        check(
            f"{rotulo}: {quantidade} conexoes concorrentes sem erro",
            not erros,
            f"(duracao={duracao:.2f}s)",
        )
        check(
            f"{rotulo}: sequencias unicas e contiguas",
            seqs == list(range(1, quantidade + 1)),
            f"(n={len(seqs)}, min={min(seqs) if seqs else 0}, max={max(seqs) if seqs else 0})",
        )
        check(
            f"{rotulo}: sem bifurcacao (hash_anterior unico)",
            len(anteriores) == quantidade,
            f"(distintos={len(anteriores)})",
        )
        check(f"{rotulo}: cadeia integra", resultado.valida, f"({resultado.motivo or 'ok'})")
        check(f"{rotulo}: genesis unico", cadeia[0].hash_anterior == GENESIS_HASH)

        with sessoes() as s:
            estado = verificar_cabeca(s)
        check(
            f"{rotulo}: cabeca == ultimo evento",
            estado["ok"],
            f"(cabeca={estado['cabeca'].last_sequencia})",
        )

    concorrente(10, "A10")

    # Recomeça para o cenário de 20
    with sessoes() as s:
        s.execute(text("TRUNCATE audit_event CASCADE"))
        s.execute(text("DELETE FROM audit_chain_state"))
        s.commit()
        garantir_estado_inicial(s)
        s.commit()

    concorrente(20, "B20")

    # ---- Cenário C: lenta x rápida, com rollback da lenta ---------------
    with sessoes() as s:
        s.execute(text("TRUNCATE audit_event CASCADE"))
        s.execute(text("DELETE FROM audit_chain_state"))
        s.commit()
        garantir_estado_inicial(s)
        s.commit()

    ordem: list[str] = []
    erros_c: list[BaseException] = []

    def lenta() -> None:
        try:
            with sessoes() as s:
                ev = registrar_evento(
                    s, evento_id="C-LENTA", ocorrido_em=BASE, acao="CREATE",
                    entidade_tipo="event", entidade_id="E_LENTA",
                )
                ordem.append(f"lenta reservou sequencia={ev.sequencia}")
                time.sleep(2.0)
                s.rollback()
                ordem.append("lenta fez rollback")
        except BaseException as exc:  # noqa: BLE001
            erros_c.append(exc)

    def rapida() -> None:
        try:
            time.sleep(0.5)
            inicio = time.monotonic()
            with sessoes() as s:
                ev = registrar_evento(
                    s, evento_id="C-RAPIDA", ocorrido_em=BASE + timedelta(seconds=1),
                    acao="CREATE", entidade_tipo="event", entidade_id="E_RAPIDA",
                )
                s.commit()
            ordem.append(
                f"rapida registrou sequencia={ev.sequencia} "
                f"espera={time.monotonic() - inicio:.2f}s"
            )
        except BaseException as exc:  # noqa: BLE001
            erros_c.append(exc)

    t1 = threading.Thread(target=lenta)
    t2 = threading.Thread(target=rapida)
    t1.start()
    t2.start()
    t1.join(timeout=120)
    t2.join(timeout=120)

    for linha in ordem:
        print(f"       {linha}")

    cadeia = _ler(sessoes)
    check("C: sem erros", not erros_c, str(erros_c) if erros_c else "")
    check(
        "C: apenas o evento da rapida persistiu",
        [e.evento_id for e in cadeia] == ["C-RAPIDA"],
        f"({[e.evento_id for e in cadeia]})",
    )
    check(
        "C: rapida ocupou a sequencia 1 (cabeca nao avancou no rollback)",
        cadeia[0].sequencia == 1,
    )
    check("C: cadeia integra apos rollback", verificar_cadeia(cadeia).valida)

    with sessoes() as s:
        cabeca = ler_cabeca(s, bloquear=False)
    check(
        "C: cabeca == 1 e aponta para o evento existente",
        cabeca.last_sequencia == 1 and cabeca.last_hash == cadeia[0].hash_atual,
    )

    engine.dispose()

    falhas = [r for r in resultados if not r[1]]
    print()
    print(f"RESULTADO: {len(resultados) - len(falhas)}/{len(resultados)} verificacoes PASS")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
