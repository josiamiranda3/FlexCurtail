"""Testes do protocolo de Function Calling do Copilot — correção do `role`.

## O erro real (29/11/2026)

A validação real com `gemini-3.5-flash-lite` chegou até a segunda ida ao
provedor e recebeu:

    HTTP 400: Role 'function' is not supported.
              Please use a valid role: user, model.

O código usava `role: "function"` no turno de retorno. Eu havia documentado que
era obrigatório. **Estava errado** — a Gemini REST aceita apenas `user` e
`model`.

Estes testes travam o formato correto e impedem a regressão.
"""

from __future__ import annotations

import json
from typing import Any

from app.infrastructure.gemini import GeminiCliente
from app.infrastructure.gemini_tools import (
    ChamadaFerramenta,
    RespostaComTools,
    _extrair_chamadas,
    gerar_com_tools,
    turno_funcao,
    turno_modelo,
)

CHAVE = "chave-ficticia-nao-real-000"

#: Roles que a API aceita. `function` NÃO está na lista — foi o bug.
ROLES_VALIDOS = frozenset({"user", "model"})


# ================================================ 1. O BUG NÃO VOLTA
class TestRoleCorreto:
    def test_turno_funcao_usa_role_user(self) -> None:
        """A correção. Se voltar a 'function', este teste falha."""
        t = turno_funcao("resumo_geral", {"dados": []})
        assert t["role"] == "user", (
            "role deve ser 'user'; 'function' causa HTTP 400 na API"
        )

    def test_turno_funcao_nunca_usa_function(self) -> None:
        t = turno_funcao("x", {})
        assert t["role"] != "function"

    def test_todo_turno_gerado_usa_role_valido(self) -> None:
        """Verificação exaustiva: qualquer turno que produzimos é aceito."""
        turnos = [
            turno_funcao("resumo_geral", {"a": 1}),
            turno_modelo(
                RespostaComTools(
                    estado="OK",
                    chamadas=[ChamadaFerramenta("resumo_geral", {})],
                )
            ),
        ]
        for t in turnos:
            assert t["role"] in ROLES_VALIDOS, (
                f"role {t['role']!r} nao esta em {ROLES_VALIDOS}"
            )

    def test_docstring_nao_afirma_o_errado(self) -> None:
        """A docstring anterior dizia que 'function' era obrigatório."""
        import inspect

        from app.infrastructure import gemini_tools

        fonte = inspect.getsource(gemini_tools.turno_funcao)
        # Pode MENCIONAR o erro para explicar a correção, mas não pode
        # instruir a usá-lo.
        assert '"role": "function"' not in fonte.replace("'", '"') or (
            "Estava errado" in fonte or "errado" in fonte.lower()
        )


# ================================================ 2. ESTRUTURA DO RETORNO
class TestEstruturaRetorno:
    def test_function_response_presente(self) -> None:
        t = turno_funcao("minha_tool", {"ok": True})
        assert "functionResponse" in t["parts"][0]

    def test_nome_preservado(self) -> None:
        """`name` deve ser idêntico ao do functionCall, senão a API não correlaciona."""
        t = turno_funcao("consultar_reconciliacoes", {"x": 1})
        assert t["parts"][0]["functionResponse"]["name"] == "consultar_reconciliacoes"

    def test_resposta_preservada(self) -> None:
        resultado = {"dados": [1, 2, 3], "vazio": False}
        t = turno_funcao("t", resultado)
        assert t["parts"][0]["functionResponse"]["response"] == resultado

    def test_formato_serializavel(self) -> None:
        """O turno precisa virar JSON sem erro."""
        t = turno_funcao("t", {"valor": 1, "lista": []})
        json.dumps(t)  # não levanta

    def test_turno_modelo_tem_function_call(self) -> None:
        r = RespostaComTools(
            estado="OK", chamadas=[ChamadaFerramenta("t", {"a": 1})]
        )
        t = turno_modelo(r)
        assert t["role"] == "model"
        assert t["parts"][0]["functionCall"]["name"] == "t"


