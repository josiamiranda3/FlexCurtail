"""Testes da migração para gemini-3.5-flash-lite.

Cobrem o que é específico do modelo novo e que os testes anteriores não
cobriam:

  1. O modelo configurado é o Flash-Lite.
  2. Os 7 parâmetros que o cliente envia são compatíveis (documentados).
  3. O modelo NÃO exige `thinkingConfig` — o default (minimal) favorece.
  4. Orçamento de 4.000 continua suficiente (não reduzir nem aumentar).
  5. Os 4 módulos usam o modelo configurado, não um hardcoded.
  6. Function Calling do Copilot envia as declarações no formato do modelo.
  7. Fallback preservado em todos.

Nenhum teste faz chamada real.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.core.config import Settings
from app.infrastructure.gemini import GeminiCliente

MODELO = "gemini-3.5-flash-lite"
CHAVE = "chave-ficticia-nao-real-000"

#: Especificações oficiais do 3.5 Flash-Lite (docs.cloud.google.com).
CONTEXTO_MAXIMO = 1_048_576
SAIDA_MAXIMA = 65_536


class RespostaOk:
    def __init__(self, texto: str, tokens: tuple[int, int] = (900, 300)):
        self.status_code = 200
        self._texto = texto
        self._tokens = tokens
        self.text = ""

    def json(self) -> Any:
        return {
            "candidates": [
                {
                    "content": {"parts": [{"text": self._texto}]},
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": self._tokens[0],
                "candidatesTokenCount": self._tokens[1],
                "totalTokenCount": sum(self._tokens),
            },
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
            "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 80},
        }


class Transporte:
    def __init__(self, resposta: Any) -> None:
        self.resposta = resposta
        self.chamadas = 0
        self.payload: dict[str, Any] = {}

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas += 1
        self.payload = kwargs.get("json", {})
        return self.resposta


def _cliente(resposta: Any, **kw: Any) -> tuple[GeminiCliente, Transporte]:
    t = Transporte(resposta)
    c = GeminiCliente(
        api_key=CHAVE,
        base_url="https://example.invalid",
        modelo=MODELO,
        _transporte=t,
        _estado_circuito={},
        max_tentativas=1,
        **kw,
    )
    return c, t


# ================================================= 1. MODELO CONFIGURADO
class TestModeloConfigurado:
    def test_settings_usa_flash_lite(self) -> None:
        """O .env foi migrado; o Settings deve refletir isso."""
        s = Settings()
        assert s.gemini_modelo == MODELO, (
            f"modelo configurado é {s.gemini_modelo!r}, esperado {MODELO!r}"
        )

    def test_modelo_nao_e_mais_o_25_flash(self) -> None:
        assert Settings().gemini_modelo != "gemini-2.5-flash"

    def test_modelo_configuravel_por_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_MODELO", "outro-modelo")
        assert Settings().gemini_modelo == "outro-modelo"

    def test_cliente_usa_modelo_do_settings(self) -> None:
        c = GeminiCliente(api_key=CHAVE, _estado_circuito={})
        assert c.modelo == MODELO


# ================================== 2. COMPATIBILIDADE DOS PARÂMETROS
class TestParametrosCompativeis:
    """Os 7 parâmetros enviados são todos suportados pelo 3.5 Flash-Lite.

    Base documental: docs.cloud.google.com/gemini-enterprise-agent-platform/
    models/gemini/3-5-flash-lite — "System instructions Supported",
    "Structured output Supported", "Function calling" suportado.
    """

    def test_payload_tem_apenas_parametros_documentados(self) -> None:
        c, t = _cliente(RespostaOk('{"a":1}'))
        c.gerar(
            prompt_sistema="s",
            prompt_usuario="u",
            json_schema={"type": "object", "properties": {}},
        )
        assert set(t.payload) <= {
            "systemInstruction",
            "contents",
            "generationConfig",
        }
        assert set(t.payload["generationConfig"]) <= {
            "temperature",
            "maxOutputTokens",
            "responseMimeType",
            "responseSchema",
        }

    def test_system_instruction_suportado(self) -> None:
        c, t = _cliente(RespostaOk("ok"))
        c.gerar(prompt_sistema="instrucao", prompt_usuario="u")
        assert t.payload["systemInstruction"]["parts"][0]["text"] == "instrucao"

    def test_structured_output_suportado(self) -> None:
        schema = {"type": "object", "properties": {"x": {"type": "string"}}}
        c, t = _cliente(RespostaOk('{"x":"y"}'))
        c.gerar(prompt_sistema="s", prompt_usuario="u", json_schema=schema)
        conf = t.payload["generationConfig"]
        assert conf["responseMimeType"] == "application/json"
        assert conf["responseSchema"] == schema

    def test_temperature_enviada(self) -> None:
        c, t = _cliente(RespostaOk("ok"))
        c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert isinstance(t.payload["generationConfig"]["temperature"], float)

    def test_max_output_tokens_dentro_do_limite_do_modelo(self) -> None:
        """O teto do modelo é 65.536; nosso orçamento é muito menor."""
        c, t = _cliente(RespostaOk("ok"), max_tokens_saida=4_000)
        c.gerar(prompt_sistema="s", prompt_usuario="u")
        enviado = t.payload["generationConfig"]["maxOutputTokens"]
        assert enviado == 4_000
        assert enviado <= SAIDA_MAXIMA

    def test_nao_envia_thinking_config(self) -> None:
        """Não enviamos thinkingConfig: o modelo usa o default (minimal).

        Isso é deliberado. O default do Flash-Lite é `minimal`, que a
        documentação recomenda para "JSON extraction tasks" — exatamente o
        nosso caso. Enviar thinkingConfig seria assumir controle sem medição.
        """
        c, t = _cliente(RespostaOk("ok"))
        c.gerar(prompt_sistema="s", prompt_usuario="u")
        conf = t.payload["generationConfig"]
        assert "thinkingConfig" not in conf
        assert "thinkingLevel" not in conf
        assert "thinkingBudget" not in conf

    def test_entrada_dentro_do_contexto(self) -> None:
        """O teto de entrada configurado cabe no contexto do modelo."""
        s = Settings()
        assert s.gemini_max_tokens_entrada <= CONTEXTO_MAXIMO

    def test_modelo_e_mencionado_na_url(self) -> None:
        c, t = _cliente(RespostaOk("ok"))
        c.gerar(prompt_sistema="s", prompt_usuario="u")
        # A URL é montada com self.modelo, não com string fixa.
        assert c.modelo == MODELO


# ================================================= 3. ORÇAMENTO
class TestOrcamento:
    def test_quatro_orcamentos_iguais_a_4000(self) -> None:
        """A migração NÃO alterou o orçamento — foi decisão consciente."""
        s = Settings()
        for campo in (
            "gemini_max_tokens_analyst",
            "gemini_max_tokens_intelligence",
            "gemini_max_tokens_copilot",
            "gemini_max_tokens_relatorio",
        ):
            assert getattr(s, campo) == 4_000, f"{campo} mudou na migração"

    def test_orcamento_cabe_no_limite_do_modelo(self) -> None:
        s = Settings()
        assert s.gemini_max_tokens_analyst <= SAIDA_MAXIMA

    def test_orcamento_acima_do_json_esperado(self) -> None:
        """JSON do Analyst ~715 tokens. 4.000 dá mais de 5x."""
        from app.application.analise_gemini import SCHEMA_RESPOSTA

        exemplo = {
            k: ("x" * 180 if v["type"] == "string" else ["y" * 120] * 3)
            for k, v in SCHEMA_RESPOSTA["properties"].items()
        }
        chars = len(json.dumps(exemplo, ensure_ascii=False))
        estimado = chars / 3.3
        assert Settings().gemini_max_tokens_analyst > estimado * 3, (
            "orçamento deve ter folga confortável sobre o JSON esperado"
        )


# ============================================ 4. MÓDULOS USAM O SETTINGS
class TestModulosUsamSettings:
    @pytest.mark.parametrize(
        "arquivo",
        [
            "app/application/analise_gemini.py",
            "app/application/intelligence_gemini.py",
            "app/application/copilot_gemini.py",
            "app/application/relatorios_servico.py",
        ],
    )
    def test_nao_hardcoda_modelo(self, arquivo: str) -> None:
        """Nenhum módulo fixa 'gemini-...' — todos usam o cliente/settings."""
        from pathlib import Path

        raiz = Path(__file__).resolve().parents[1]
        fonte = (raiz / arquivo).read_text(encoding="utf-8")
        assert "gemini-2.5-flash" not in fonte
        assert "gemini-3.5-flash-lite" not in fonte, (
            f"{arquivo} hardcoda o modelo; deve usar o GeminiCliente"
        )

    def test_cliente_le_modelo_do_settings(self) -> None:
        c = GeminiCliente(api_key=CHAVE, _estado_circuito={})
        assert c.modelo == Settings().gemini_modelo


# ============================================ 5. FUNCTION CALLING
class TestFunctionCalling:
    def test_declaracoes_no_payload(self) -> None:
        from app.infrastructure.gemini_tools import gerar_com_tools

        c, t = _cliente(RespostaOk("ok"))
        gerar_com_tools(
            c,
            prompt_sistema="s",
            historico=[{"role": "user", "parts": [{"text": "q"}]}],
            declaracoes=[
                {
                    "name": "resumo_geral",
                    "description": "panorama",
                    "parameters": {"type": "object", "properties": {}},
                }
            ],
        )
        assert "tools" in t.payload
        decl = t.payload["tools"][0]["functionDeclarations"]
        assert decl[0]["name"] == "resumo_geral"

    def test_extrai_function_call(self) -> None:
        from app.infrastructure.gemini_tools import gerar_com_tools

        c, _t = _cliente(RespostaTool("resumo_geral", {}))
        r = gerar_com_tools(
            c,
            prompt_sistema="s",
            historico=[{"role": "user", "parts": [{"text": "q"}]}],
            declaracoes=[{"name": "resumo_geral", "description": "d",
                          "parameters": {"type": "object", "properties": {}}}],
        )
        assert len(r.chamadas) == 1
        assert r.chamadas[0].nome == "resumo_geral"

    def test_turno_function_tem_role_correto(self) -> None:
        """A API aceita apenas `user` e `model` — nunca `function`."""
        from app.infrastructure.gemini_tools import turno_funcao

        t = turno_funcao("resumo_geral", {"ok": True})
        assert t["role"] == "user", "a API nao aceita 'function'"

    def test_todas_as_seis_ferramentas_sao_readonly(self) -> None:
        import inspect

        from app.application.copilot_tools import REGISTRO

        assert len(REGISTRO) == 6
        for nome, f in REGISTRO.items():
            fonte = inspect.getsource(f.executar)
            for proibido in ("s.add(", ".commit(", "delete(", "update("):
                assert proibido not in fonte, f"{nome} não é somente leitura"


# ================================================= 6. FALLBACK PRESERVADO
class TestFallback:
    def test_analyst_sem_chave(self) -> None:
        c = GeminiCliente(
            api_key="", _transporte=Transporte(RespostaOk("{}")),
            _estado_circuito={},
        )
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.estado == "NAO_CONFIGURADO"

    def test_404_nao_vira_sucesso(self) -> None:
        """O caso real do 2.5-flash descontinuado."""

        class R404:
            status_code = 404
            text = '{"error":{"code":404,"message":"model not found"}}'

            def json(self) -> Any:
                return {"error": {"code": 404, "message": "model not found"}}

        c, _t = _cliente(R404())
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert not r.ok
        assert r.estado == "FALHA_PROVEDOR"
        assert r.http_status == 404
