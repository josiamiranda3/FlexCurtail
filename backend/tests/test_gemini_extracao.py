"""Testes da extração e validação de resposta do Gemini.

Cobrem a causa raiz da primeira chamada real: HTTP 200, 36 tokens de saída e
nenhum JSON. Faltavam quatro mecanismos que o SignalMesh já tinha.

Nenhum teste faz chamada real.
"""

from __future__ import annotations

import json

import pytest

from app.application.analise_gemini import (
    SCHEMA_RESPOSTA,
    _desembrulhar,
    _normalizar_interpretativo,
    _validar_citacoes,
)
from app.infrastructure.gemini import (
    _diagnosticar_resposta,
    _extrair_texto,
    _strip_code_fence,
)

CERCA = "`" * 3


def _resposta(*partes: dict, finish: str = "STOP", **extra) -> dict:
    """Envelope no formato real da API."""
    corpo: dict = {
        "candidates": [
            {
                "content": {"parts": list(partes)},
                "finishReason": finish,
            }
        ]
    }
    corpo.update(extra)
    return corpo


# =============================================== 1. CAUSA RAIZ: CASE DOS TIPOS
class TestSchemaTipos:
    """O schema deve usar tipos em MINÚSCULO — formato da REST, não do SDK."""

    def test_type_raiz_minusculo(self) -> None:
        assert SCHEMA_RESPOSTA["type"] == "object", (
            "tipo em maiusculo e formato do SDK google-genai; a REST espera "
            "JSON Schema padrao"
        )

    def test_propriedades_minusculas(self) -> None:
        for nome, spec in SCHEMA_RESPOSTA["properties"].items():
            tipo = spec["type"]
            assert tipo == tipo.lower(), (
                f"{nome} usa {tipo!r} em maiusculo; a REST pode ignorar o schema"
            )

    def test_items_minusculo(self) -> None:
        for nome, spec in SCHEMA_RESPOSTA["properties"].items():
            if spec.get("type") != "array":
                continue
            item = spec.get("items", {})
            tipo = item.get("type", "")
            assert tipo == tipo.lower(), f"{nome}.items usa {tipo!r} em maiusculo"

    def test_nenhum_tipo_maiusculo_em_todo_o_schema(self) -> None:
        cru = json.dumps(SCHEMA_RESPOSTA)
        for maiusculo in ('"OBJECT"', '"STRING"', '"ARRAY"', '"NUMBER"'):
            assert maiusculo not in cru, f"schema contem {maiusculo}"

    def test_schema_continua_sem_campo_de_status(self) -> None:
        props = SCHEMA_RESPOSTA["properties"]
        for proibido in ("status_oficial", "veredito", "confianca"):
            assert proibido not in props

    def test_required_minusculo_tambem(self) -> None:
        assert set(SCHEMA_RESPOSTA["required"]) <= set(
            SCHEMA_RESPOSTA["properties"]
        )


# ============================================== 2. FILTRO DE PARTE 'THOUGHT'
class TestFiltroThought:
    """gemini-2.5 emite partes de raciocínio; elas não são resposta."""

    def test_parte_thought_e_ignorada(self) -> None:
        dados = _resposta(
            {"text": "Raciocinio interno que nao deve sair", "thought": True},
            {"text": '{"resumo":"ok","interpretacao":"ok"}'},
        )
        texto = _extrair_texto(dados)
        assert "Raciocinio" not in texto
        assert texto == '{"resumo":"ok","interpretacao":"ok"}'

    def test_sem_thought_concatena_tudo(self) -> None:
        dados = _resposta({"text": "abc"}, {"text": "def"})
        assert _extrair_texto(dados) == "abcdef"

    def test_thought_false_nao_filtra(self) -> None:
        dados = _resposta({"text": "abc", "thought": False})
        assert _extrair_texto(dados) == "abc"

    def test_thought_ausente_nao_filtra(self) -> None:
        dados = _resposta({"text": "abc"})
        assert _extrair_texto(dados) == "abc"

    def test_apenas_thought_devolve_vazio(self) -> None:
        dados = _resposta({"text": "so pensamento", "thought": True})
        assert _extrair_texto(dados) == ""

    def test_json_sobrevive_quando_ha_thought_antes(self) -> None:
        """Cenário exato da falha: pensamento + JSON."""
        dados = _resposta(
            {"text": "Vou analisar as evidencias...", "thought": True},
            {"text": '{"resumo":"Evento com DATA em falha","interpretacao":"ok"}'},
        )
        texto = _extrair_texto(dados)
        carga = json.loads(texto)
        assert carga["resumo"].startswith("Evento")


