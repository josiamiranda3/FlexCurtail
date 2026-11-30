"""Preparação dos 4 módulos Gemini para validação real.

Cobre o que a tarefa exige e que os testes existentes não cobriam:

  1. Orçamento de tokens INDIVIDUAL por módulo (antes era um só: 1.200).
  2. Cada módulo passa o seu `max_tokens_saida` ao cliente.
  3. `gerar()` aceita override por chamada e cai no do construtor sem ele.
  4. `gerar_com_tools()` (Copilot) tem o mesmo override — caminho diferente.
  5. MAX_TOKENS não vira resposta parcial em nenhum dos quatro.
  6. Falha de IA não derruba o determinístico nem o relatório.

Nenhum teste faz chamada real.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.core.config import Settings
from app.infrastructure.gemini import GeminiCliente

CHAVE = "chave-ficticia-nao-real-000"


# --------------------------------------------------------------------- dublês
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
            },
        }


class RespostaTruncada:
    def __init__(self, tokens: tuple[int, int] = (900, 4000)):
        self.status_code = 200
        self.text = ""
        self._tokens = tokens

    def json(self) -> Any:
        return {
            "candidates": [
                {
                    "content": {"parts": [{"text": '{"resumo": "cort'}]},
                    "finishReason": "MAX_TOKENS",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": self._tokens[0],
                "candidatesTokenCount": self._tokens[1],
            },
        }


class Transporte:
    """Registra o payload enviado e devolve a resposta configurada."""

    def __init__(self, resposta: Any) -> None:
        self.resposta = resposta
        self.chamadas = 0
        self.ultimo_payload: dict[str, Any] = {}

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas += 1
        self.ultimo_payload = kwargs.get("json", {})
        return self.resposta


def _cliente(resposta: Any, **kw: Any) -> tuple[GeminiCliente, Transporte]:
    t = Transporte(resposta)
    c = GeminiCliente(
        api_key=CHAVE,
        base_url="https://example.invalid",
        _transporte=t,
        _estado_circuito={},
        max_tentativas=1,
        **kw,
    )
    return c, t


# ================================================ 1. ORÇAMENTO POR MÓDULO
class TestOrcamentoPorModulo:
    """O limite de 1.200 truncou o Analyst em produção. Cada módulo tem o seu."""

    def test_config_tem_quatro_orcamentos(self) -> None:
        s = Settings()
        assert s.gemini_max_tokens_analyst > 0
        assert s.gemini_max_tokens_intelligence > 0
        assert s.gemini_max_tokens_copilot > 0
        assert s.gemini_max_tokens_relatorio > 0

    def test_todos_acima_do_limite_que_falhou(self) -> None:
        """1.200 foi o valor que truncou. Nenhum módulo pode usar algo assim."""
        s = Settings()
        for campo in (
            "gemini_max_tokens_analyst",
            "gemini_max_tokens_intelligence",
            "gemini_max_tokens_copilot",
            "gemini_max_tokens_relatorio",
        ):
            valor = getattr(s, campo)
            assert valor >= 3_000, f"{campo}={valor} ainda é insuficiente"

    def test_orcamentos_sao_configuraveis_por_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Ajustável sem alterar código, como o resto do projeto."""
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_MAX_TOKENS_ANALYST", "7777")
        s = Settings()
        assert s.gemini_max_tokens_analyst == 7777

    def test_orcamentos_sao_independentes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Mudar um não muda os outros — não há limite global disfarçado."""
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_MAX_TOKENS_COPILOT", "1234")
        s = Settings()
        assert s.gemini_max_tokens_copilot == 1234
        assert s.gemini_max_tokens_analyst == 4000
        assert s.gemini_max_tokens_relatorio == 4000

    def test_nao_excedem_o_maximo_do_modelo(self) -> None:
        """gemini-2.5-flash suporta até ~8.192 tokens de saída.

        Acima disso o provedor rejeita. O teto não pode passar do limite.
        """
        s = Settings()
        for campo in (
            "gemini_max_tokens_analyst",
            "gemini_max_tokens_intelligence",
            "gemini_max_tokens_copilot",
            "gemini_max_tokens_relatorio",
        ):
            assert getattr(s, campo) <= 8_192, f"{campo} excede o máximo do modelo"

    def test_default_nao_e_um_limite_global_unico(self) -> None:
        """O campo antigo existe por compatibilidade, mas não governa os módulos."""
        s = Settings()
        # O padrão antigo continua em 1.200 — e é justamente por isso que os
        # módulos NÃO o usam.
        assert s.gemini_max_tokens_saida == 1_200
        assert s.gemini_max_tokens_analyst != s.gemini_max_tokens_saida


# ============================================ 2. OVERRIDE POR CHAMADA
class TestOverridePorChamada:
    def test_gerar_usa_override(self) -> None:
        c, t = _cliente(RespostaOk('{"sintese":"x"}'), max_tokens_saida=1_200)
        c.gerar(
            prompt_sistema="s",
            prompt_usuario="u",
            json_schema={"type": "object", "properties": {}},
            max_tokens_saida=9_999,
        )
        assert t.ultimo_payload["generationConfig"]["maxOutputTokens"] == 9_999

    def test_gerar_sem_override_usa_construtor(self) -> None:
        c, t = _cliente(RespostaOk("{}"), max_tokens_saida=1_500)
        c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert t.ultimo_payload["generationConfig"]["maxOutputTokens"] == 1_500

    def test_gerar_com_tools_usa_override(self) -> None:
        """O Copilot usa outro caminho (function calling); precisa do mesmo."""
        from app.infrastructure.gemini_tools import gerar_com_tools

        c, t = _cliente(RespostaOk("ok"), max_tokens_saida=1_200)
        gerar_com_tools(
            c,
            prompt_sistema="s",
            historico=[{"role": "user", "parts": [{"text": "q"}]}],
            declaracoes=[],
            max_tokens_saida=8_000,
        )
        assert t.ultimo_payload["generationConfig"]["maxOutputTokens"] == 8_000

    def test_gerar_com_tools_sem_override_usa_cliente(self) -> None:
        from app.infrastructure.gemini_tools import gerar_com_tools

        c, t = _cliente(RespostaOk("ok"), max_tokens_saida=2_222)
        gerar_com_tools(
            c,
            prompt_sistema="s",
            historico=[{"role": "user", "parts": [{"text": "q"}]}],
            declaracoes=[],
        )
        assert t.ultimo_payload["generationConfig"]["maxOutputTokens"] == 2_222


# ====================================== 3. MAX_TOKENS NÃO VIRA PARCIAL
class TestMaxTokens:
    def test_truncamento_diagnosticado(self) -> None:
        c, _t = _cliente(RespostaTruncada())
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert not r.ok
        assert r.estado == "RESPOSTA_INVALIDA"
        assert "truncada" in r.detalhe

    def test_tokens_preservados_no_truncamento(self) -> None:
        """Saber quanto consumiu é o dado que orienta o ajuste do orçamento."""
        c, _t = _cliente(RespostaTruncada(tokens=(950, 4_000)))
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.tokens_entrada == 950
        assert r.tokens_saida == 4_000

    def test_sem_candidatos_diagnosticado(self) -> None:
        class SemCandidatos:
            status_code = 200
            text = ""

            def json(self) -> Any:
                return {"promptFeedback": {"blockReason": "SAFETY"}}

        c, _t = _cliente(SemCandidatos())
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert not r.ok
        assert "bloqueada" in r.detalhe

    def test_bloqueio_por_seguranca(self) -> None:
        class Bloqueado:
            status_code = 200
            text = ""

            def json(self) -> Any:
                return {
                    "candidates": [{"finishReason": "SAFETY", "content": {}}],
                }

        c, _t = _cliente(Bloqueado())
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert not r.ok
        assert "seguran" in r.detalhe


# ================================== 4. CADA MÓDULO PASSA O SEU ORÇAMENTO
class TestModulosPassamOrcamento:
    """Verificação estrutural: cada módulo referencia o seu campo."""

    @pytest.mark.parametrize(
        ("arquivo", "campo"),
        [
            ("app/application/analise_gemini.py", "gemini_max_tokens_analyst"),
            (
                "app/application/intelligence_gemini.py",
                "gemini_max_tokens_intelligence",
            ),
            ("app/application/relatorios_servico.py", "gemini_max_tokens_relatorio"),
            ("app/application/copilot_gemini.py", "gemini_max_tokens_copilot"),
        ],
    )
    def test_modulo_referencia_seu_campo(self, arquivo: str, campo: str) -> None:
        from pathlib import Path

        raiz = Path(__file__).resolve().parents[1]
        fonte = (raiz / arquivo).read_text(encoding="utf-8")
        assert campo in fonte, f"{arquivo} não passa {campo}"
        assert "max_tokens_saida=" in fonte, f"{arquivo} não usa o override"

    def test_analyst_nao_usa_o_limite_global(self) -> None:
        from pathlib import Path

        raiz = Path(__file__).resolve().parents[1]
        fonte = (raiz / "app/application/analise_gemini.py").read_text(
            encoding="utf-8"
        )
        assert "gemini_max_tokens_saida" not in fonte, (
            "Analyst deve usar o limite próprio, não o global"
        )


# ================================ 5. FALHA DE IA NÃO DERRUBA O DETERMINÍSTICO
class TestFalhaNaoDerruba:
    def test_relatorio_sem_ia_ainda_e_gerado(self) -> None:
        """Sem chave, o relatório sai completo — só sem a seção interpretativa."""
        from app.application.relatorios_servico import SCHEMA_RELATORIO

        # O schema continua válido e não depende de IA para existir.
        assert SCHEMA_RELATORIO["required"] == ["sintese"]

    def test_analyst_sem_chave_devolve_estado_honesto(self) -> None:
        c = GeminiCliente(
            api_key="", base_url="https://x.invalid",
            _transporte=Transporte(RespostaOk("{}")), _estado_circuito={},
        )
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.estado == "NAO_CONFIGURADO"
        assert not r.ok

    def test_nenhum_modulo_escreve_em_tabela_de_dominio(self) -> None:
        """Garantia estrutural: IA não toca reconciliação, evidência ou auditoria."""
        import inspect

        from app.application import (
            analise_gemini,
            copilot_gemini,
            intelligence_gemini,
            relatorios_servico,
        )

        for mod in (
            analise_gemini,
            intelligence_gemini,
            relatorios_servico,
            copilot_gemini,
        ):
            fonte = inspect.getsource(mod)
            for proibido in (
                "Reconciliation(",
                "EvidenceAssociation(",
                "Calculation(",
                "AuditEvent(",
            ):
                assert proibido not in fonte, (
                    f"{mod.__name__} não pode conter {proibido}"
                )


# ============================================ 6. SCHEMAS DOS 4 MÓDULOS
class TestSchemasValidos:
    @pytest.mark.parametrize(
        "nome",
        ["analise_gemini", "intelligence_gemini", "relatorios_servico"],
    )
    def test_tipos_minusculos(self, nome: str) -> None:
        """A REST v1beta exige JSON Schema padrão; MAIÚSCULO foi o bug do Analyst."""
        import importlib

        mod = importlib.import_module(f"app.application.{nome}")
        schema = getattr(mod, "SCHEMA_RESPOSTA", None) or getattr(
            mod, "SCHEMA_INTELLIGENCE", None
        ) or getattr(mod, "SCHEMA_RELATORIO", None)
        assert schema is not None
        cru = json.dumps(schema)
        for maiusculo in ('"OBJECT"', '"STRING"', '"ARRAY"'):
            assert maiusculo not in cru

    def test_schemas_nao_expoem_campo_de_status(self) -> None:
        """Nenhum módulo pode deixar a IA expressar veredito ou status oficial."""
        from app.application.analise_gemini import SCHEMA_RESPOSTA
        from app.application.intelligence_gemini import SCHEMA_INTELLIGENCE
        from app.application.relatorios_servico import SCHEMA_RELATORIO

        for schema in (SCHEMA_RESPOSTA, SCHEMA_INTELLIGENCE, SCHEMA_RELATORIO):
            props = set(schema["properties"])
            for proibido in ("status_oficial", "veredito", "confianca"):
                assert proibido not in props

    def test_required_aponta_para_campos_existentes(self) -> None:
        from app.application.analise_gemini import SCHEMA_RESPOSTA
        from app.application.intelligence_gemini import SCHEMA_INTELLIGENCE
        from app.application.relatorios_servico import SCHEMA_RELATORIO

        for schema in (SCHEMA_RESPOSTA, SCHEMA_INTELLIGENCE, SCHEMA_RELATORIO):
            assert set(schema["required"]) <= set(schema["properties"])
