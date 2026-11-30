"""Testes da limpeza atômica de fixtures.

O ponto central: **o commit só acontece depois das verificações**. Um teste que
apenas verificasse "levantou exceção" aceitaria uma implementação que já tivesse
comitado as exclusões.

Aqui, após cada falha induzida, **o estado do banco é relido** e comparado com o
estado anterior. É a única prova de que o rollback funcionou.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida (teste de banco)"
    ),
]


# ------------------------------------------------------------------ fixtures
@pytest.fixture(scope="module", autouse=True)
def ambiente_de_teste():
    """A limpeza exige ambiente explícito e flag. Define só para este módulo."""
    anterior = {
        "FLEXCURTAIL_AMBIENTE": os.environ.get("FLEXCURTAIL_AMBIENTE"),
        "FLEXCURTAIL_ALLOW_DESTRUCTIVE": os.environ.get("FLEXCURTAIL_ALLOW_DESTRUCTIVE"),
    }
    os.environ["FLEXCURTAIL_AMBIENTE"] = "test"
    os.environ["FLEXCURTAIL_ALLOW_DESTRUCTIVE"] = "1"
    yield
    for chave, valor in anterior.items():
        if valor is None:
            os.environ.pop(chave, None)
        else:
            os.environ[chave] = valor


def _remover_fixtures_residuais() -> None:
    """Remove fixtures de execucoes anteriores. Identificacao estrita por id.

    Necessario porque os testes comitam fixtures: sem limpeza, um teste herda o
    fixture do anterior e colide em `uq_price_natural`.
    """
    from sqlalchemy import text as sql_text

    from app.core.db import get_engine

    with get_engine().begin() as conn:
        conn.execute(
            sql_text(
                "delete from evidence_association where reconciliation_id in ("
                "  select id from reconciliation where event_id like 'EVT-TEST-%'"
                ")"
            )
        )
        conn.execute(
            sql_text(
                "delete from reconciliation where event_id like 'EVT-TEST-%'"
            )
        )
        conn.execute(sql_text("delete from event where id like 'EVT-TEST-%'"))
        # Reconciliações que ainda apontam para preço de fixture precisam sair
        # antes do preço (FK fk_associacao_evento_preco_observacao_id_...).
        conn.execute(
            sql_text(
                "delete from evidence_association where reconciliation_id in ("
                "  select id from reconciliation "
                "  where price_observation_id like 'PRC-TEST-%' or event_id like 'EVT-TEST-%'"
                ")"
            )
        )
        conn.execute(
            sql_text(
                "delete from reconciliation "
                "where price_observation_id like 'PRC-TEST-%' or event_id like 'EVT-TEST-%'"
            )
        )
        conn.execute(
            sql_text("delete from price_observation where id like 'PRC-TEST-%'")
        )
        conn.execute(sql_text("delete from execution where id = 'EXEC-API-TEST'"))
        # Só remove a fonte sintética se ela NÃO estiver referenciada por dados
        # reais. No banco restaurado da Fase 5 há eventos que apontam para
        # SYNTH-DEMO; apagar causaria violação de FK e, pior, destruiria dado
        # legítimo. A limpeza é de FIXTURES, não de dados de produção.
        conn.execute(
            sql_text(
                "delete from source where id = 'SYNTH-DEMO' "
                "and not exists (select 1 from event where event.source_id = 'SYNTH-DEMO')"
            )
        )


@pytest.fixture(autouse=True)
def isolar_fixtures():
    """Garante estado limpo antes e depois de cada teste."""
    _remover_fixtures_residuais()
    yield
    _remover_fixtures_residuais()


@pytest.fixture
def sessao_teste():
    """Sessão crua, sem commit automático — o teste controla a transação."""
    from app.core.db import get_session_factory

    s = get_session_factory()()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


def _criar_fixtures(s) -> dict[str, int]:  # type: ignore[no-untyped-def]
    """Insere fixtures reconhecíveis. Devolve as contagens criadas."""
    from app.persistence.schema import (
        Event,
        EvidenceAssociation,
        Execution,
        PriceObservation,
        Reconciliation,
        Source,
    )

    sufixo = uuid4().hex[:10]
    # Instante fora da serie real (dados da ONS sao de 2025). Evita colisao com
    # `uq_price_natural (source_id, subsistema_codigo, tipo_preco, inicio)`.
    base = datetime(1990, 1, 1, 0, 0, tzinfo=UTC)

    if s.get(Source, "SYNTH-DEMO") is None:
        s.add(
            Source(
                id="SYNTH-DEMO",
                nome="Gerador sintetico de teste",
                tipo="GENERATOR",
                url="internal://synthetic",
                versao="1.0",
                data_coleta=base,
                origem="SYNTHETIC",
                disponivel=False,
            )
        )
        s.flush()

    if s.get(Execution, "EXEC-API-TEST") is None:
        s.add(
            Execution(
                id="EXEC-API-TEST",
                tipo="RECONCILIATION",
                estado="COMPLETED",
                iniciado_em=base,
                concluido_em=base,
                parametros={},
                resultado={},
                reprocessavel=False,
            )
        )
        s.flush()

    # Evento de fixture + preço de fixture + reconciliação entre eles.
    ev = Event(
        id=f"EVT-TEST-{sufixo}",
        source_id="ONS",
        unidade_energia="MWh",
        ons_id=f"CJU_FIX_{sufixo}",
        usina_nome="Conj. Fixture",
        subsistema_codigo="NE",
        subsistema_nome="NE",
        inicio=base,
        fim=base + timedelta(minutes=30),
        duracao_horas=__import__("decimal").Decimal("0.5"),
        energia_restringida_mwh=__import__("decimal").Decimal("3.2"),
        motivo="CNF",
        origem="REAL",
        versao_registro=1,
        criado_em=base,
        atualizado_em=base,
    )
    pr = PriceObservation(
        id=f"PRC-TEST-{sufixo}",
        source_id="ONS",
        submercado="NE",
        subsistema_codigo="NE",
        tipo_preco="CMO",
        inicio=base,
        fim=base + timedelta(minutes=30),
        duracao_horas=__import__("decimal").Decimal("0.5"),
        preco=__import__("decimal").Decimal("100.00"),
        valor_bruto="100.00",
        unidade_preco="BRL/MWh",
        origem="REAL",
        versao_registro=1,
        criado_em=base,
    )
    s.add(ev)
    s.add(pr)
    s.flush()

    assoc = Reconciliation(
        id=f"AS-TEST-{sufixo}",
        event_id=ev.id,
        price_observation_id=pr.id,
        veredito="ASSOCIATED",
        confianca="HIGH",
        regra="R1-R5",
        regra_versao="2026.1",
        justificativa="Fixture de teste",
        ambiguidade=False,
        origem="REAL",
        execution_id="EXEC-API-TEST",
    )
    s.add(assoc)
    s.flush()

    for ordem, tipo in enumerate(
        ("IDENTIFIER", "PERIOD", "UNIT", "SEMANTICS", "DATA")
    ):
        s.add(
            EvidenceAssociation(
                id=f"{assoc.id}:{tipo}",
                reconciliation_id=assoc.id,
                tipo=tipo,
                resultado="PASS",
                obrigatoria=True,
                mensagem="Fixture",
                ordem=ordem,
            )
        )
    s.flush()

    return {"eventos": 1, "precos": 1, "associacoes": 1, "evidencias": 5}


def _contagens(s) -> dict[str, int]:  # type: ignore[no-untyped-def]
    """Fotografia usada para comparar antes/depois."""
    from app.persistence.schema import (
        Event,
        EvidenceAssociation,
        PriceObservation,
        Reconciliation,
    )

    return {
        "eventos": int(s.execute(select(func.count()).select_from(Event)).scalar_one()),
        "precos": int(
            s.execute(select(func.count()).select_from(PriceObservation)).scalar_one()
        ),
        "reconciliacoes": int(
            s.execute(select(func.count()).select_from(Reconciliation)).scalar_one()
        ),
        "evidencias": int(
            s.execute(select(func.count()).select_from(EvidenceAssociation)).scalar_one()
        ),
    }


# ------------------------------------------------------------------- testes
class TestLimpezaBemSucedida:
    def test_remove_fixtures_e_preserva_reais(self, sessao_teste) -> None:
        """Caminho feliz: fixtures saem, dados reais ficam."""
        from app.persistence.schema import Event
        from scripts.limpar_fixtures import limpar

        criadas = _criar_fixtures(sessao_teste)
        sessao_teste.flush()
        antes = _contagens(sessao_teste)

        relatorio = limpar(sessao_teste, exigir_invariantes=False)
        sessao_teste.flush()

        depois = _contagens(sessao_teste)

        # A limpeza remove as FIXTURES criadas por este teste. O banco pode
        # conter eventos sinteticos legitimos do dataset (EVT-SYN-*, origem
        # SYNTHETIC) que NAO sao fixtures — esses devem permanecer.
        # A limpeza remove exatamente as fixtures que ESTE teste criou.
        # `antes` inclui o evento sintetico do dataset (EVT-SYN-*) que a
        # limpeza NAO deve tocar — por isso comparamos com `criadas`, nao
        # com um total absoluto.
        removidos = antes["eventos"] - depois["eventos"]
        assert removidos == criadas["eventos"], (
            f"esperado remover {criadas['eventos']} fixture(s), removeu "
            f"{removidos} ({antes['eventos']} -> {depois['eventos']})"
        )
        # Prova adicional: nenhum evento de fixture sobreviveu.
        from sqlalchemy import text as _text

        restantes = int(
            sessao_teste.execute(
                _text("select count(*) from event where id like 'EVT-TEST-%'")
            ).scalar_one()
        )
        assert restantes == 0, "fixture de evento nao foi removida"

        # O preco do fixture tem source ONS. Pela regra corrigida, preco so e
        # removido quando a FONTE e sintetica — id com prefixo nao basta, porque
        # o upsert reaproveita ids e a linha pode conter dado real. Entao o
        # preco permanece, por desenho.
        assert depois["precos"] == antes["precos"], (
            "preco com source ONS nao pode ser removido pela limpeza de fixtures"
        )
        assert relatorio["eventos_fixture"] >= 1

        # Nenhum evento de fixture restante.
        restantes = int(
            sessao_teste.execute(
                select(func.count())
                .select_from(Event)
                .where(Event.id.like("EVT-TEST-%"))
            ).scalar_one()
        )
        assert restantes == 0

    def test_preserva_precos_ons(self, sessao_teste) -> None:
        """Preços com source ONS e id normal não são alvo."""
        from app.persistence.schema import PriceObservation
        from scripts.limpar_fixtures import limpar

        _criar_fixtures(sessao_teste)
        sessao_teste.flush()

        ons_antes = int(
            sessao_teste.execute(
                select(func.count())
                .select_from(PriceObservation)
                .where(
                    PriceObservation.source_id == "ONS",
                    ~PriceObservation.id.like("PRC-TEST-%"),
                )
            ).scalar_one()
        )

        limpar(sessao_teste, exigir_invariantes=False)
        sessao_teste.flush()

        ons_depois = int(
            sessao_teste.execute(
                select(func.count())
                .select_from(PriceObservation)
                .where(
                    PriceObservation.source_id == "ONS",
                    ~PriceObservation.id.like("PRC-TEST-%"),
                )
            ).scalar_one()
        )
        assert ons_depois == ons_antes


class TestRollbackAposFalha:
    """Após falha, o estado persistido deve ser idêntico ao anterior."""

    def test_falha_na_invariante_de_contagem_faz_rollback(
        self, sessao_teste
    ) -> None:
        """Invariante artificialmente impossível -> exceção -> estado intacto."""
        from scripts import limpar_fixtures as mod
        from scripts.limpar_fixtures import FalhaDeInvariante, limpar

        _criar_fixtures(sessao_teste)
        # COMMIT dos fixtures: precisam existir no banco antes da medicao, senao
        # o rollback da limpeza desfaz a propria insercao e a comparacao mente.
        sessao_teste.commit()
        antes = _contagens(sessao_teste)

        # Torna a invariante impossível de satisfazer.
        original = mod.EVENTOS_REAIS_ESPERADOS
        mod.EVENTOS_REAIS_ESPERADOS = antes["eventos"] + 999
        try:
            with pytest.raises(FalhaDeInvariante):
                limpar(sessao_teste, exigir_invariantes=True)
        finally:
            mod.EVENTOS_REAIS_ESPERADOS = original

        sessao_teste.rollback()

        # Relê do banco, em sessão nova: prova de que nada foi persistido.
        from app.core.db import get_session_factory

        s2 = get_session_factory()()
        try:
            depois = _contagens(s2)
        finally:
            s2.close()

        assert depois == antes, (
            f"estado mudou apos rollback: antes={antes} depois={depois}"
        )

    def test_falha_na_integridade_referencial_faz_rollback(
        self, sessao_teste, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Órfã detectada -> rollback -> estado intacto."""
        from scripts import limpar_fixtures as mod

        _criar_fixtures(sessao_teste)
        # COMMIT dos fixtures: precisam existir no banco antes da medicao, senao
        # o rollback da limpeza desfaz a propria insercao e a comparacao mente.
        sessao_teste.commit()
        antes = _contagens(sessao_teste)

        # Força a detecção de órfãs a reportar 1.
        original = mod._contar

        chamadas = {"n": 0}

        def falso(s, consulta):  # type: ignore[no-untyped-def]
            chamadas["n"] += 1
            # A 3ª chamada de _contar dentro das verificações é a de órfãs.
            texto = str(consulta)
            # A query de orfaos usa NOT EXISTS (era NOT IN, 1400x mais lento).
            if "reconciliation" in texto and "EXISTS" in texto.upper():
                return 1
            return original(s, consulta)

        monkeypatch.setattr(mod, "_contar", falso)

        with pytest.raises(mod.FalhaDeInvariante, match="orf"):
            mod.limpar(sessao_teste, exigir_invariantes=False)

        sessao_teste.rollback()

        from app.core.db import get_session_factory

        s2 = get_session_factory()()
        try:
            depois = _contagens(s2)
        finally:
            s2.close()
        assert depois == antes

    def test_falha_durante_delete_faz_rollback(
        self, sessao_teste, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Exceção no meio das exclusões não deixa exclusão parcial."""
        from app.persistence.schema import Event
        from scripts import limpar_fixtures as mod

        _criar_fixtures(sessao_teste)
        # COMMIT dos fixtures: precisam existir no banco antes da medicao, senao
        # o rollback da limpeza desfaz a propria insercao e a comparacao mente.
        sessao_teste.commit()
        antes = _contagens(sessao_teste)

        # Falha ao excluir eventos (depois de já ter removido associações).
        original_execute = sessao_teste.execute

        def falhar_no_evento(instrucao, *a, **k):  # type: ignore[no-untyped-def]
            texto = str(instrucao)
            if "DELETE FROM event" in texto:
                raise RuntimeError("falha simulada durante exclusao")
            return original_execute(instrucao, *a, **k)

        monkeypatch.setattr(sessao_teste, "execute", falhar_no_evento)

        with pytest.raises(RuntimeError, match="falha simulada"):
            mod.limpar(sessao_teste, exigir_invariantes=False)

        sessao_teste.rollback()

        from app.core.db import get_session_factory

        s2 = get_session_factory()()
        try:
            depois = _contagens(s2)
            eventos_fixture = int(
                s2.execute(
                    select(func.count())
                    .select_from(Event)
                    .where(Event.id.like("EVT-TEST-%"))
                ).scalar_one()
            )
        finally:
            s2.close()

        assert depois == antes, "exclusao parcial persistiu apos rollback"
        assert eventos_fixture >= 1, "fixtures desapareceram apesar do rollback"


class TestRecusaEmProducao:
    def test_recusa_com_ambiente_prod(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.core.guarda_ambiente import AmbienteInseguro, exigir_ambiente_de_teste

        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "prod")
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")

        with pytest.raises(AmbienteInseguro):
            exigir_ambiente_de_teste("limpar fixtures")

    def test_recusa_sem_ambiente(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.core.guarda_ambiente import AmbienteInseguro, exigir_ambiente_de_teste

        monkeypatch.delenv("FLEXCURTAIL_AMBIENTE", raising=False)
        monkeypatch.setenv("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "1")

        with pytest.raises(AmbienteInseguro, match="nao definida"):
            exigir_ambiente_de_teste("limpar fixtures")


class TestIdempotencia:
    def test_reexecucao_nao_falha_nem_remove_mais(
        self, sessao_teste
    ) -> None:
        """Depois da 1ª limpeza, a 2ª não encontra fixtures e preserva tudo."""
        from scripts.limpar_fixtures import limpar

        _criar_fixtures(sessao_teste)
        sessao_teste.flush()

        limpar(sessao_teste, exigir_invariantes=False)
        sessao_teste.flush()
        depois_primeira = _contagens(sessao_teste)

        relatorio = limpar(sessao_teste, exigir_invariantes=False)
        sessao_teste.flush()
        depois_segunda = _contagens(sessao_teste)

        assert depois_segunda == depois_primeira, (
            "segunda limpeza alterou o estado"
        )
        assert relatorio["eventos_fixture"] == 0
        assert relatorio["precos_fixture"] == 0

    def test_nao_desvincula_associacoes_legitimas(self, sessao_teste) -> None:
        """Reconciliações de eventos reais com preços reais não são tocadas."""
        from scripts.limpar_fixtures import limpar

        # Conta reconciliações que apontam para preço REAL antes.
        antes = int(
            sessao_teste.execute(
                text(
                    "select count(*) from reconciliation r "
                    "join price_observation p on p.id = r.price_observation_id "
                    "where p.id not like 'PRC-TEST-%'"
                )
            ).scalar_one()
        )

        _criar_fixtures(sessao_teste)
        sessao_teste.flush()
        limpar(sessao_teste, exigir_invariantes=False)
        sessao_teste.flush()

        depois = int(
            sessao_teste.execute(
                text(
                    "select count(*) from reconciliation r "
                    "join price_observation p on p.id = r.price_observation_id "
                    "where p.id not like 'PRC-TEST-%'"
                )
            ).scalar_one()
        )
        assert depois >= antes, "associacoes legitimas foram removidas"
