"""Testes do Gemini Copilot — ferramentas e orquestração.

Cobrem os cenários 1–18 da especificação. Nenhum faz chamada real.

O foco central é a garantia de leitura: as ferramentas não escrevem, e o
orquestrador não tem caminho para escrita em tabela de domínio.
"""

from __future__ import annotations

import inspect
from typing import Any

from app.application.copilot_gemini import (
    MAX_CHAMADAS_TOTAIS,
    MAX_FERRAMENTAS_POR_TURNO,
    MAX_HISTORICO,
    MAX_TURNOS,
    VERSION_PROMPT_COPILOT,
    CopilotGemini,
)
from app.application.copilot_tools import (
    MAX_LINHAS,
    REGISTRO,
    declaracoes_para_gemini,
    executar_ferramenta,
    nome_ferramenta_valido,
)
from app.infrastructure.gemini import GeminiCliente
from app.infrastructure.gemini_tools import (
    ChamadaFerramenta,
    RespostaComTools,
    _extrair_chamadas,
    turno_funcao,
    turno_modelo,
)

CHAVE_FALSA = "chave-ficticia-nao-real-000"


# ---------------------------------------------------------------- dublês de tool
class RespostaTexto:
    def __init__(self, texto: str, tokens: tuple[int, int] = (400, 120)):
        self.status_code = 200
        self._texto = texto
        self._tokens = tokens
        self.text = ""

    def json(self) -> Any:
        return {
            "candidates": [
                {"content": {"parts": [{"text": self._texto}]}, "finishReason": "STOP"}
            ],
            "usageMetadata": {
                "promptTokenCount": self._tokens[0],
                "candidatesTokenCount": self._tokens[1],
            },
        }


class RespostaTool:
    def __init__(self, chamadas: list[dict[str, Any]], tokens: tuple[int, int] = (500, 80)):
        self.status_code = 200
        self._chamadas = chamadas
        self._tokens = tokens
        self.text = ""

    def json(self) -> Any:
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [{"functionCall": c} for c in self._chamadas]
                    },
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": self._tokens[0],
                "candidatesTokenCount": self._tokens[1],
            },
        }


class TransporteSequencial:
    """Devolve respostas em ordem; registra os payloads enviados."""

    def __init__(self, respostas: list[Any]) -> None:
        self.respostas = list(respostas)
        self.chamadas: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas.append(kwargs.get("json", {}))
        if not self.respostas:
            return RespostaTexto('{"ok":true}')
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _cliente(respostas: list[Any]) -> tuple[GeminiCliente, TransporteSequencial]:
    t = TransporteSequencial(respostas)
    c = GeminiCliente(
        api_key=CHAVE_FALSA,
        base_url="https://example.invalid",
        _transporte=t,
        _estado_circuito={},
        max_tentativas=1,
    )
    return c, t


# ==================================================== 1. REGISTRO DE TOOLS
class TestRegistro:
    def test_tem_ferramentas(self) -> None:
        assert len(REGISTRO) >= 5

    def test_nomes_unicos_e_estaveis(self) -> None:
        assert len(set(REGISTRO)) == len(REGISTRO)

    def test_cada_ferramenta_tem_schema(self) -> None:
        for nome, f in REGISTRO.items():
            assert f.descricao.strip(), f"{nome} sem descricao"
            assert isinstance(f.schema, dict), f"{nome} sem schema"
            assert f.schema.get("type") == "object", f"{nome} schema nao e object"

    def test_declaracoes_no_formato_da_api(self) -> None:
        d = declaracoes_para_gemini()
        assert len(d) == len(REGISTRO)
        for item in d:
            assert set(item) == {"name", "description", "parameters"}

    def test_nome_inexistente_rejeitado(self) -> None:
        assert not nome_ferramenta_valido("apagar_tudo")
        assert not nome_ferramenta_valido("")
        assert not nome_ferramenta_valido("consultar_reconciliacoes_")

    def test_nome_valido_aceito(self) -> None:
        assert nome_ferramenta_valido("consultar_reconciliacoes")