# ================================================ 3. CORRESPONDÊNCIA call/response
class TestCorrespondencia:
    def test_nome_do_response_igual_ao_call(self) -> None:
        r = RespostaComTools(
            estado="OK",
            chamadas=[ChamadaFerramenta("resumo_por_veredito", {"de": "2025-09-01"})],
        )
        t_call = turno_modelo(r)
        t_resp = turno_funcao(r.chamadas[0].nome, {"dados": []})

        assert (
            t_call["parts"][0]["functionCall"]["name"]
            == t_resp["parts"][0]["functionResponse"]["name"]
        ), "nomes devem coincidir para a API correlacionar"

    def test_multiplas_ferramentas_geram_multiplos_turnos(self) -> None:
        r = RespostaComTools(
            estado="OK",
            chamadas=[
                ChamadaFerramenta("a", {}),
                ChamadaFerramenta("b", {}),
            ],
        )
        t = turno_modelo(r)
        assert len(t["parts"]) == 2


# ================================================ 4. PAYLOAD COMPLETO
class TestPayloadCompleto:
    def _payload(self, nome: str = "resumo_geral") -> dict[str, Any]:
        class Resp:
            status_code = 200
            text = ""

            def json(self) -> Any:
                return {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"functionCall": {"name": nome, "args": {}}}
                                ]
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 100,
                        "candidatesTokenCount": 20,
                    },
                }

        capturado: dict[str, Any] = {}

        class Tr:
            def post(self, url: str, **kw: Any) -> Any:
                capturado.update(kw.get("json", {}))
                return Resp()

        c = GeminiCliente(
            api_key=CHAVE, base_url="https://x.invalid", modelo="gemini-3.5-flash-lite",
            _transporte=Tr(), _estado_circuito={}, max_tentativas=1,
        )
        gerar_com_tools(
            c,
            prompt_sistema="s",
            historico=[{"role": "user", "parts": [{"text": "q"}]}],
            declaracoes=[
                {"name": nome, "description": "d",
                 "parameters": {"type": "object", "properties": {}}}
            ],
        )
        return capturado

    def test_tools_no_payload(self) -> None:
        p = self._payload()
        assert "tools" in p
        assert p["tools"][0]["functionDeclarations"][0]["name"] == "resumo_geral"

    def test_historico_preservado(self) -> None:
        p = self._payload()
        assert p["contents"][0]["role"] == "user"
        assert p["contents"][0]["parts"][0]["text"] == "q"

    def test_max_tokens_aplicado(self) -> None:
        p = self._payload()
        assert p["generationConfig"]["maxOutputTokens"] > 0


# ================================================ 5. EXTRAÇÃO
class TestExtracao:
    def test_extrai_uma(self) -> None:
        dados = {
            "candidates": [
                {"content": {"parts": [{"functionCall": {"name": "t", "args": {}}}]}}
            ]
        }
        c = _extrair_chamadas(dados)
        assert len(c) == 1
        assert c[0].nome == "t"

    def test_extrai_varias(self) -> None:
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

    def test_sem_chamada(self) -> None:
        dados = {"candidates": [{"content": {"parts": [{"text": "oi"}]}}]}
        assert _extrair_chamadas(dados) == []

    def test_nome_vazio_ignorado(self) -> None:
        dados = {
            "candidates": [
                {"content": {"parts": [{"functionCall": {"name": "  ", "args": {}}}]}}
            ]
        }
        assert _extrair_chamadas(dados) == []


# ================================================ 6. SEGURANÇA PRESERVADA
class TestSegurancaPreservada:
    def test_seis_ferramentas_readonly(self) -> None:
        import inspect

        from app.application.copilot_tools import REGISTRO

        assert len(REGISTRO) == 6
        for nome, f in REGISTRO.items():
            fonte = inspect.getsource(f.executar)
            for proibido in ("s.add(", ".commit(", "delete(", "update("):
                assert proibido not in fonte, f"{nome} nao e somente leitura"

    def test_ferramenta_inexistente_rejeitada(self) -> None:
        from app.application.copilot_tools import (
            executar_ferramenta,
            nome_ferramenta_valido,
        )

        assert nome_ferramenta_valido("nao_existe") is False
        r = executar_ferramenta(None, "nao_existe", {})  # type: ignore[arg-type]
        assert r["erro"] == "FERRAMENTA_INEXISTENTE"

    def test_limites_de_turno(self) -> None:
        from app.application.copilot_gemini import MAX_TURNOS

        assert MAX_TURNOS <= 6, "loop de ferramentas deve ter teto"