# ==================================================== 3. CERCA MARKDOWN
class TestCercaMarkdown:
    def test_remove_cerca_json(self) -> None:
        bruto = f'{CERCA}json\n{{"a":1}}\n{CERCA}'
        assert _strip_code_fence(bruto) == '{"a":1}'

    def test_remove_cerca_simples(self) -> None:
        bruto = f'{CERCA}\n{{"a":1}}\n{CERCA}'
        assert _strip_code_fence(bruto) == '{"a":1}'

    def test_sem_cerca_passa_intacto(self) -> None:
        assert _strip_code_fence('{"a":1}') == '{"a":1}'

    def test_idempotente(self) -> None:
        bruto = f'{CERCA}json\n{{"a":1}}\n{CERCA}'
        uma = _strip_code_fence(bruto)
        duas = _strip_code_fence(uma)
        assert uma == duas == '{"a":1}'

    def test_json_com_cerca_e_parseavel(self) -> None:
        bruto = f'{CERCA}json\n{{"resumo":"x","interpretacao":"y"}}\n{CERCA}'
        carga = json.loads(_strip_code_fence(bruto))
        assert carga["resumo"] == "x"

    def test_desembrulhar_da_camada_de_aplicacao(self) -> None:
        bruto = f'{CERCA}json\n{{"a":1}}\n{CERCA}'
        assert _desembrulhar(bruto) == '{"a":1}'

    def test_desembrulhar_aceita_vazio(self) -> None:
        assert _desembrulhar("") == ""


# ============================================== 4. finishReason / bloqueio
class TestDiagnosticoResposta:
    def test_stop_e_utilizavel(self) -> None:
        assert _diagnosticar_resposta(_resposta(finish="STOP")) is None

    def test_max_tokens_e_incompleta(self) -> None:
        problema = _diagnosticar_resposta(_resposta(finish="MAX_TOKENS"))
        assert problema is not None
        assert "truncada" in problema

    def test_safety_e_bloqueio(self) -> None:
        problema = _diagnosticar_resposta(_resposta(finish="SAFETY"))
        assert problema is not None
        assert "seguran" in problema

    def test_recitation(self) -> None:
        problema = _diagnosticar_resposta(_resposta(finish="RECITATION"))
        assert problema is not None
        assert "recita" in problema

    def test_finish_reason_desconhecido_e_reportado(self) -> None:
        problema = _diagnosticar_resposta(_resposta(finish="OTHER"))
        assert problema is not None
        assert "OTHER" in problema

    def test_prompt_feedback_block_reason(self) -> None:
        dados = {"promptFeedback": {"blockReason": "SAFETY"}}
        problema = _diagnosticar_resposta(dados)
        assert problema is not None
        assert "bloqueada" in problema

    def test_sem_candidatos(self) -> None:
        problema = _diagnosticar_resposta({"candidates": []})
        assert problema == "resposta sem candidatos"

    def test_nao_e_dict(self) -> None:
        assert _diagnosticar_resposta("texto") is not None

    def test_finish_ausente_e_aceito(self) -> None:
        dados = {"candidates": [{"content": {"parts": [{"text": "x"}]}}]}
        assert _diagnosticar_resposta(dados) is None