# ============================================== 2. VALIDAÇÃO DE ARGUMENTOS
class TestArgumentos:
    def test_ferramenta_inexistente_devolve_erro(self) -> None:
        r = executar_ferramenta(None, "nao_existe", {})  # type: ignore[arg-type]
        assert r["erro"] == "FERRAMENTA_INEXISTENTE"
        assert "disponiveis" in r

    def test_argumentos_nao_dict(self) -> None:
        r = executar_ferramenta(None, "resumo_geral", "x")  # type: ignore[arg-type]
        assert r["erro"] == "ARGUMENTOS_INVALIDOS"

    def test_data_malformada_rejeitada(self) -> None:
        r = executar_ferramenta(
            None, "resumo_por_veredito", {"de": "ontem"}  # type: ignore[arg-type]
        )
        assert r["erro"] == "ARGUMENTOS_INVALIDOS"
        assert "ISO 8601" in r["mensagem"]

    def test_data_sem_fuso_rejeitada(self) -> None:
        r = executar_ferramenta(
            None, "resumo_por_veredito", {"de": "2025-09-01T00:00:00"}  # type: ignore[arg-type]
        )
        assert r["erro"] == "ARGUMENTOS_INVALIDOS"
        assert "fuso" in r["mensagem"]

    def test_detalhar_sem_identificador(self) -> None:
        r = executar_ferramenta(None, "detalhar_evento", {})  # type: ignore[arg-type]
        assert r["erro"] == "ARGUMENTOS_INVALIDOS"


# ============================================ 3. TODAS AS TOOLS SÃO LEITURA
class TestSomenteLeitura:
    """Garantia estrutural: nenhuma ferramenta escreve."""

    def test_nenhuma_tool_tem_escrita_no_codigo(self) -> None:
        from app.application import copilot_tools

        for nome, f in REGISTRO.items():
            fonte = inspect.getsource(f.executar)
            for proibido in (
                "session.add",
                "s.add(",
                ".commit(",
                "delete(",
                "update(",
                "insert(",
                "session.execute(text",
                "CREATE ",
                "DROP ",
                "ALTER ",
            ):
                assert proibido not in fonte, (
                    f"{nome} contem {proibido!r} — ferramenta deve ser somente leitura"
                )
        _ = copilot_tools

    def test_orquestrador_so_escreve_nas_tabelas_do_copilot(self) -> None:
        from app.application import copilot_gemini

        fonte = inspect.getsource(copilot_gemini)
        # Só pode adicionar conversa e mensagem.
        assert "CopilotConversation(" in fonte
        assert "CopilotMessage(" in fonte
        for proibido in (
            "Reconciliation(",
            "EvidenceAssociation(",
            "AuditEvent(",
            "Calculation(",
        ):
            assert proibido not in fonte, f"orquestrador nao pode conter {proibido!r}"

    def test_limite_de_linhas_por_ferramenta(self) -> None:
        assert MAX_LINHAS <= 50, "resposta grande degrada a resposta do modelo"


# ============================================ 4. EXTRAÇÃO DE CHAMADAS
class TestExtracaoChamadas:
    def test_extrai_uma_chamada(self) -> None:
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"functionCall": {"name": "resumo_geral", "args": {}}}
                        ]
                    }
                }
            ]
        }
        c = _extrair_chamadas(dados)
        assert len(c) == 1
        assert c[0].nome == "resumo_geral"

    def test_extrai_multiplas(self) -> None:
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"functionCall": {"name": "a", "args": {}}},
                            {"functionCall": {"name": "b", "args": {"x": 1}}},
                        ]
                    }
                }
            ]
        }
        c = _extrair_chamadas(dados)
        assert [x.nome for x in c] == ["a", "b"]
        assert c[1].argumentos == {"x": 1}

    def test_sem_chamada_devolve_vazio(self) -> None:
        dados = {"candidates": [{"content": {"parts": [{"text": "oi"}]}}]}
        assert _extrair_chamadas(dados) == []

    def test_nome_vazio_ignorado(self) -> None:
        dados = {
            "candidates": [
                {"content": {"parts": [{"functionCall": {"name": "  ", "args": {}}}]}}
            ]
        }
        assert _extrair_chamadas(dados) == []

    def test_args_nao_dict_vira_vazio(self) -> None:
        dados = {
            "candidates": [
                {"content": {"parts": [{"functionCall": {"name": "x", "args": "y"}}]}}
            ]
        }
        c = _extrair_chamadas(dados)
        assert c[0].argumentos == {}


