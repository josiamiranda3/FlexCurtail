"""Testes de conversa e integridade do Gemini Copilot.

Cobrem os cenários 19–28 da especificação, contra o banco de teste real.

O mais importante deste arquivo é `TestIntegridade`: ele mede as contagens do
banco ANTES e DEPOIS de uma conversa completa com ferramentas executadas. É a
única prova de que o Copilot é somente leitura que não depende de inspeção de
código-fonte.
"""

from __future__ import annotations

import json
import os
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text

from app.application.copilot_gemini import (
    MAX_HISTORICO,
    CopilotGemini,
    montar_resposta,
)
from app.core.errors import NaoEncontrado
from app.infrastructure.gemini import GeminiCliente
from app.persistence.schema import (
    CopilotConversation,
    CopilotMessage,
    EvidenceAssociation,
    Reconciliation,
)

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip(),
        reason="FLEXCURTAIL_DATABASE_URL nao definida",
    ),
]


class RespostaTexto:
    def __init__(self, texto: str) -> None:
        self.status_code = 200
        self.text = ""
        self._texto = texto

    def json(self) -> Any:
        return {
            "candidates": [
                {"content": {"parts": [{"text": self._texto}]}, "finishReason": "STOP"}
            ],
            "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 90},
        }


class RespostaTool:
    def __init__(self, nome: str, args: dict[str, Any]) -> None:
        self.status_code = 200
        self.text = ""
        self._nome = nome
        self._args = args

    def json(self) -> Any:
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"functionCall": {"name": self._nome, "args": self._args}}
                        ]
                    },
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {"promptTokenCount": 400, "candidatesTokenCount": 60},
        }


class Transporte:
    def __init__(self, respostas: list[Any]) -> None:
        self.respostas = list(respostas)
        self.chamadas: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas.append(kwargs.get("json", {}))
        if not self.respostas:
            return RespostaTexto("resposta padrao")
        return self.respostas.pop(0)


def _cliente(respostas: list[Any]) -> tuple[GeminiCliente, Transporte]:
    t = Transporte(respostas)
    c = GeminiCliente(
        api_key="chave-teste-ficticia",
        base_url="https://example.invalid",
        _transporte=t,
        _estado_circuito={},
        max_tentativas=1,
    )
    return c, t


@pytest.fixture
def sessao_db():
    from app.core.db import sessao

    with sessao("teste-copilot") as s:
        yield s


@pytest.fixture(autouse=True)
def limpar(sessao_db):
    sessao_db.execute(delete(CopilotMessage))
    sessao_db.execute(delete(CopilotConversation))
    sessao_db.flush()
    yield
    sessao_db.execute(delete(CopilotMessage))
    sessao_db.execute(delete(CopilotConversation))


# ================================================ 19. CONVERSA: criar/recuperar
class TestConversa:
    def test_cria_conversa(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        conv = cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id=None)
        assert conv.id.startswith("CV-")
        assert conv.usuario_id == "u1"

    def test_recupera_conversa_existente(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        c1 = cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id=None)
        c2 = cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id=c1.id)
        assert c1.id == c2.id

    def test_conversa_inexistente_404(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        with pytest.raises(NaoEncontrado):
            cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id="CV-nao-existe")


