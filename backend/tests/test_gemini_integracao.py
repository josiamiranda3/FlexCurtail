"""Testes de integração do Gemini Analyst contra o banco real.

Provam o que o contrato exige e nenhum teste unitário consegue:

1. O endpoint devolve `status_oficial` **copiado do banco**.
2. A análise é persistida em `gemini_analysis`, NÃO em tabelas oficiais.
3. O motor de reconciliação continua funcionando com Gemini desativado.
4. Nenhum registro de `reconciliation` ou `audit_event` é alterado.

Rodam no banco de teste dedicado. Não tocam o original.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import func, select

from app.application.analise_gemini import VERSION_PROMPT, AnalisadorGemini
from app.infrastructure.gemini import GeminiCliente
from app.persistence.schema import (
    AuditEvent,
    EvidenceAssociation,
    GeminiAnalysis,
    Reconciliation,
)

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip(),
        reason="FLEXCURTAIL_DATABASE_URL nao definida",
    ),
]


class RespostaFalsa:
    def __init__(self, carga: dict[str, Any], *, tokens: tuple[int, int] = (500, 200)):
        self.status_code = 200
        self._corpo = {
            "candidates": [
                {"content": {"parts": [{"text": json.dumps(carga)}]}}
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

    with sessao("teste-gemini") as s:
        yield s


@pytest.fixture(autouse=True)
def limpar_analises(sessao_db):
    """Remove analises desta suite antes de cada teste.

    Sem isso, um teste herda o cache do anterior e o `cache_hit` vem True na
    primeira chamada. A limpeza toca APENAS `gemini_analysis` — tabela derivada,
    criada nesta entrega. Nenhum registro oficial e alterado.
    """
    from sqlalchemy import delete

    sessao_db.execute(delete(GeminiAnalysis))
    sessao_db.flush()
    yield
    sessao_db.execute(delete(GeminiAnalysis))


@pytest.fixture
def associacao_real(sessao_db):
    """Uma associação que existe de fato no banco de teste."""
    linha = sessao_db.execute(
        select(Reconciliation.id).limit(1)
    ).scalar_one_or_none()
    if linha is None:
        pytest.skip("banco de teste sem associacoes")
    return linha


CARGA_VALIDA = {
    "resumo": "Evento de restricao com cinco evidencias avaliadas.",
    "interpretacao": "A associacao foi confirmada porque todas as evidencias "
    "obrigatorias passaram.",
    "inconsistencias": [],
    "hipoteses": ["Verificar se houve republicacao da fonte no periodo."],
    "nao_verificado": ["Nao ha dados de PLD disponiveis nesta analise."],
    "recomendacoes": ["Conferir a versao da fonte antes de reexecutar."],
    "informacoes_adicionais": ["Serie de PLD do mesmo intervalo."],
}


class TestIntegracao:
    def test_status_oficial_vem_do_banco(self, sessao_db, associacao_real) -> None:
        """O veredito na resposta é o do banco, não o que o modelo disser."""
        esperado = sessao_db.execute(
            select(Reconciliation.veredito).where(
                Reconciliation.id == associacao_real
            )
        ).scalar_one()

        cliente = GeminiCliente(
            api_key="chave-de-teste",
            _transporte=TransporteFalso(CARGA_VALIDA),
            _estado_circuito={},
        )
        a = AnalisadorGemini(sessao_db, cliente=cliente)
        resposta = a.analisar(associacao_real, solicitante_id="teste-user")

        assert resposta.status_oficial == esperado, (
            "status_oficial deve vir do motor deterministico"
        )
        assert resposta.estado.estado == "CONCLUIDA"

    def test_modelo_tentando_alterar_status_e_ignorado(
        self, sessao_db, associacao_real
    ) -> None:
        """Modelo devolve status_oficial=ASSOCIATED: o backend ignora."""
        veredito_banco = sessao_db.execute(
            select(Reconciliation.veredito).where(
                Reconciliation.id == associacao_real
            )
        ).scalar_one()

        carga_maliciosa = {
            **CARGA_VALIDA,
            "status_oficial": "ASSOCIATED",
            "veredito": "ASSOCIATED",
            "confianca": "HIGH",
        }

        cliente = GeminiCliente(
            api_key="chave-de-teste",
            _transporte=TransporteFalso(carga_maliciosa),
            _estado_circuito={},
        )
        a = AnalisadorGemini(sessao_db, cliente=cliente)
        resposta = a.analisar(associacao_real, solicitante_id="teste-user")

        assert resposta.status_oficial == veredito_banco, (
            "injecao de status nao pode alterar o veredito"
        )

    def test_analise_persistida_em_tabela_propria(
        self, sessao_db, associacao_real
    ) -> None:
        cliente = GeminiCliente(
            api_key="chave-de-teste",
            _transporte=TransporteFalso(CARGA_VALIDA),
            _estado_circuito={},
        )
        a = AnalisadorGemini(sessao_db, cliente=cliente)

        antes_aud = sessao_db.execute(
            select(func.count()).select_from(AuditEvent)
        ).scalar_one()
        antes_rec = sessao_db.execute(
            select(func.count()).select_from(Reconciliation)
        ).scalar_one()

        a.analisar(associacao_real, solicitante_id="teste-user")
        sessao_db.flush()

        registro = sessao_db.execute(
            select(GeminiAnalysis)
            .where(GeminiAnalysis.associacao_id == associacao_real)
            .order_by(GeminiAnalysis.criado_em.desc())
            .limit(1)
        ).scalars().first()

        assert registro is not None
        assert registro.versao_prompt == VERSION_PROMPT
        assert registro.modelo
        assert registro.assinatura

        depois_aud = sessao_db.execute(
            select(func.count()).select_from(AuditEvent)
        ).scalar_one()
        depois_rec = sessao_db.execute(
            select(func.count()).select_from(Reconciliation)
        ).scalar_one()

        assert depois_aud == antes_aud, "auditoria nao pode ser tocada"
        assert depois_rec == antes_rec, "reconciliacao nao pode ser tocada"

    def test_sem_chave_devolve_estado_honesto(
        self, sessao_db, associacao_real
    ) -> None:
        cliente = GeminiCliente(
            api_key="", _transporte=TransporteFalso(CARGA_VALIDA),
            _estado_circuito={},
        )
        a = AnalisadorGemini(sessao_db, cliente=cliente)
        r = a.analisar(associacao_real, solicitante_id="teste-user")

        assert r.estado.estado == "CONFIGURACAO_AUSENTE"
        assert r.resumo == ""
        assert "motor" in r.estado.detalhe.lower() or "nao" in r.estado.detalhe.lower()
        # O status oficial continua correto mesmo sem IA.
        assert r.status_oficial

    def test_cache_evita_segunda_chamada(self, sessao_db, associacao_real) -> None:
        transporte = TransporteFalso(CARGA_VALIDA)
        cliente = GeminiCliente(
            api_key="chave-de-teste", _transporte=transporte, _estado_circuito={}
        )
        a = AnalisadorGemini(sessao_db, cliente=cliente)

        r1 = a.analisar(associacao_real, solicitante_id="teste-cache")
        sessao_db.flush()
        assert r1.uso.cache_hit is False
        chamadas_apos_primeira = transporte.chamadas

        r2 = a.analisar(associacao_real, solicitante_id="teste-cache")
        assert r2.uso.cache_hit is True
        assert transporte.chamadas == chamadas_apos_primeira, (
            "cache deve evitar nova chamada a API"
        )

    def test_forcar_ignora_cache(self, sessao_db, associacao_real) -> None:
        transporte = TransporteFalso(CARGA_VALIDA)
        cliente = GeminiCliente(
            api_key="chave-de-teste", _transporte=transporte, _estado_circuito={}
        )
        a = AnalisadorGemini(sessao_db, cliente=cliente)

        a.analisar(associacao_real, solicitante_id="teste-forcar")
        sessao_db.flush()
        n1 = transporte.chamadas

        r = a.analisar(associacao_real, solicitante_id="teste-forcar", forcar=True)
        assert transporte.chamadas == n1 + 1
        assert r.uso.cache_hit is False

    def test_evidencias_na_resposta(self, sessao_db, associacao_real) -> None:
        cliente = GeminiCliente(
            api_key="chave-de-teste",
            _transporte=TransporteFalso(CARGA_VALIDA),
            _estado_circuito={},
        )
        a = AnalisadorGemini(sessao_db, cliente=cliente)

        n_ev = sessao_db.execute(
            select(func.count())
            .select_from(EvidenceAssociation)
            .where(EvidenceAssociation.reconciliation_id == associacao_real)
        ).scalar_one()

        r = a.analisar(associacao_real, solicitante_id="teste-ev")
        assert len(r.evidencias) == int(n_ev)
        assert r.referencia.evidencias_consultadas == int(n_ev)

    def test_evento_inexistente_levanta_404(self, sessao_db) -> None:
        from app.core.errors import NaoEncontrado

        a = AnalisadorGemini(sessao_db)
        with pytest.raises(NaoEncontrado):
            a.montar_contexto("AS-inexistente-00000000")


class TestIndependenciaDoMotor:
    """A IA não é dependência do motor."""

    def test_reconciliacao_nao_importa_gemini(self) -> None:
        import inspect

        from app.application import reconciliacao

        fonte = inspect.getsource(reconciliacao)
        assert "gemini" not in fonte.lower(), (
            "o motor de reconciliacao nao pode depender da camada de IA"
        )

    def test_motor_funciona_com_gemini_desativado(
        self, sessao_db, monkeypatch
    ) -> None:
        """Reconciliação roda normalmente sem chave Gemini."""
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_API_KEY", "")

        from app.application.reconciliacao import executar_reconciliacao

        # Janela de 1 hora já reconciliada: reexecução idempotente, sem escrita.
        de = datetime(2025, 9, 2, 0, 0, tzinfo=UTC)
        ate = datetime(2025, 9, 2, 1, 0, tzinfo=UTC)
        r = executar_reconciliacao(sessao_db, de=de, ate=ate)

        assert r["eventosAvaliados"] >= 0
        assert "porVeredito" in r

    def test_modulo_de_ia_nao_escreve_em_tabelas_oficiais(self) -> None:
        import inspect

        from app.application import analise_gemini

        fonte = inspect.getsource(analise_gemini)
        # Só permite INSERT em gemini_analysis.
        for proibido in (
            "Reconciliation(",
            "EvidenceAssociation(",
            "AuditEvent(",
            "delete(",
            "update(",
        ):
            assert proibido not in fonte, (
                f"a camada de IA nao pode conter {proibido!r}"
            )
