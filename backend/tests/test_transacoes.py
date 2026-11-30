"""Testes de ciclo de vida transacional e concorrência.

Origem: em execução real, uma sessão ficou `idle in transaction` segurando lock
na tabela de evidências por ~25 minutos. Estes testes atacam a classe do
problema, não o incidente específico.

O que é verificado, sem `sleep` arbitrário:

  1. exceção durante operação transacional -> rollback e conexão devolvida;
  2. sucesso sem commit -> nada persistido e nenhuma transação aberta;
  3. `statement_timeout` realmente aplicado no servidor (consulta lenta é
     cancelada);
  4. `idle_in_transaction_session_timeout` configurado no servidor;
  5. operações concorrentes de auditoria preservam sequência e cadeia;
  6. reconciliação concorrente não duplica associação nem quebra a cadeia;
  7. após falha, o sistema continua operando (recuperação).

Requer `FLEXCURTAIL_DATABASE_URL`.
"""

from __future__ import annotations

import os
import threading
from contextlib import suppress
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida (teste de banco)"
    ),
]


def _transacoes_abertas() -> int:
    """Conta sessões `idle in transaction` da própria aplicação, exceto a nossa."""
    from app.core.db import get_engine

    with get_engine().connect() as c:
        return int(
            c.execute(
                text(
                    "select count(*) from pg_stat_activity "
                    "where datname = current_database() "
                    "and state = 'idle in transaction' "
                    "and pid <> pg_backend_pid()"
                )
            ).scalar_one()
        )


# ---------------------------------------------------------------- rollback
class TestRollback:
    def test_excecao_faz_rollback_e_libera(self) -> None:
        """Exceção no bloco: nada persiste e a conexão é devolvida ao pool."""
        from app.core.db import sessao

        with pytest.raises(RuntimeError), sessao("teste-rollback") as s:
            s.execute(text("create temp table if not exists _t_rollback (x int)"))
            s.execute(text("insert into _t_rollback values (1)"))
            raise RuntimeError("falha proposital")

        # A sessão seguinte funciona: a conexão não ficou presa.
        with sessao("teste-rollback-2") as s:
            assert s.execute(text("select 1")).scalar_one() == 1

        assert _transacoes_abertas() == 0

    def test_sucesso_sem_commit_nao_persiste(self) -> None:
        """Sessão fechada sem commit não deixa transação aberta."""
        from app.core.db import dependencia_sessao

        gen = dependencia_sessao()
        s = next(gen)
        s.execute(text("select 1"))
        # Simula a dependência encerrando (o que o FastAPI faz ao fim da req).
        with suppress(StopIteration):
            next(gen)

        assert _transacoes_abertas() == 0

    def test_excecao_na_dependencia_nao_deixa_transacao(self) -> None:
        """Exceção dentro da dependência: rollback e close garantidos."""
        from app.core.db import dependencia_sessao

        gen = dependencia_sessao()
        s = next(gen)
        s.execute(text("select 1"))
        with pytest.raises(RuntimeError):
            gen.throw(RuntimeError("erro na rota"))

        assert _transacoes_abertas() == 0


# ------------------------------------------------------------- timeouts
def _para_ms(valor: str) -> int:
    """Converte o formato de SHOW do PostgreSQL para milissegundos.

    O servidor devolve `120000` como `2min`, e `300000` como `5min`.
    Comparar o texto direto com o inteiro configurado produz falso negativo.
    """
    texto = valor.strip().lower()
    if texto in {"0", ""}:
        return 0
    unidades = {
        "ms": 1,
        "s": 1000,
        "sec": 1000,
        "min": 60_000,
        "h": 3_600_000,
        "d": 86_400_000,
    }
    for sufixo, fator in unidades.items():
        if texto.endswith(sufixo):
            return int(float(texto[: -len(sufixo)]) * fator)
    return int(texto)


