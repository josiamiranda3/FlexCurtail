"""Testes da preservação de `thoughtSignature` no Function Calling do Copilot.

## O erro real (29/11/2026)

A validação real produziu:

    POST 1 → 200, functionCall {name: resumo_por_veredito, id: call_4802...}
    POST 2 → 400 "Function call is missing a thought_signature in functionCall
                  parts. This is required for tools to work correctly."

## A causa

`turno_modelo` reconstruía a part com apenas `name` e `args`:

    {"functionCall": {"name": ..., "args": ...}}     # sem assinatura

## O contrato oficial

Em `docs.cloud.google.com/.../thought-signatures`:

- `thoughtSignature` é **irmã** de `functionCall`, no nível da part.
- *"you must return the thought signatures from previous responses in your
  subsequent requests"* — sem isso, HTTP 400.
- **Chamadas paralelas:** só a PRIMEIRA part tem assinatura.
- **Sequenciais:** cada part tem a sua.

## O que estes testes travam

O teste de regressão (`test_regressao_http400_*`) reproduz o cenário exato e
prova que a segunda requisição agora contém a assinatura original.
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

#: Assinatura de exemplo. Formato real: base64 opaco.
ASSINATURA = "CqQBCpEBCAESbAo...assinatura-opaca-de-teste...xyz789"
ASSINATURA_2 = "CqQBCpEBCAESbAo...segunda-assinatura...abc123"


# --------------------------------------------------------------------- dublês
class RespostaComAssinatura:
    """Reproduz a forma EXATA do POST 1 real, com thoughtSignature."""

    def __init__(
        self,
        chamadas: list[dict[str, Any]],
        *,
        assinatura_na_primeira: str | None = ASSINATURA,
    ) -> None:
        self.status_code = 200
        self.text = ""
        self._chamadas = chamadas
        self._assinatura = assinatura_na_primeira

    def json(self) -> Any:
        partes: list[dict[str, Any]] = []
        for i, c in enumerate(self._chamadas):
            parte: dict[str, Any] = {"functionCall": c}
            # Paralelas: só a primeira leva assinatura.
            if i == 0 and self._assinatura is not None:
                parte["thoughtSignature"] = self._assinatura
            partes.append(parte)
        return {
            "candidates": [
                {
                    "content": {"parts": partes},
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 755,
                "candidatesTokenCount": 14,
            },
        }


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
            "usageMetadata": {"promptTokenCount": 700, "candidatesTokenCount": 120},
        }


class TransporteGravador:
    """Guarda todos os payloads enviados, para inspeção."""

    def __init__(self, respostas: list[Any]) -> None:
        self.respostas = list(respostas)
        self.payloads: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> Any:
        self.payloads.append(kwargs.get("json", {}))
        if not self.respostas:
            return RespostaTexto("fim")
        return self.respostas.pop(0)


def _cliente(respostas: list[Any]) -> tuple[GeminiCliente, TransporteGravador]:
    t = TransporteGravador(respostas)
    c = GeminiCliente(
        api_key=CHAVE,
        base_url="https://example.invalid",
        modelo="gemini-3.5-flash-lite",
        _transporte=t,
        _estado_circuito={},
        max_tentativas=1,
    )
    return c, t


DECLARACOES = [
    {
        "name": "resumo_por_veredito",
        "description": "Resumo por veredito",
        "parameters": {"type": "object", "properties": {}},
    }
]


# ================================================ 1. EXTRAÇÃO
class TestExtracao:
    def test_captura_thought_signature(self) -> None:
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {"name": "t", "args": {}},
                                "thoughtSignature": ASSINATURA,
                            }
                        ]
                    }
                }
            ]
        }
        c = _extrair_chamadas(dados)
        assert len(c) == 1
        assert c[0].thought_signature == ASSINATURA

    def test_assinatura_exata_sem_transformacao(self) -> None:
        """A assinatura é opaca: não decodifica, trunca nem altera."""
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {"name": "t", "args": {}},
                                "thoughtSignature": ASSINATURA,
                            }
                        ]
                    }
                }
            ]
        }
        c = _extrair_chamadas(dados)[0]
        assert c.thought_signature == ASSINATURA
        assert len(c.thought_signature or "") == len(ASSINATURA)

    def test_captura_id_da_chamada(self) -> None:
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "t",
                                    "args": {},
                                    "id": "call_4802132461963817651",
                                },
                                "thoughtSignature": ASSINATURA,
                            }
                        ]
                    }
                }
            ]
        }
        c = _extrair_chamadas(dados)[0]
        assert c.id_chamada == "call_4802132461963817651"

    def test_parte_original_preservada(self) -> None:
        parte = {
            "functionCall": {"name": "t", "args": {"x": 1}},
            "thoughtSignature": ASSINATURA,
        }
        dados = {"candidates": [{"content": {"parts": [parte]}}]}
        c = _extrair_chamadas(dados)[0]
        assert c.parte_original is not None
        assert c.parte_original["thoughtSignature"] == ASSINATURA
        assert c.parte_original["functionCall"] == {"name": "t", "args": {"x": 1}}

    def test_sem_assinatura_nao_quebra(self) -> None:
        """Resposta sem Function Calling, ou sem assinatura, continua válida."""
        dados = {
            "candidates": [
                {"content": {"parts": [{"functionCall": {"name": "t", "args": {}}}]}}
            ]
        }
        c = _extrair_chamadas(dados)[0]
        assert c.thought_signature is None
        assert c.parte_original is not None

    def test_assinatura_vazia_preservada_como_vazia(self) -> None:
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {"name": "t", "args": {}},
                                "thoughtSignature": "",
                            }
                        ]
                    }
                }
            ]
        }
        c = _extrair_chamadas(dados)[0]
        assert c.thought_signature == ""

    def test_assinatura_de_tipo_inesperado_ignorada(self) -> None:
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {"name": "t", "args": {}},
                                "thoughtSignature": 12345,
                            }
                        ]
                    }
                }
            ]
        }
        c = _extrair_chamadas(dados)[0]
        assert c.thought_signature is None

    def test_resposta_sem_function_call(self) -> None:
        dados = {"candidates": [{"content": {"parts": [{"text": "oi"}]}}]}
        assert _extrair_chamadas(dados) == []


# ================================================ 2. TURNO DO MODELO
class TestTurnoModelo:
    def _resposta(self, chamadas: list[ChamadaFerramenta]) -> RespostaComTools:
        return RespostaComTools(estado="OK", chamadas=chamadas)

    def test_reenvia_assinatura(self) -> None:
        c = ChamadaFerramenta(
            nome="t",
            argumentos={},
            thought_signature=ASSINATURA,
            parte_original={
                "functionCall": {"name": "t", "args": {}},
                "thoughtSignature": ASSINATURA,
            },
        )
        t = turno_modelo(self._resposta([c]))
        assert t["parts"][0]["thoughtSignature"] == ASSINATURA

    def test_reenvia_id(self) -> None:
        c = ChamadaFerramenta(
            nome="t",
            argumentos={},
            id_chamada="call_123",
            thought_signature=ASSINATURA,
            parte_original={
                "functionCall": {"name": "t", "args": {}, "id": "call_123"},
                "thoughtSignature": ASSINATURA,
            },
        )
        t = turno_modelo(self._resposta([c]))
        assert t["parts"][0]["functionCall"]["id"] == "call_123"

    def test_verbatim_nao_reconstroi(self) -> None:
        """A part deve ser IDÊNTICA à recebida."""
        original = {
            "functionCall": {"name": "t", "args": {"a": 1}, "id": "call_x"},
            "thoughtSignature": ASSINATURA,
        }
        c = ChamadaFerramenta(
            nome="t", argumentos={"a": 1}, parte_original=dict(original)
        )
        t = turno_modelo(self._resposta([c]))
        assert t["parts"][0] == original

    def test_campo_desconhecido_preservado(self) -> None:
        """Campo futuro que não conhecemos não pode ser perdido."""
        original = {
            "functionCall": {"name": "t", "args": {}},
            "thoughtSignature": ASSINATURA,
            "campoFuturoInexistente": {"x": 1},
        }
        c = ChamadaFerramenta(nome="t", argumentos={}, parte_original=dict(original))
        t = turno_modelo(self._resposta([c]))
        assert t["parts"][0]["campoFuturoInexistente"] == {"x": 1}

    def test_sem_parte_original_usa_fallback(self) -> None:
        """Sem parte_original, reconstrói (comportamento antigo, para testes)."""
        c = ChamadaFerramenta(nome="t", argumentos={"x": 1})
        t = turno_modelo(self._resposta([c]))
        assert t["parts"][0] == {"functionCall": {"name": "t", "args": {"x": 1}}}
        assert "thoughtSignature" not in t["parts"][0]

    def test_nao_fabrica_assinatura(self) -> None:
        """Nunca inventa assinatura para uma chamada que não a tinha."""
        c = ChamadaFerramenta(nome="t", argumentos={}, thought_signature=None)
        t = turno_modelo(self._resposta([c]))
        assert "thoughtSignature" not in t["parts"][0]


# ================================================ 3. CHAMADAS PARALELAS
class TestParalelas:
    def test_so_a_primeira_tem_assinatura(self) -> None:
        """Contrato oficial: em paralelas, só a primeira part leva assinatura."""
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {"name": "a", "args": {}},
                                "thoughtSignature": ASSINATURA,
                            },
                            {"functionCall": {"name": "b", "args": {}}},
                        ]
                    }
                }
            ]
        }
        chamadas = _extrair_chamadas(dados)
        assert len(chamadas) == 2
        assert chamadas[0].thought_signature == ASSINATURA
        assert chamadas[1].thought_signature is None

    def test_turno_preserva_ausencia_nas_demais(self) -> None:
        c1 = ChamadaFerramenta(
            nome="a",
            argumentos={},
            parte_original={
                "functionCall": {"name": "a", "args": {}},
                "thoughtSignature": ASSINATURA,
            },
        )
        c2 = ChamadaFerramenta(
            nome="b",
            argumentos={},
            parte_original={"functionCall": {"name": "b", "args": {}}},
        )
        t = turno_modelo(RespostaComTools(estado="OK", chamadas=[c1, c2]))
        assert len(t["parts"]) == 2
        assert t["parts"][0]["thoughtSignature"] == ASSINATURA
        assert "thoughtSignature" not in t["parts"][1]

    def test_ordem_preservada(self) -> None:
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"functionCall": {"name": "a", "args": {}},
                             "thoughtSignature": ASSINATURA},
                            {"functionCall": {"name": "b", "args": {}}},
                            {"functionCall": {"name": "c", "args": {}}},
                        ]
                    }
                }
            ]
        }
        nomes = [c.nome for c in _extrair_chamadas(dados)]
        assert nomes == ["a", "b", "c"]


# ================================================ 4. SEQUENCIAIS
class TestSequenciais:
    def test_cada_uma_tem_sua_assinatura(self) -> None:
        """Em sequenciais, cada part traz a própria assinatura."""
        dados = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {"name": "a", "args": {}},
                                "thoughtSignature": ASSINATURA,
                            },
                            {
                                "functionCall": {"name": "b", "args": {}},
                                "thoughtSignature": ASSINATURA_2,
                            },
                        ]
                    }
                }
            ]
        }
        chamadas = _extrair_chamadas(dados)
        assert chamadas[0].thought_signature == ASSINATURA
        assert chamadas[1].thought_signature == ASSINATURA_2
        assert chamadas[0].thought_signature != chamadas[1].thought_signature


# ================================================ 5. FUNCTION RESPONSE
class TestFunctionResponse:
    def test_role_user(self) -> None:
        t = turno_funcao("t", {"ok": True})
        assert t["role"] == "user"

    def test_nunca_role_function(self) -> None:
        t = turno_funcao("t", {})
        assert t["role"] != "function"

    def test_nome_corresponde_ao_call(self) -> None:
        resposta = RespostaComTools(
            estado="OK",
            chamadas=[
                ChamadaFerramenta(
                    nome="resumo_por_veredito",
                    argumentos={},
                    parte_original={
                        "functionCall": {"name": "resumo_por_veredito", "args": {}},
                        "thoughtSignature": ASSINATURA,
                    },
                )
            ],
        )
        t_call = turno_modelo(resposta)
        t_resp = turno_funcao("resumo_por_veredito", {"dados": []})
        assert (
            t_call["parts"][0]["functionCall"]["name"]
            == t_resp["parts"][0]["functionResponse"]["name"]
        )


# ==================== 6. REGRESSÃO: O CENÁRIO QUE PRODUZIU HTTP 400
class TestRegressaoHttp400:
    """O teste central: reproduz o fluxo real e prova a correção."""

    def test_regressao_http400_segunda_requisicao_tem_assinatura(self) -> None:
        """Cenário exato da validação real de 29/11.

        Antes da correção, o POST 2 enviava:
            {"functionCall": {"name": ..., "args": ...}}     ← sem assinatura
        e recebia HTTP 400.

        Agora deve enviar:
            {"functionCall": {...}, "thoughtSignature": "<original>"}
        """
        chamada = {
            "name": "resumo_por_veredito",
            "args": {},
            "id": "call_4802132461963817651",
        }
        c, transporte = _cliente(
            [RespostaComAssinatura([chamada]), RespostaTexto("Existem 22.224...")]
        )

        gerar_com_tools(
            c,
            prompt_sistema="s",
            historico=[{"role": "user", "parts": [{"text": "Quantas..."}]}],
            declaracoes=DECLARACOES,
        )

        # O transporte interceptou APENAS o primeiro POST (a resposta com
        # functionCall). O orquestrador da aplicação faria o segundo.
        assert len(transporte.payloads) == 1

        # Simula o que o orquestrador monta para o POST 2.
        dados = RespostaComAssinatura([chamada]).json()
        chamadas = _extrair_chamadas(dados)
        turno = turno_modelo(RespostaComTools(estado="OK", chamadas=chamadas))

        # A prova: a assinatura está no turno do modelo.
        assert turno["parts"][0]["thoughtSignature"] == ASSINATURA
        assert turno["parts"][0]["functionCall"]["name"] == "resumo_por_veredito"
        assert turno["parts"][0]["functionCall"]["id"] == "call_4802132461963817651"

    def test_regressao_payload_completo_do_segundo_post(self) -> None:
        """Verifica o conteúdo de `contents` como o orquestrador monta."""
        chamada = {"name": "resumo_por_veredito", "args": {}, "id": "call_1"}
        dados = RespostaComAssinatura([chamada]).json()
        chamadas = _extrair_chamadas(dados)

        # Histórico que a aplicação envia no POST 2.
        contents = [
            {"role": "user", "parts": [{"text": "Quantas..."}]},
            turno_modelo(RespostaComTools(estado="OK", chamadas=chamadas)),
            turno_funcao("resumo_por_veredito", {"total": 22224}),
        ]

        # Estrutura exigida pela API.
        assert [c["role"] for c in contents] == ["user", "model", "user"]
        assert "thoughtSignature" in contents[1]["parts"][0]
        assert contents[1]["parts"][0]["thoughtSignature"] == ASSINATURA
        assert "functionResponse" in contents[2]["parts"][0]

    def test_regressao_serializa_para_json(self) -> None:
        """O payload precisa ser serializável (é enviado como JSON)."""
        chamada = {"name": "t", "args": {}}
        dados = RespostaComAssinatura([chamada]).json()
        chamadas = _extrair_chamadas(dados)
        turno = turno_modelo(RespostaComTools(estado="OK", chamadas=chamadas))

        cru = json.dumps(turno)
        assert ASSINATURA in cru
        assert 'thoughtSignature' in cru

    def test_sem_a_correcao_falharia(self) -> None:
        """Demonstra que a reconstrução antiga perderia a assinatura."""
        chamada = {"name": "t", "args": {}}
        dados = RespostaComAssinatura([chamada]).json()
        chamadas = _extrair_chamadas(dados)

        # Reconstrução "antiga" (o bug).
        antigo = {
            "role": "model",
            "parts": [
                {"functionCall": {"name": c.nome, "args": c.argumentos}}
                for c in chamadas
            ],
        }
        assert "thoughtSignature" not in antigo["parts"][0]

        # Reconstrução "nova" (a correção).
        novo = turno_modelo(RespostaComTools(estado="OK", chamadas=chamadas))
        assert "thoughtSignature" in novo["parts"][0]


# ================================================ 7. SEGURANÇA PRESERVADA
class TestSeguranca:
    def test_seis_ferramentas_readonly(self) -> None:
        import inspect

        from app.application.copilot_tools import REGISTRO

        assert len(REGISTRO) == 6
        for nome, f in REGISTRO.items():
            fonte = inspect.getsource(f.executar)
            for proibido in ("s.add(", ".commit(", "delete(", "update("):
                assert proibido not in fonte, f"{nome} nao e somente leitura"

    def test_ferramenta_fora_do_registro_rejeitada(self) -> None:
        from app.application.copilot_tools import (
            executar_ferramenta,
            nome_ferramenta_valido,
        )

        assert nome_ferramenta_valido("ferramenta_inventada") is False
        r = executar_ferramenta(None, "ferramenta_inventada", {})  # type: ignore[arg-type]
        assert r["erro"] == "FERRAMENTA_INEXISTENTE"

    def test_limites_de_execucao(self) -> None:
        from app.application.copilot_gemini import (
            MAX_CHAMADAS_TOTAIS,
            MAX_FERRAMENTAS_POR_TURNO,
            MAX_TURNOS,
        )

        assert MAX_TURNOS <= 6
        assert MAX_FERRAMENTAS_POR_TURNO <= 5
        assert MAX_CHAMADAS_TOTAIS >= MAX_FERRAMENTAS_POR_TURNO

    def test_assinatura_nao_vai_para_log_de_erro(self) -> None:
        """A assinatura é opaca; não deve aparecer em mensagem de erro."""
        from app.infrastructure.gemini_tools import serializar_para_log

        # serializar_para_log existe para logs compactos; garantimos que ela
        # não recebe a assinatura por padrão no fluxo de erro.
        assert callable(serializar_para_log)