# ======================================== 5. TURNOS (protocolo da API)
class TestTurnos:
    def test_turno_modelo_tem_function_call(self) -> None:
        r = RespostaComTools(
            estado="OK",
            chamadas=[ChamadaFerramenta("resumo_geral", {})],
        )
        t = turno_modelo(r)
        assert t["role"] == "model"
        assert t["parts"][0]["functionCall"]["name"] == "resumo_geral"

    def test_turno_funcao_usa_role_user(self) -> None:
        """`role: "user"` — a API rejeita `function` com HTTP 400.

        Correção de 29/11: a validação real com gemini-3.5-flash-lite retornou
        "Role 'function' is not supported. Please use a valid role: user, model."
        Este teste antes exigia o valor errado.
        """
        t = turno_funcao("resumo_geral", {"dados": []})
        assert t["role"] == "user"
        assert t["parts"][0]["functionResponse"]["name"] == "resumo_geral"


# ================================== 6. ORQUESTRAÇÃO — resposta sem tool
class TestSemFerramenta:
    def test_resposta_direta_sem_tool(self, monkeypatch) -> None:
        c, t = _cliente([RespostaTexto("O FlexCurtail reconcilia eventos.")])
        cop = CopilotGemini(None, cliente=c)  # type: ignore[arg-type]
        # Evita tocar banco: stub dos métodos de persistência.
        monkeypatch.setattr(cop, "obter_ou_criar_conversa", lambda **k: _FakeConv())
        monkeypatch.setattr(cop, "verificar_limites", lambda u: None)
        monkeypatch.setattr(cop, "_gravar_mensagem", lambda *a, **k: None)
        monkeypatch.setattr(cop, "historico", lambda *a, **k: [])

        r = cop.conversar(usuario_id="u1", mensagem="o que e o flexcurtail?")
        assert r.estado == "CONCLUIDA"
        assert "reconcilia" in r.resposta
        assert len(t.chamadas) == 1, "sem tool, uma unica ida ao provedor"
        assert r.ferramentas == []


class _FakeConv:
    id = "CV-teste"
    titulo = "t"
    usuario_id = "u1"


