"""Conexão com o PostgreSQL.

Uma única engine por processo, com pool dimensionado.

## Ciclo de vida da sessão e transações longas

O risco real observado em execução: uma sessão ficou `idle in transaction`
segurando lock na tabela de evidências por ~25 minutos, travando a reconstrução
da cadeia de auditoria.

Causas e defesas implementadas aqui:

1. **Rollback explícito.** `Session.close()` devolve a conexão ao pool, mas não
   garante o encerramento da transação em todos os caminhos. Toda sessão agora
   faz `rollback()` antes de `close()`, inclusive em sucesso — se não houve
   commit, não pode restar transação aberta.

2. **`pool_reset_on_return='rollback'`.** O pool faz rollback ao devolver a
   conexão. Rede de segurança para o caso de alguém esquecer.

3. **`statement_timeout`.** Consulta que passe do limite é cancelada pelo
   servidor, liberando o lock. Sem isso, um `SELECT ... FOR UPDATE` esquecido
   bloqueia escritas indefinidamente.

4. **`idle_in_transaction_session_timeout`.** Transação aberta e ociosa é
   encerrada pelo próprio PostgreSQL. É a defesa final: mesmo que o processo
   cliente trave, o servidor não fica com lock preso.

5. **Observabilidade.** `medir_transacao()` registra operações que ultrapassam o
   limiar, para que o problema apareça no log antes de virar incidente.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

__all__ = [
    "dependencia_sessao",
    "get_engine",
    "get_session_factory",
    "medir_transacao",
    "resetar_engine",
    "sessao",
    "verificar_conexao",
]

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None

_log = logging.getLogger(__name__)


def get_engine() -> Engine:
    """Engine singleton, com timeouts de proteção configurados."""
    global _engine
    if _engine is None:
        s = get_settings()

        # `options` aplica configurações por sessão no PostgreSQL. São elas que
        # impedem lock eterno quando um cliente trava no meio de uma transação.
        opcoes = (
            f"-c statement_timeout={s.db_statement_timeout_ms}"
            f" -c idle_in_transaction_session_timeout="
            f"{s.db_idle_in_transaction_timeout_ms}"
        )

        # ----------------------------------------------------- banco remoto
        # Num banco hospedado (Supabase) a conexao passa por TLS e pode haver
        # um pooler no meio. Esses dois parametros so sao enviados quando
        # configurados — no local (pgserver) ficam vazios e nada muda.
        connect_args: dict[str, object] = {"options": opcoes}
        if s.db_sslmode:
            connect_args["sslmode"] = s.db_sslmode
        if s.db_connect_timeout_s > 0:
            connect_args["connect_timeout"] = s.db_connect_timeout_s

        _engine = create_engine(
            s.database_url,
            pool_size=s.db_pool_size,
            max_overflow=s.db_max_overflow,
            pool_pre_ping=True,
            # Rollback ao devolver conexão ao pool: defesa em profundidade.
            pool_reset_on_return="rollback",
            echo=s.db_echo,
            future=True,
            connect_args=connect_args,
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _factory
    if _factory is None:
        _factory = sessionmaker(
            bind=get_engine(), expire_on_commit=False, future=True
        )
    return _factory


def resetar_engine() -> None:
    """Descarta engine e factory. Usado em teste ao trocar de banco."""
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _factory = None


@contextmanager
def medir_transacao(rotulo: str) -> Iterator[None]:
    """Mede a duração de um bloco e alerta se ultrapassar o limiar.

    Observabilidade para transação longa: o log aparece ANTES de o lock virar
    incidente. Não interrompe a operação — apenas registra.
    """
    s = get_settings()
    inicio = time.monotonic()
    try:
        yield
    finally:
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        # Comparacao INCLUSIVA: `>=` e o que permite exercitar o caminho de
        # alerta com limiar 0 em teste. Com `>`, uma operacao instantanea
        # (duracao 0) nunca alertava, mesmo com limiar 0 — o teste revelou isso.
        if duracao_ms >= s.db_transacao_lenta_ms:
            _log.warning(
                "transacao longa",
                extra={
                    "operacao": rotulo,
                    "duracao_ms": duracao_ms,
                    "limiar_ms": s.db_transacao_lenta_ms,
                },
            )


@contextmanager
def sessao(rotulo: str = "sessao") -> Iterator[Session]:
    """Sessão com commit/rollback automáticos (uso fora do FastAPI).

    Garantias:
      - `commit()` no sucesso;
      - `rollback()` em qualquer exceção;
      - `rollback()` + `close()` no `finally`, sempre.

    O `rollback()` no `finally` não é redundante: se o `commit()` falhar, ou se
    um erro ocorrer durante o próprio rollback do `except`, a sessão ainda
    precisa deixar o pool sem transação aberta.
    """
    s = get_session_factory()()
    try:
        with medir_transacao(rotulo):
            yield s
            s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        # idempotente; garante ausência de transação aberta sem mascarar erro
        with suppress(Exception):
            s.rollback()
        s.close()


def dependencia_sessao() -> Iterator[Session]:
    """Dependência do FastAPI: uma sessão por requisição.

    A rota faz `commit()` quando a operação é mutável. Esta dependência garante
    que **nenhuma** transação sobreviva à requisição:

      - sucesso sem commit -> rollback (nada fica pela metade);
      - exceção -> rollback e propagação;
      - sempre -> rollback final e `close()`.

    Era exatamente aqui que a sessão podia ficar `idle in transaction`: sem o
    rollback explícito, um `SELECT ... FOR UPDATE` sem commit mantinha o lock.
    """
    s = get_session_factory()()
    try:
        yield s
    except Exception:
        s.rollback()
        raise
    finally:
        with suppress(Exception):
            s.rollback()
        s.close()


def verificar_conexao() -> bool:
    """Health check do banco."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - health check nunca levanta
        return False