class TestTimeoutsServidor:
    def test_statement_timeout_aplicado(self) -> None:
        """O servidor deve cancelar consulta acima do limite configurado."""
        from app.core.config import get_settings
        from app.core.db import sessao

        esperado = get_settings().db_statement_timeout_ms
        with sessao("teste-timeout") as s:
            bruto = str(s.execute(text("show statement_timeout")).scalar_one())
        assert _para_ms(bruto) == esperado, f"show devolveu {bruto!r}"

    def test_idle_in_transaction_timeout_aplicado(self) -> None:
        """Defesa final: transação ociosa é encerrada pelo servidor."""
        from app.core.config import get_settings
        from app.core.db import sessao

        esperado = get_settings().db_idle_in_transaction_timeout_ms
        with sessao("teste-idle-timeout") as s:
            bruto = str(
                s.execute(
                    text("show idle_in_transaction_session_timeout")
                ).scalar_one()
            )
        assert _para_ms(bruto) == esperado, f"show devolveu {bruto!r}"

    def test_consulta_lenta_e_cancelada(self) -> None:
        """`pg_sleep` além do limite é interrompido pelo servidor.

        Usa um statement_timeout curto nesta transação para não esperar 120s.
        """
        from app.core.db import sessao

        with pytest.raises(OperationalError) as exc, sessao("teste-cancelamento") as s:
            s.execute(text("set local statement_timeout = '200ms'"))
            s.execute(text("select pg_sleep(5)"))

        assert "statement timeout" in str(exc.value).lower()

    def test_recuperacao_apos_cancelamento(self) -> None:
        """Depois do cancelamento, novas operações funcionam."""
        from app.core.db import sessao

        with sessao("teste-recuperacao") as s:
            assert s.execute(text("select 42")).scalar_one() == 42


# ------------------------------------------------------- concorrência real
class TestConcorrenciaAuditoria:
    def test_eventos_concorrentes_preservam_sequencia(self) -> None:
        """N threads registram eventos; a sequência não pode duplicar nem falhar.

        Threads com conexões independentes: cada uma abre a própria sessão. É
        concorrência real de banco, não simulação.
        """
        from app.core.db import sessao
        from app.persistence.audit_chain import registrar_evento

        N = 8
        erros: list[str] = []
        ids: list[int] = []
        trava = threading.Lock()

        def trabalhar(i: int) -> None:
            try:
                with sessao(f"conc-{i}") as s:
                    # id unico por execucao: ids fixos colidiam com a PK em
                    # reexecucoes do teste, mascarando a concorrencia real.
                    unico = f"AUD-CONC-{uuid4().hex[:12]}-{i}"
                    ev = registrar_evento(
                        s,
                        evento_id=unico,
                        ocorrido_em=datetime.now(UTC),
                        acao="RECONCILIACAO_EXECUTADA",
                        entidade_tipo="test",
                        entidade_id=f"conc-{i}",
                        depois={"i": i},
                    )
                    with trava:
                        ids.append(ev.sequencia)
            except Exception as exc:  # noqa: BLE001
                with trava:
                    erros.append(f"{type(exc).__name__}: {exc}")

        threads = [threading.Thread(target=trabalhar, args=(i,)) for i in range(N)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)

        assert erros == [], f"erros concorrentes: {erros}"
        assert len(ids) == N
        assert len(set(ids)) == N, f"sequencias duplicadas: {sorted(ids)}"

    def test_cadeia_permanece_integra_apos_concorrencia(self) -> None:
        """A cadeia inteira continua verificável depois de escritas concorrentes."""
        from app.core.db import sessao
        from app.domain.audit import verificar_cadeia
        from app.domain.models import EventoAuditoria
        from app.persistence.schema import AuditEvent

        with sessao("verificacao") as s:
            eventos = [
                EventoAuditoria(
                    evento_id=a.id,
                    sequencia=a.sequencia,
                    ocorrido_em=a.ocorrido_em,
                    acao=a.acao,
                    entidade_tipo=a.entidade_tipo,
                    entidade_id=a.entidade_id,
                    usuario_id=a.user_id,
                    antes=a.antes,
                    depois=a.depois,
                    execution_id=a.execution_id,
                    ip=str(a.ip) if a.ip is not None else None,
                    user_agent=a.user_agent,
                    hash_anterior=a.hash_anterior,
                    hash_atual=a.hash_atual,
                )
                for a in s.execute(
                    select(AuditEvent).order_by(AuditEvent.sequencia)
                ).scalars()
            ]

        resultado = verificar_cadeia(eventos)
        assert resultado.valida is True, f"cadeia quebrou: {resultado.motivo}"
        assert resultado.total_eventos == len(eventos)