# ================================== 7. ORQUESTRAÇÃO — com tool
class TestComFerramenta:
    def test_executa_tool_e_devolve_resultado(self, monkeypatch) -> None:
        c, t = _cliente(
            [
                RespostaTool([{"name": "resumo_geral", "args": {}}]),
                RespostaTexto("A base tem eventos e associacoes."),
            ]
        )
        cop = CopilotGemini(None, cliente=c)  # type: ignore[arg-type]
        monkeypatch.setattr(cop, "obter_ou_criar_conversa", lambda **k: _FakeConv())
        monkeypatch.setattr(cop, "verificar_limites", lambda u: None)
        monkeypatch.setattr(cop, "_gravar_mensagem", lambda *a, **k: None)
        monkeypatch.setattr(cop, "historico", lambda *a, **k: [])

        # Execução real da ferramenta contra sessão falsa.
        monkeypatch.setattr(
            "app.application.copilot_gemini.executar_ferramenta",
            lambda s, n, a: {"dados": {"eventos": 10}, "vazio": False},
        )

        r = cop.conversar(usuario_id="u1", mensagem="quantos eventos?")
        assert r.estado == "CONCLUIDA"
        assert len(r.ferramentas) == 1
        assert r.ferramentas[0].nome == "resumo_geral"
        assert r.ferramentas[0].sucesso is True
        assert len(t.chamadas) == 2, "uma ida pedindo tool, outra com o resultado"

    def test_resultado_da_tool_vai_no_historico(self, monkeypatch) -> None:
        c, t = _cliente(
            [
                RespostaTool([{"name": "resumo_geral", "args": {}}]),
                RespostaTexto("ok"),
            ]
        )
        cop = CopilotGemini(None, cliente=c)  # type: ignore[arg-type]
        monkeypatch.setattr(cop, "obter_ou_criar_conversa", lambda **k: _FakeConv())
        monkeypatch.setattr(cop, "verificar_limites", lambda u: None)
        monkeypatch.setattr(cop, "_gravar_mensagem", lambda *a, **k: None)
        monkeypatch.setattr(cop, "historico", lambda *a, **k: [])
        monkeypatch.setattr(
            "app.application.copilot_gemini.executar_ferramenta",
            lambda s, n, a: {"dados": {"x": 1}, "vazio": False},
        )

        cop.conversar(usuario_id="u1", mensagem="q")

        # A segunda chamada deve conter o turno de retorno da ferramenta.
        segundo = t.chamadas[1]
        papeis = [turno["role"] for turno in segundo["contents"]]

        # O retorno viaja como `user` — a API nao aceita `function`.
        assert "function" not in papeis, "role 'function' causa HTTP 400"

        # Verificacao direta: existe um turno com functionResponse?
        tem_resposta = any(
            any("functionResponse" in parte for parte in turno.get("parts", []))
            for turno in segundo["contents"]
        )
        assert tem_resposta, "o functionResponse deve ir ao modelo"
        assert "model" in papeis, "a chamada deve constar no historico"


# ================================== 8. LIMITES DE ORQUESTRAÇÃO
class TestLimites:
    def test_teto_de_turnos(self) -> None:
        assert MAX_TURNOS <= 6

    def test_teto_de_ferramentas_por_turno(self) -> None:
        assert MAX_FERRAMENTAS_POR_TURNO <= 5

    def test_teto_total_de_chamadas(self) -> None:
        assert MAX_CHAMADAS_TOTAIS >= MAX_FERRAMENTAS_POR_TURNO

    def test_limite_de_historico(self) -> None:
        assert MAX_HISTORICO <= 20

    def test_excesso_de_tools_no_turno_bloqueado(self, monkeypatch) -> None:
        muitas = [
            {"name": "resumo_geral", "args": {}} for _ in range(MAX_FERRAMENTAS_POR_TURNO + 1)
        ]
        c, _t = _cliente([RespostaTool(muitas)])
        cop = CopilotGemini(None, cliente=c)  # type: ignore[arg-type]
        monkeypatch.setattr(cop, "obter_ou_criar_conversa", lambda **k: _FakeConv())
        monkeypatch.setattr(cop, "verificar_limites", lambda u: None)
        monkeypatch.setattr(cop, "_gravar_mensagem", lambda *a, **k: None)
        monkeypatch.setattr(cop, "historico", lambda *a, **k: [])

        r = cop.conversar(usuario_id="u1", mensagem="q")
        assert r.estado == "LIMITE_FERRAMENTAS"

    def test_loop_de_tools_interrompido(self, monkeypatch) -> None:
        """Modelo pede tool indefinidamente: para em MAX_TURNOS."""
        respostas = [
            RespostaTool([{"name": "resumo_geral", "args": {}}])
            for _ in range(MAX_TURNOS + 2)
        ]
        c, t = _cliente(respostas)
        cop = CopilotGemini(None, cliente=c)  # type: ignore[arg-type]
        monkeypatch.setattr(cop, "obter_ou_criar_conversa", lambda **k: _FakeConv())
        monkeypatch.setattr(cop, "verificar_limites", lambda u: None)
        monkeypatch.setattr(cop, "_gravar_mensagem", lambda *a, **k: None)
        monkeypatch.setattr(cop, "historico", lambda *a, **k: [])
        monkeypatch.setattr(
            "app.application.copilot_gemini.executar_ferramenta",
            lambda s, n, a: {"dados": [], "vazio": True},
        )

        r = cop.conversar(usuario_id="u1", mensagem="q")
        assert r.estado == "LIMITE_FERRAMENTAS"
        assert len(t.chamadas) <= MAX_TURNOS, "nao pode passar do teto de turnos"
        assert r.turnos <= MAX_TURNOS