# ================================================= 5. VALIDAÇÃO DE CITAÇÕES
class TestCitacoes:
    def test_citacao_valida_nao_gera_aviso(self) -> None:
        carga = {"inconsistencias": ["Evidencia DATA em falha"]}
        assert _validar_citacoes(carga, {"DATA", "PERIOD"}) == []

    def test_citacao_de_evidencia_nao_enviada_gera_aviso(self) -> None:
        carga = {"inconsistencias": ["Evidencia SEMANTICS divergente"]}
        avisos = _validar_citacoes(carga, {"DATA"})
        assert avisos
        assert "SEMANTICS" in avisos[0]

    def test_lista_vazia_nao_gera_aviso(self) -> None:
        assert _validar_citacoes({"hipoteses": []}, {"DATA"}) == []

    def test_campo_ausente_nao_quebra(self) -> None:
        assert _validar_citacoes({}, {"DATA"}) == []

    def test_tipo_inesperado_nao_quebra(self) -> None:
        assert _validar_citacoes({"recomendacoes": "texto"}, {"DATA"}) == []


# ================================= 6. FLUXO COMPLETO: falha real -> sucesso
class TestFluxoReal:
    """Reproduz o cenário da primeira chamada e confirma a correção."""

    def test_cenario_que_falhou_agora_funciona(self) -> None:
        # O que o modelo provavelmente devolveu: pensamento + prosa em cerca.
        resposta_bruta = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": "Analisando as cinco evidencias...",
                                "thought": True,
                            },
                            {
                                "text": (
                                    f"{CERCA}json\n"
                                    '{"resumo":"Evento com DATA em falha",'
                                    '"interpretacao":"Associacao nao confirmada"}\n'
                                    f"{CERCA}"
                                )
                            },
                        ]
                    },
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 787,
                "candidatesTokenCount": 36,
            },
        }

        assert _diagnosticar_resposta(resposta_bruta) is None
        texto = _extrair_texto(resposta_bruta)
        texto = _strip_code_fence(texto)
        carga = json.loads(texto)
        normalizado = _normalizar_interpretativo(carga)

        assert normalizado["resumo"] == "Evento com DATA em falha"
        assert normalizado["interpretacao"] == "Associacao nao confirmada"

    def test_prosa_pura_continua_invalida(self) -> None:
        """Não aceitamos qualquer texto: prosa sem JSON segue sendo erro."""
        texto = "A associacao nao foi confirmada porque a evidencia DATA falhou."
        with pytest.raises(json.JSONDecodeError):
            json.loads(_strip_code_fence(texto))

    def test_truncamento_e_reportado_como_incompleto(self) -> None:
        """MAX_TOKENS não é 'JSON inválido' — é resposta incompleta."""
        dados = _resposta({"text": '{"resumo":"corta'}, finish="MAX_TOKENS")
        problema = _diagnosticar_resposta(dados)
        assert problema is not None
        assert "truncada" in problema

# ================================ 7. TOKENS PRESERVADOS NA FALHA
class TestTokensNaFalha:
    """Tokens devem ser extraídos mesmo quando a resposta é rejeitada.

    A segunda validação real gravou 0/0 porque `_diagnosticar_resposta` rodava
    ANTES de `_extrair_uso`. Numa resposta truncada por MAX_TOKENS, saber o
    consumo é justamente o dado que orienta a correção.
    """

    def test_uso_extraido_de_resposta_truncada(self) -> None:
        from app.infrastructure.gemini import _extrair_uso

        dados = {
            "candidates": [{"finishReason": "MAX_TOKENS"}],
            "usageMetadata": {
                "promptTokenCount": 787,
                "candidatesTokenCount": 1200,
            },
        }
        assert _diagnosticar_resposta(dados) is not None  # rejeitada
        assert _extrair_uso(dados) == (787, 1200)  # mas medida

    def test_uso_extraido_sem_candidatos(self) -> None:
        from app.infrastructure.gemini import _extrair_uso

        dados = {
            "candidates": [],
            "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 0},
        }
        assert _diagnosticar_resposta(dados) is not None
        assert _extrair_uso(dados) == (500, 0)