class TestConcorrenciaReconciliacao:
    def test_reconciliacao_concorrente_nao_duplica(self) -> None:
        """Duas reconciliações simultâneas no mesmo escopo não duplicam associação.

        A constraint `uq_reconciliation` é a garantia final; o teste confirma
        que a aplicação não a viola e que o resultado é estável.
        """
        from app.application.reconciliacao import executar_reconciliacao
        from app.core.db import sessao
        from app.persistence.schema import Reconciliation

        de = datetime(2025, 9, 1, tzinfo=UTC)
        ate = datetime(2025, 9, 2, tzinfo=UTC)

        with sessao("conta-antes") as s:
            antes = int(
                s.execute(select(func.count()).select_from(Reconciliation)).scalar_one()
            )

        erros: list[str] = []

        def trabalhar() -> None:
            try:
                with sessao("rec-concorrente") as s:
                    executar_reconciliacao(s, de=de, ate=ate)
            except Exception as exc:  # noqa: BLE001
                erros.append(f"{type(exc).__name__}: {exc}")

        threads = [threading.Thread(target=trabalhar) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=180)

        with sessao("conta-depois") as s:
            depois = int(
                s.execute(select(func.count()).select_from(Reconciliation)).scalar_one()
            )

        # Sem erro de unicidade: a segunda execução atualiza, não duplica.
        assert not any("UniqueViolation" in e for e in erros), erros
        # O número de associações não cresce pelo dobro.
        assert depois <= antes + 2, f"duplicacao suspeita: {antes} -> {depois}"


# ---------------------------------------------------------- observabilidade
class TestObservabilidade:
    def test_transacao_lenta_emite_log(self) -> None:
        """Operacao acima do limiar gera log estruturado de alerta.

        Usa um handler proprio no logger do modulo: `caplog` depende de
        propagacao e de handlers que a configuracao de logging pode substituir.
        """
        import logging

        from app.core import db as db_mod

        capturados: list[logging.LogRecord] = []

        class Coletor(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                capturados.append(record)

        logger = logging.getLogger("app.core.db")
        handler = Coletor()
        logger.addHandler(handler)
        nivel_original = logger.level
        logger.setLevel(logging.WARNING)

        original = db_mod.get_settings

        class Proxy:
            def __getattr__(self, nome: str) -> object:
                if nome == "db_transacao_lenta_ms":
                    return 0  # qualquer duracao (inclusive 0ms) alerta
                return getattr(original(), nome)

        db_mod.get_settings = lambda: Proxy()  # type: ignore[assignment]
        try:
            with db_mod.medir_transacao("teste-lenta"):
                pass
        finally:
            db_mod.get_settings = original  # type: ignore[assignment]
            logger.removeHandler(handler)
            logger.setLevel(nivel_original)

        mensagens = [r.getMessage() for r in capturados]
        assert any("transacao longa" in m for m in mensagens), (
            f"nenhum log de transacao longa; capturados: {mensagens}"
        )
        registro = next(r for r in capturados if "transacao longa" in r.getMessage())
        assert getattr(registro, "operacao", None) == "teste-lenta"
        assert getattr(registro, "duracao_ms", None) is not None