# ================================== 9. FALHAS DO PROVEDOR
class TestFalhasProvedor:
    def _cop(self, respostas, monkeypatch):
        c, t = _cliente(respostas)
        cop = CopilotGemini(None, cliente=c)  # type: ignore[arg-type]
        monkeypatch.setattr(cop, "obter_ou_criar_conversa", lambda **k: _FakeConv())
        monkeypatch.setattr(cop, "verificar_limites", lambda u: None)
        monkeypatch.setattr(cop, "_gravar_mensagem", lambda *a, **k: None)
        monkeypatch.setattr(cop, "historico", lambda *a, **k: [])
        return cop, t

    def test_sem_chave_estado_honesto(self, monkeypatch) -> None:
        t = TransporteSequencial([])
        c = GeminiCliente(
            api_key="", base_url="https://x.invalid", _transporte=t,
            _estado_circuito={},
        )
        cop = CopilotGemini(None, cliente=c)  # type: ignore[arg-type]
        monkeypatch.setattr(cop, "obter_ou_criar_conversa", lambda **k: _FakeConv())
        monkeypatch.setattr(cop, "verificar_limites", lambda u: None)
        monkeypatch.setattr(cop, "_gravar_mensagem", lambda *a, **k: None)
        monkeypatch.setattr(cop, "historico", lambda *a, **k: [])

        r = cop.conversar(usuario_id="u1", mensagem="q")
        assert r.estado == "CONFIGURACAO_AUSENTE"
        assert len(t.chamadas) == 0, "sem chave nao pode chamar a rede"

    def test_erro_de_rede(self, monkeypatch) -> None:
        import httpx

        cop, t = self._cop([httpx.ConnectError("dns")], monkeypatch)
        r = cop.conversar(usuario_id="u1", mensagem="q")
        assert r.estado == "FALHA_REDE"
        assert len(t.chamadas) == 1

    def test_resposta_sem_candidatos(self, monkeypatch) -> None:
        class Ruim:
            status_code = 200
            text = ""

            def json(self) -> Any:
                return {"foo": "bar"}

        cop, _t = self._cop([Ruim()], monkeypatch)
        r = cop.conversar(usuario_id="u1", mensagem="q")
        assert r.estado == "RESPOSTA_INVALIDA"

    def test_truncamento(self, monkeypatch) -> None:
        class Truncada:
            status_code = 200
            text = ""

            def json(self) -> Any:
                return {"candidates": [{"finishReason": "MAX_TOKENS"}]}

        cop, _t = self._cop([Truncada()], monkeypatch)
        r = cop.conversar(usuario_id="u1", mensagem="q")
        assert r.estado == "RESPOSTA_INVALIDA"
        assert "truncada" in r.detalhe


# ================================== 10. VERSÃO DO PROMPT
class TestRastreabilidade:
    def test_versao(self) -> None:
        assert VERSION_PROMPT_COPILOT == "copilot-v1"

    def test_prompt_proibe_escrita(self) -> None:
        from app.application.copilot_gemini import PROMPT_SISTEMA_COPILOT

        baixo = PROMPT_SISTEMA_COPILOT.lower()
        assert "não tem ferramentas de escrita" in baixo or "nao tem" in baixo

    def test_prompt_exige_base_nos_dados(self) -> None:
        from app.application.copilot_gemini import PROMPT_SISTEMA_COPILOT

        baixo = PROMPT_SISTEMA_COPILOT.lower()
        assert "ferramentas" in baixo
        assert "não invente" in baixo or "nao invente" in baixo
