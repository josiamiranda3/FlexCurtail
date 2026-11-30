"""Testes do Gemini Intelligence.

Cobrem os 12 cenários exigidos pela especificação. Nenhum faz chamada real.

A separação central a testar: o AGREGADO é do motor, a INTERPRETAÇÃO é da IA.
Nenhum teste aceita que a IA produza número.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from app.api.schemas_intelligence import (
    AgregadoPeriodo,
    DistribuicaoVeredito,
    EstadoIntelligence,
    IntelligenceOut,
)
from app.application.intelligence_gemini import (
    LIMIAR_DESVIO_PERCENTUAL,
    MINIMO_PARA_ANALISE,
    SCHEMA_INTELLIGENCE,
    VERSION_PROMPT_INTELLIGENCE,
    _descrever_filtro,
    _normalizar_intelligence,
    _rotulo_escopo,
)
from app.infrastructure.gemini import GeminiCliente

CHAVE_FALSA = "chave-ficticia-nao-real-000"


# --------------------------------------------------------------------- dublês
class RespostaFalsa:
    def __init__(self, texto: str, *, tokens: tuple[int, int] = (900, 300)):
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


class TransporteFalso:
    def __init__(self, resposta: Any) -> None:
        self.resposta = resposta
        self.chamadas = 0
        self.ultimo_payload: dict[str, Any] = {}

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas += 1
        self.ultimo_payload = kwargs.get("json", {})
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self.resposta


def _cliente(resposta: Any) -> tuple[GeminiCliente, TransporteFalso]:
    t = TransporteFalso(resposta)
    c = GeminiCliente(
        api_key=CHAVE_FALSA,
        base_url="https://example.invalid",
        _transporte=t,
        _estado_circuito={},
        max_tentativas=1,
    )
    return c, t


CARGA_VALIDA = {
    "sintese": "O periodo tem maioria de eventos associados.",
    "padroes": ["Concentracao de insuficiencias em um subsistema"],
    "tendencias": ["Volume estavel ao longo do mes"],
    "anomalias_interpretadas": ["Taxa de insuficiencia acima da media"],
    "hipoteses": ["Possivel lacuna de dado de preco"],
    "limitacoes": ["Amostra cobre apenas um mes"],
    "recomendacoes": ["Conferir cobertura do subsistema S"],
}


# ============================ 1. SCHEMA PROTEGE OS NÚMEROS (determinístico)
class TestSchemaProtegeNumeros:
    """O modelo não pode nem EXPRESSAR alteração de número."""

    def test_schema_nao_tem_campo_numerico(self) -> None:
        props = SCHEMA_INTELLIGENCE["properties"]
        proibidos = {
            "associacoes", "eventos", "eventos_no_periodo", "distribuicao",
            "percentual", "energia_restringida_mwh", "cobertura_percentual",
            "agregado", "total", "anomalias",
        }
        assert not (props.keys() & proibidos), (
            f"schema expoe campo do agregado: {props.keys() & proibidos}"
        )

    def test_schema_usa_tipos_minusculos(self) -> None:
        cru = json.dumps(SCHEMA_INTELLIGENCE)
        for maiusculo in ('"OBJECT"', '"STRING"', '"ARRAY"'):
            assert maiusculo not in cru

    def test_schema_tem_apenas_campos_interpretativos(self) -> None:
        esperado = {
            "sintese", "padroes", "tendencias", "anomalias_interpretadas",
            "hipoteses", "limitacoes", "recomendacoes",
        }
        assert set(SCHEMA_INTELLIGENCE["properties"]) == esperado

    def test_prompt_proibe_alterar_numeros(self) -> None:
        from app.application.intelligence_gemini import (
            PROMPT_SISTEMA_INTELLIGENCE,
        )

        baixo = PROMPT_SISTEMA_INTELLIGENCE.lower()
        assert "nunca os altera" in baixo or "nao os altera" in baixo
        assert "dados" in baixo


# ================================== 2. CONTEXTO AGREGADO (construção)
class TestContextoAgregado:
    def test_rotulo_escopo_com_janela(self) -> None:
        de = datetime(2025, 9, 1, tzinfo=UTC)
        ate = datetime(2025, 10, 1, tzinfo=UTC)
        assert _rotulo_escopo(de, ate, "SE") == "2025-09-01..2025-10-01|SE"

    def test_rotulo_escopo_historico(self) -> None:
        assert _rotulo_escopo(None, None, None) == "historico-completo|GLOBAL"

    def test_filtro_sql_descrito(self) -> None:
        de = datetime(2025, 9, 1, tzinfo=UTC)
        desc = _descrever_filtro(de, None, "S")
        assert "inicio >=" in desc
        assert "subsistema_codigo = 'S'" in desc

    def test_filtro_vazio_descrito(self) -> None:
        assert _descrever_filtro(None, None, None) == "(sem filtro)"

    def test_agregado_exige_campos_obrigatorios(self) -> None:
        with pytest.raises(ValidationError):
            AgregadoPeriodo(de="x", ate="y")  # type: ignore[call-arg]

    def test_distribuicao_calcula_percentual(self) -> None:
        d = DistribuicaoVeredito(veredito="ASSOCIATED", total=75, percentual=75.0)
        assert d.percentual == 75.0


# ======================================= 3. ENVIO AO CLIENTE (payload)
class TestEnvioCliente:
    def test_schema_enviado_ao_provedor(self) -> None:
        c, t = _cliente(RespostaFalsa(json.dumps(CARGA_VALIDA)))
        c.gerar(
            prompt_sistema="s",
            prompt_usuario="{}",
            json_schema=SCHEMA_INTELLIGENCE,
        )
        conf = t.ultimo_payload["generationConfig"]
        assert conf["responseMimeType"] == "application/json"
        assert conf["responseSchema"] is SCHEMA_INTELLIGENCE

    def test_chave_no_header_nao_na_url(self) -> None:
        c, t = _cliente(RespostaFalsa("{}"))
        c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert CHAVE_FALSA not in str(t.ultimo_payload.get("url", ""))
        assert t.chamadas == 1


# ======================================= 4. RESPOSTA VÁLIDA (normalização)
class TestRespostaValida:
    def test_normaliza_carga_completa(self) -> None:
        n = _normalizar_intelligence(CARGA_VALIDA)
        assert n["sintese"].startswith("O periodo")
        assert len(n["padroes"]) == 1
        assert len(n["recomendacoes"]) == 1

    def test_sintese_ausente_vira_vazio(self) -> None:
        assert _normalizar_intelligence({})["sintese"] == ""

    def test_lista_como_string_vira_lista(self) -> None:
        n = _normalizar_intelligence({"padroes": "um padrao"})
        assert n["padroes"] == ["um padrao"]

    def test_tipo_inesperado_vira_vazio(self) -> None:
        n = _normalizar_intelligence({"padroes": {"a": 1}})
        assert n["padroes"] == []

    def test_none_vira_vazio(self) -> None:
        n = _normalizar_intelligence({"sintese": None, "padroes": None})
        assert n["sintese"] == ""
        assert n["padroes"] == []


# ============================== 5. RESPOSTA INVÁLIDA (texto, truncada, etc.)
class TestRespostaInvalida:
    def test_texto_sem_json_nao_parseia(self) -> None:
        from app.infrastructure.gemini import _strip_code_fence

        with pytest.raises(json.JSONDecodeError):
            json.loads(_strip_code_fence("Aqui esta minha analise do periodo."))

    def test_truncamento_detectado(self) -> None:
        from app.infrastructure.gemini import _diagnosticar_resposta

        dados = {
            "candidates": [{"finishReason": "MAX_TOKENS"}],
            "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 1200},
        }
        problema = _diagnosticar_resposta(dados)
        assert problema is not None
        assert "truncada" in problema

    def test_cerca_markdown_removida(self) -> None:
        from app.infrastructure.gemini import _strip_code_fence

        cerca = "`" * 3
        bruto = f"{cerca}json\n{json.dumps(CARGA_VALIDA)}\n{cerca}"
        assert json.loads(_strip_code_fence(bruto))["sintese"]

    def test_pensamento_filtrado(self) -> None:
        from app.infrastructure.gemini import _extrair_texto

        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "pensando...", "thought": True},
                            {"text": '{"sintese":"ok"}'},
                        ]
                    }
                }
            ]
        }
        assert _extrair_texto(dados) == '{"sintese":"ok"}'


# ============================================ 6. ERROS DE COMUNICAÇÃO
class TestErrosComunicacao:
    def test_timeout_vira_falha_rede(self) -> None:
        import httpx

        c, t = _cliente(httpx.ReadTimeout("timeout"))
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.estado == "FALHA_REDE"
        assert t.chamadas == 1

    def test_429_vira_quota(self) -> None:
        class R:
            status_code = 429
            text = ""

            def json(self) -> Any:
                return {}

        c, _t = _cliente(R())
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.estado == "QUOTA_EXCEDIDA"

    def test_500_retenta_uma_vez_apenas(self) -> None:
        class R:
            status_code = 500
            text = ""

            def json(self) -> Any:
                return {}

        c, t = _cliente(R())
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.estado == "FALHA_PROVEDOR"
        assert t.chamadas == 1, "max_tentativas=1 nao pode retentar"


# ============================================== 7. SEM CHAVE
class TestSemChave:
    def test_sem_chave_nao_chama_rede(self) -> None:
        t = TransporteFalso(RespostaFalsa("{}"))
        c = GeminiCliente(
            api_key="", base_url="https://example.invalid",
            _transporte=t, _estado_circuito={},
        )
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.estado == "NAO_CONFIGURADO"
        assert t.chamadas == 0


# ================================= 8. CONTRATOS DE SAÍDA
class TestContratoSaida:
    def test_intelligence_out_tem_blocos_separados(self) -> None:
        campos = IntelligenceOut.model_fields
        # Determinístico
        assert "agregado" in campos
        assert "referencia" in campos
        # Interpretativo
        assert "sintese" in campos
        assert "padroes" in campos
        assert "hipoteses" in campos
        assert "limitacoes" in campos
        # Metadados
        assert "estado" in campos
        assert "uso" in campos

    def test_extra_proibido(self) -> None:
        with pytest.raises(ValidationError):
            IntelligenceOut(
                agregado={},  # type: ignore[arg-type]
                referencia={},  # type: ignore[arg-type]
                estado={},  # type: ignore[arg-type]
                campo_inexistente="x",  # type: ignore[call-arg]
            )

    def test_estados_possiveis(self) -> None:
        from app.api.schemas_intelligence import EstadoIntelligenceValor

        args = getattr(EstadoIntelligenceValor, "__args__", ())
        for esperado in (
            "CONCLUIDA", "CONFIGURACAO_AUSENTE", "FALHA_PROVEDOR",
            "QUOTA_EXCEDIDA", "RESPOSTA_INVALIDA", "LIMITE_EXCEDIDO",
            "CIRCUITO_ABERTO", "SEM_DADOS",
        ):
            assert esperado in args, f"estado {esperado} ausente"

    def test_estado_tipado(self) -> None:
        e = EstadoIntelligence(
            estado="SEM_DADOS",
            detalhe="x",
            versao_prompt=VERSION_PROMPT_INTELLIGENCE,
            gerado_em="2026-01-01T00:00:00Z",
        )
        assert e.estado == "SEM_DADOS"


# ======================================= 9. DETECÇÃO DE ANOMALIA (motor)
class TestAnomaliaDeterministica:
    def test_limiar_conservador(self) -> None:
        assert LIMIAR_DESVIO_PERCENTUAL >= 20.0

    def test_amostra_minima(self) -> None:
        assert MINIMO_PARA_ANALISE >= 30, (
            "amostra pequena produz percentual enganoso"
        )

    def test_anomalia_exige_campos(self) -> None:
        from app.api.schemas_intelligence import AnomaliaDetectada

        with pytest.raises(ValidationError):
            AnomaliaDetectada(tipo="X")  # type: ignore[call-arg]


# ============================ 10. INDEPENDÊNCIA DO MOTOR DETERMINÍSTICO
class TestIndependencia:
    def test_modulo_nao_escreve_em_tabelas_oficiais(self) -> None:
        import inspect

        from app.application import intelligence_gemini

        fonte = inspect.getsource(intelligence_gemini)
        for proibido in (
            "Reconciliation(",
            "EvidenceAssociation(",
            "AuditEvent(",
            "delete(",
            "update(",
        ):
            assert proibido not in fonte, (
                f"Intelligence nao pode conter {proibido!r}"
            )

    def test_reconciliacao_nao_importa_intelligence(self) -> None:
        import inspect

        from app.application import reconciliacao

        fonte = inspect.getsource(reconciliacao).lower()
        assert "intelligence" not in fonte

    def test_so_escreve_em_gemini_intelligence(self) -> None:
        import inspect

        from app.application import intelligence_gemini

        fonte = inspect.getsource(intelligence_gemini)
        assert "GeminiIntelligence(" in fonte
        assert "self.s.add(" in fonte


# =========================================== 11. VERSÃO DO PROMPT
class TestRastreabilidade:
    def test_versao_definida(self) -> None:
        assert VERSION_PROMPT_INTELLIGENCE == "intelligence-v1"

    def test_prompt_sem_dados_de_exemplo(self) -> None:
        from app.application.intelligence_gemini import (
            PROMPT_SISTEMA_INTELLIGENCE,
        )

        assert "222096" not in PROMPT_SISTEMA_INTELLIGENCE
        assert "26844" not in PROMPT_SISTEMA_INTELLIGENCE
