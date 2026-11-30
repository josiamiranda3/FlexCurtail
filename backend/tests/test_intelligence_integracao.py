"""Testes de integração do Gemini Intelligence contra o banco real.

Provam o que teste unitário não alcança:

1. O agregado é calculado em SQL e bate com a contagem direta.
2. A análise é persistida em `gemini_intelligence`, não em tabelas oficiais.
3. Nenhuma tabela determinística é alterada.
4. Escopo vazio não chama o provedor.
5. Cache evita segunda chamada.

Rodam no banco de teste dedicado. Não tocam o original nem o provedor.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text

from app.api.schemas_intelligence import IntelligenceOut
from app.application.intelligence_gemini import (
    VERSION_PROMPT_INTELLIGENCE,
    IntelligenceGemini,
)
from app.infrastructure.gemini import GeminiCliente
from app.persistence.schema import (
    EvidenceAssociation,
    GeminiIntelligence,
    Reconciliation,
)

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip(),
        reason="FLEXCURTAIL_DATABASE_URL nao definida",
    ),
]

CARGA = {
    "sintese": "O periodo apresenta maioria de eventos associados.",
    "padroes": ["Insuficiencias concentradas"],
    "tendencias": ["Volume estavel"],
    "anomalias_interpretadas": ["Taxa acima da media"],
    "hipoteses": ["Lacuna de preco"],
    "limitacoes": ["Amostra de um mes"],
    "recomendacoes": ["Conferir cobertura"],
}


class RespostaFalsa:
    def __init__(self, carga: dict[str, Any], tokens: tuple[int, int] = (850, 280)):
        self.status_code = 200
        self._corpo = {
            "candidates": [
                {
                    "content": {"parts": [{"text": json.dumps(carga)}]},
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": tokens[0],
                "candidatesTokenCount": tokens[1],
            },
        }
        self.text = ""

    def json(self) -> Any:
        return self._corpo


class TransporteFalso:
    def __init__(self, carga: dict[str, Any]) -> None:
        self.carga = carga
        self.chamadas = 0

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas += 1
        return RespostaFalsa(self.carga)


@pytest.fixture
def sessao_db():
    from app.core.db import sessao

    with sessao("teste-intelligence") as s:
        yield s


@pytest.fixture(autouse=True)
def limpar(sessao_db):
    """Limpa SÓ `gemini_intelligence` — tabela derivada desta entrega."""
    sessao_db.execute(delete(GeminiIntelligence))
    sessao_db.flush()
    yield
    sessao_db.execute(delete(GeminiIntelligence))


def _tem_dados(sessao_db) -> bool:
    n = sessao_db.execute(
        select(func.count()).select_from(Reconciliation)
    ).scalar_one()
    return int(n) > 0


class TestAgregacao:
    def test_agregado_bate_com_contagem_direta(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        a = IntelligenceGemini(sessao_db)
        ctx = a.apurar(de=None, ate=None, subsistema=None)

        direto = int(
            sessao_db.execute(
                select(func.count()).select_from(Reconciliation)
            ).scalar_one()
        )
        assert ctx.agregado.associacoes == direto

        # A distribuição deve somar o total.
        soma = sum(d.total for d in ctx.agregado.distribuicao)
        assert soma == direto

    def test_percentuais_somam_cem(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        ctx = IntelligenceGemini(sessao_db).apurar(
            de=None, ate=None, subsistema=None
        )
        total = sum(d.percentual for d in ctx.agregado.distribuicao)
        assert abs(total - 100.0) < 1.5, f"soma {total}"

    def test_filtro_por_subsistema_reduz(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        a = IntelligenceGemini(sessao_db)
        todos = a.apurar(de=None, ate=None, subsistema=None)
        recorte = a.apurar(de=None, ate=None, subsistema="SE")
        assert recorte.agregado.associacoes <= todos.agregado.associacoes

    def test_escopo_vazio_nao_gera_anomalia(self, sessao_db) -> None:
        ctx = IntelligenceGemini(sessao_db).apurar(
            de=datetime(1990, 1, 1, tzinfo=UTC),
            ate=datetime(1990, 1, 2, tzinfo=UTC),
            subsistema=None,
        )
        assert ctx.agregado.associacoes == 0
        assert ctx.agregado.anomalias == []


class TestExecucao:
    def test_sem_dados_nao_chama_provedor(self, sessao_db) -> None:
        t = TransporteFalso(CARGA)
        c = GeminiCliente(
            api_key="chave-teste", _transporte=t, _estado_circuito={},
            max_tentativas=1,
        )
        a = IntelligenceGemini(sessao_db, cliente=c)
        r = a.analisar(
            de=datetime(1990, 1, 1, tzinfo=UTC),
            ate=datetime(1990, 1, 2, tzinfo=UTC),
            subsistema=None,
            solicitante_id="teste",
        )
        assert r.estado.estado == "SEM_DADOS"
        assert t.chamadas == 0, "escopo vazio nao deve chamar a IA"

    def test_sem_chave_estado_honesto(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        c = GeminiCliente(
            api_key="", _transporte=TransporteFalso(CARGA),
            _estado_circuito={},
        )
        a = IntelligenceGemini(sessao_db, cliente=c)
        r = a.analisar(
            de=None, ate=None, subsistema=None, solicitante_id="teste"
        )
        assert r.estado.estado == "CONFIGURACAO_AUSENTE"
        # O agregado determinístico continua completo mesmo sem IA.
        assert r.agregado.associacoes > 0

    def test_analise_persistida_em_tabela_propria(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        t = TransporteFalso(CARGA)
        c = GeminiCliente(
            api_key="chave-teste", _transporte=t, _estado_circuito={},
            max_tentativas=1,
        )
        a = IntelligenceGemini(sessao_db, cliente=c)

        antes_aud = int(
            sessao_db.execute(text("select count(*) from audit_event")).scalar_one()
        )
        antes_rec = int(
            sessao_db.execute(
                text("select count(*) from reconciliation")
            ).scalar_one()
        )
        antes_evd = int(
            sessao_db.execute(
                text("select count(*) from evidence_association")
            ).scalar_one()
        )

        r = a.analisar(
            de=None, ate=None, subsistema=None, solicitante_id="teste-persist"
        )
        sessao_db.flush()

        assert isinstance(r, IntelligenceOut)
        reg = sessao_db.execute(
            select(GeminiIntelligence)
            .order_by(GeminiIntelligence.criado_em.desc())
            .limit(1)
        ).scalars().first()
        assert reg is not None
        assert reg.versao_prompt == VERSION_PROMPT_INTELLIGENCE
        assert reg.agregado_json, "apuração deve ser preservada"

        # Nenhuma tabela oficial tocada.
        assert int(
            sessao_db.execute(text("select count(*) from audit_event")).scalar_one()
        ) == antes_aud
        assert int(
            sessao_db.execute(
                text("select count(*) from reconciliation")
            ).scalar_one()
        ) == antes_rec
        assert int(
            sessao_db.execute(
                text("select count(*) from evidence_association")
            ).scalar_one()
        ) == antes_evd

    def test_cache_evita_segunda_chamada(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        t = TransporteFalso(CARGA)
        c = GeminiCliente(
            api_key="chave-teste", _transporte=t, _estado_circuito={},
            max_tentativas=1,
        )
        a = IntelligenceGemini(sessao_db, cliente=c)

        r1 = a.analisar(
            de=None, ate=None, subsistema=None, solicitante_id="teste-cache"
        )
        sessao_db.flush()
        assert r1.uso.cache_hit is False
        n1 = t.chamadas

        r2 = a.analisar(
            de=None, ate=None, subsistema=None, solicitante_id="teste-cache"
        )
        assert r2.uso.cache_hit is True
        assert t.chamadas == n1, "cache deve evitar nova chamada"

    def test_intervalo_invertido_rejeitado(self, sessao_db) -> None:
        from app.core.errors import NaoProcessavel

        a = IntelligenceGemini(sessao_db)
        with pytest.raises(NaoProcessavel):
            a.analisar(
                de=datetime(2025, 10, 1, tzinfo=UTC),
                ate=datetime(2025, 9, 1, tzinfo=UTC),
                subsistema=None,
                solicitante_id="teste",
            )


class TestStatusPreservado:
    def test_vereditos_inalterados_apos_analise(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        antes = dict(
            sessao_db.execute(
                select(Reconciliation.id, Reconciliation.veredito).limit(50)
            ).all()
        )

        t = TransporteFalso(CARGA)
        c = GeminiCliente(
            api_key="chave-teste", _transporte=t, _estado_circuito={},
            max_tentativas=1,
        )
        IntelligenceGemini(sessao_db, cliente=c).analisar(
            de=None, ate=None, subsistema=None, solicitante_id="teste-status"
        )
        sessao_db.flush()

        depois = dict(
            sessao_db.execute(
                select(Reconciliation.id, Reconciliation.veredito).limit(50)
            ).all()
        )
        assert antes == depois, "IA nao pode alterar veredito"

    def test_evidencias_inalteradas(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        antes = int(
            sessao_db.execute(
                select(func.count()).select_from(EvidenceAssociation)
            ).scalar_one()
        )
        t = TransporteFalso(CARGA)
        c = GeminiCliente(
            api_key="chave-teste", _transporte=t, _estado_circuito={},
            max_tentativas=1,
        )
        IntelligenceGemini(sessao_db, cliente=c).analisar(
            de=None, ate=None, subsistema=None, solicitante_id="teste-ev"
        )
        sessao_db.flush()

        depois = int(
            sessao_db.execute(
                select(func.count()).select_from(EvidenceAssociation)
            ).scalar_one()
        )
        assert depois == antes