# ================================================ 20. ISOLAMENTO ENTRE USUÁRIOS
class TestIsolamento:
    def test_usuario_nao_alcanca_conversa_alheia(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        conv = cop.obter_ou_criar_conversa(usuario_id="dono", conversa_id=None)

        with pytest.raises(NaoEncontrado):
            cop.obter_ou_criar_conversa(
                usuario_id="intruso", conversa_id=conv.id
            )

    def test_cada_usuario_tem_sua_conversa(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        a = cop.obter_ou_criar_conversa(usuario_id="ana", conversa_id=None)
        b = cop.obter_ou_criar_conversa(usuario_id="bia", conversa_id=None)
        assert a.id != b.id
        assert a.usuario_id != b.usuario_id


# ================================================ 21. HISTÓRICO
class TestHistorico:
    def test_historico_vazio(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        conv = cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id=None)
        assert cop.historico(conv.id) == []

    def test_historico_em_ordem_cronologica(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        conv = cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id=None)
        cop._gravar_mensagem(conv.id, "user", "primeira", [])
        cop._gravar_mensagem(conv.id, "assistant", "resposta um", [])
        cop._gravar_mensagem(conv.id, "user", "segunda", [])

        h = cop.historico(conv.id)
        assert [m.conteudo for m in h] == ["primeira", "resposta um", "segunda"]

    def test_historico_limitado(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        conv = cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id=None)
        for i in range(MAX_HISTORICO + 5):
            cop._gravar_mensagem(conv.id, "user", f"msg {i}", [])
        assert len(cop.historico(conv.id)) == MAX_HISTORICO

    def test_historico_vira_turnos(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        conv = cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id=None)
        cop._gravar_mensagem(conv.id, "user", "pergunta", [])
        cop._gravar_mensagem(conv.id, "assistant", "resposta", [])

        turnos = cop._montar_turnos(cop.historico(conv.id))
        assert turnos[0]["role"] == "user"
        assert turnos[1]["role"] == "model", "assistant mapeia para 'model'"


# ================================================ 22. CONTINUIDADE
class TestContinuidade:
    def test_pergunta_complementar_mantem_conversa(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        c, t = _cliente(
            [RespostaTexto("Ha 26844 associacoes."), RespostaTexto("No mes passado eram outras.")]
        )
        cop = CopilotGemini(sessao_db, cliente=c)

        r1 = cop.conversar(usuario_id="u1", mensagem="quantas associacoes existem?")
        r2 = cop.conversar(
            usuario_id="u1",
            mensagem="e no ultimo mes?",
            conversa_id=r1.conversa_id,
        )

        assert r1.conversa_id == r2.conversa_id, "deve continuar a mesma conversa"
        # A segunda chamada deve carregar o histórico anterior.
        segundo = t.chamadas[1]
        textos = json.dumps(segundo)
        assert "quantas associacoes" in textos, "historico deve ir ao modelo"

    def test_conversa_persiste_apos_restart(self, sessao_db) -> None:
        cop = CopilotGemini(sessao_db)
        conv = cop.obter_ou_criar_conversa(usuario_id="u1", conversa_id=None)
        cop._gravar_mensagem(conv.id, "user", "guardada", [])
        sessao_db.flush()

        # Nova instância simula outro processo.
        cop2 = CopilotGemini(sessao_db)
        h = cop2.historico(conv.id)
        assert any(m.conteudo == "guardada" for m in h)


# ================================================ 23. MENSAGEM PERSISTIDA
class TestMensagens:
    def test_pergunta_gravada_mesmo_sem_chave(self, sessao_db) -> None:
        t = Transporte([])
        c = GeminiCliente(
            api_key="", base_url="https://x.invalid", _transporte=t,
            _estado_circuito={},
        )
        cop = CopilotGemini(sessao_db, cliente=c)
        cop.verificar_limites = lambda u: None  # type: ignore[method-assign]

        r = cop.conversar(usuario_id="u1", mensagem="minha pergunta")
        assert r.estado == "CONFIGURACAO_AUSENTE"
        assert len(t.chamadas) == 0

        h = cop.historico(r.conversa_id)
        assert any(m.conteudo == "minha pergunta" for m in h), (
            "a pergunta deve ser registrada mesmo quando falha"
        )


# ================================================ 24–28. INTEGRIDADE
class TestIntegridade:
    """Prova material: contagens antes e depois de conversa com ferramentas."""

    def _contagens(self, s) -> dict[str, int]:
        return {
            "reconciliation": int(
                s.execute(select(func.count()).select_from(Reconciliation)).scalar_one()
            ),
            "evidence": int(
                s.execute(
                    select(func.count()).select_from(EvidenceAssociation)
                ).scalar_one()
            ),
            "audit": int(
                s.execute(text("select count(*) from audit_event")).scalar_one()
            ),
        }

    def test_conversa_com_ferramentas_nao_altera_dominio(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        antes = self._contagens(sessao_db)

        c, _t = _cliente(
            [
                RespostaTool("resumo_geral", {}),
                RespostaTool("resumo_por_veredito", {}),
                RespostaTool("concentracao_por_subsistema", {}),
                RespostaTexto("Analise concluida."),
            ]
        )
        cop = CopilotGemini(sessao_db, cliente=c)
        cop.verificar_limites = lambda u: None  # type: ignore[method-assign]

        r = cop.conversar(
            usuario_id="u1", mensagem="resuma a base por subsistema"
        )
        sessao_db.flush()

        assert r.estado == "CONCLUIDA"
        assert len(r.ferramentas) == 3, "tres ferramentas executadas"
        assert all(f.sucesso for f in r.ferramentas)

        depois = self._contagens(sessao_db)
        assert depois == antes, (
            f"Copilot alterou dados de dominio: {antes} -> {depois}"
        )

    def test_vereditos_inalterados(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        antes = dict(
            sessao_db.execute(
                select(Reconciliation.id, Reconciliation.veredito).limit(50)
            ).all()
        )
        c, _t = _cliente([RespostaTexto("ok")])
        cop = CopilotGemini(sessao_db, cliente=c)
        cop.verificar_limites = lambda u: None  # type: ignore[method-assign]
        cop.conversar(usuario_id="u1", mensagem="q")
        sessao_db.flush()

        depois = dict(
            sessao_db.execute(
                select(Reconciliation.id, Reconciliation.veredito).limit(50)
            ).all()
        )
        assert antes == depois

    def test_evidencias_inalteradas(self, sessao_db) -> None:
        if not _tem_dados(sessao_db):
            pytest.skip("banco de teste sem reconciliacoes")

        antes = int(
            sessao_db.execute(
                select(func.count()).select_from(EvidenceAssociation)
            ).scalar_one()
        )
        c, _t = _cliente([RespostaTexto("ok")])
        cop = CopilotGemini(sessao_db, cliente=c)
        cop.verificar_limites = lambda u: None  # type: ignore[method-assign]
        cop.conversar(usuario_id="u1", mensagem="q")
        sessao_db.flush()

        depois = int(
            sessao_db.execute(
                select(func.count()).select_from(EvidenceAssociation)
            ).scalar_one()
        )
        assert depois == antes

    def test_so_escreve_nas_tabelas_do_copilot(self, sessao_db) -> None:
        antes_conv = int(
            sessao_db.execute(
                select(func.count()).select_from(CopilotConversation)
            ).scalar_one()
        )
        antes_msg = int(
            sessao_db.execute(
                select(func.count()).select_from(CopilotMessage)
            ).scalar_one()
        )

        c, _t = _cliente([RespostaTexto("oi")])
        cop = CopilotGemini(sessao_db, cliente=c)
        cop.verificar_limites = lambda u: None  # type: ignore[method-assign]
        cop.conversar(usuario_id="u1", mensagem="q")
        sessao_db.flush()

        assert int(
            sessao_db.execute(
                select(func.count()).select_from(CopilotConversation)
            ).scalar_one()
        ) == antes_conv + 1
        # pergunta + resposta
        assert int(
            sessao_db.execute(
                select(func.count()).select_from(CopilotMessage)
            ).scalar_one()
        ) == antes_msg + 2


# ================================================ 29. RESPOSTA / CONTRATO
class TestContrato:
    def test_montar_resposta_separa_blocos(self, sessao_db) -> None:
        from app.application.copilot_gemini import ResultadoCopilot

        r = ResultadoCopilot(
            conversa_id="CV-x",
            resposta="texto",
            estado="CONCLUIDA",
            detalhe="",
        )
        out = montar_resposta(r)
        assert out.conversa_id == "CV-x"
        assert out.estado.estado == "CONCLUIDA"
        assert out.fundamentada_em_dados is False

    def test_fundamentada_quando_houve_tool(self) -> None:
        from app.api.schemas_copilot import UsoFerramenta
        from app.application.copilot_gemini import ResultadoCopilot

        r = ResultadoCopilot(
            conversa_id="CV-x",
            resposta="texto",
            ferramentas=[UsoFerramenta(nome="resumo_geral", sucesso=True)],
            estado="CONCLUIDA",
        )
        assert montar_resposta(r).fundamentada_em_dados is True

    def test_ferramenta_falha_nao_fundamenta(self) -> None:
        from app.api.schemas_copilot import UsoFerramenta
        from app.application.copilot_gemini import ResultadoCopilot

        r = ResultadoCopilot(
            conversa_id="CV-x",
            resposta="texto",
            ferramentas=[
                UsoFerramenta(nome="x", sucesso=False, erro="falhou")
            ],
            estado="CONCLUIDA",
        )
        assert montar_resposta(r).fundamentada_em_dados is False


def _tem_dados(s) -> bool:
    n = s.execute(select(func.count()).select_from(Reconciliation)).scalar_one()
    return int(n) > 0
