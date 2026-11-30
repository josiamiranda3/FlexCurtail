"""Testes do cliente ONS MCP — JSON-RPC mockado, sem rede.

Cobrem: schema real das tools (argumento `tema`, não `termo`), descoberta filtrada,
paginação por `has_more`/`next_offset`, exigência de proveniência, e
diferenciação de timeout/erro/contrato ausente.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.infrastructure import ons_mcp
from app.infrastructure.fontes_contrato import EstadoFonte
from app.infrastructure.ons_mcp import (
    ClienteOnsMcp,
    ConsultaRecusada,
    _detectar_erro,
    data_de_referencia,
)

#: Resposta real de `tools/list`, com o schema efetivamente exposto.
TOOLS_REAIS = [
    {
        "name": "buscar_dataset",
        "description": "Filtra o catalogo por termo",
        "inputSchema": {
            "type": "object",
            "properties": {"tema": {"type": "string"}, "orgao": {"type": ["string", "null"]}},
            "required": ["tema"],
            "additionalProperties": False,
        },
    },
    {
        "name": "listar_datasets",
        "description": "Lista o catalogo completo de datasets",
        "inputSchema": {"type": "object", "properties": {"orgao": {"type": ["string", "null"]}}},
    },
    {
        "name": "descrever_dataset",
        "description": "Contrato ODCS",
        "inputSchema": {
            "type": "object",
            "properties": {"nome_dataset": {"type": "string"}},
            "required": ["nome_dataset"],
        },
    },
    {
        "name": "executar_sql",
        "description": "SQL DuckDB read-only",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sql_query": {"type": "string"},
                "limit": {"type": "integer", "default": 100},
                "offset": {"type": "integer", "default": 0},
            },
            "required": ["sql_query"],
        },
    },
]


class RespostaRpc:
    def __init__(self, corpo: Any, status: int = 200) -> None:
        self.status_code = status
        self._corpo = corpo
        self.request = httpx.Request("POST", "https://exemplo.test/")
        self.headers = {"content-type": "application/json"}
        self.content = b""

    def json(self) -> Any:
        return self._corpo

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}", request=self.request, response=self
            )


class McpDuplo:
    """Roteia por `method` do payload JSON-RPC."""

    def __init__(self, respostas: dict[str, Any]) -> None:
        self.respostas = respostas
        self.chamadas: list[dict[str, Any]] = []

    def __enter__(self) -> McpDuplo:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def post(self, url: str, json: dict[str, Any] | None = None, **k: Any) -> Any:
        self.chamadas.append(json or {})
        metodo = (json or {}).get("method", "")
        if metodo == "notifications/initialized":
            return RespostaRpc({})

        valor = self.respostas.get(metodo)
        if valor is None:
            return RespostaRpc({"jsonrpc": "2.0", "id": 1, "result": {}})
        if isinstance(valor, Exception):
            raise valor
        if callable(valor):
            return valor(json or {})
        return valor

    def close(self) -> None:
        return None


def _init() -> RespostaRpc:
    return RespostaRpc(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "serverInfo": {"name": "MCP TIAGO", "version": "1.0.1"},
            },
        }
    )


def _tools() -> RespostaRpc:
    return RespostaRpc({"jsonrpc": "2.0", "id": 2, "result": {"tools": TOOLS_REAIS}})


def _texto(t: str) -> RespostaRpc:
    return RespostaRpc(
        {"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text", "text": t}]}}
    )


@pytest.fixture
def instalar(monkeypatch: pytest.MonkeyPatch):
    def _instalar(respostas: dict[str, Any]) -> tuple[ClienteOnsMcp, McpDuplo]:
        duplo = McpDuplo({"initialize": _init(), "tools/list": _tools(), **respostas})

        def fabrica(**kwargs: Any) -> McpDuplo:
            return duplo

        monkeypatch.setattr(ons_mcp.httpx, "Client", fabrica)
        monkeypatch.setattr(ons_mcp.time, "sleep", lambda *a: None)
        return ClienteOnsMcp(), duplo

    return _instalar


# =============================================================== contrato
class TestContratoReal:
    def test_argumento_e_tema_nao_termo(self, instalar) -> None:
        """O schema real exige `tema`. Enviar `termo` causa validation error."""
        c, duplo = instalar(
            {"tools/call": lambda p: _texto("### 1. [ONS] `cmo-semi-horario` — relevancia: alta")}
        )
        c.buscar("custo marginal")
        chamada = next(x for x in duplo.chamadas if x.get("method") == "tools/call")
        assert chamada["params"]["arguments"] == {"tema": "custo marginal"}
        assert "termo" not in chamada["params"]["arguments"]

    def test_verificar_expoe_as_4_tools(self, instalar) -> None:
        c, _ = instalar({})
        r = c.verificar()
        assert r.estado is EstadoFonte.AVAILABLE
        assert r.detalhe["tools"] == [
            "buscar_dataset", "descrever_dataset", "executar_sql", "listar_datasets"
        ]

    def test_tool_ausente_vira_schema_changed(self, instalar) -> None:
        c, _ = instalar(
            {
                "tools/list": RespostaRpc(
                    {"jsonrpc": "2.0", "id": 2,
                     "result": {"tools": [TOOLS_REAIS[2]]}}
                )
            }
        )
        r = c.verificar()
        assert r.estado is EstadoFonte.SCHEMA_CHANGED
        assert "ausentes" in r.motivo


# ============================================================= descoberta
class TestDescoberta:
    def test_filtra_relevancia_alta_e_exclui_fotovoltaica(self, instalar) -> None:
        texto = (
            "### 1. [ONS] `cmo-semi-horario` — relevancia: alta (score 54)\n"
            "### 2. [ONS] `restricao_coff_eolica_usi` — relevancia: alta (score 77)\n"
            "### 3. [ONS] `restricao_coff_fotovoltaica` — relevancia: alta (score 49)\n"
            "### 4. [ONS] `carga-energia` — relevancia: alta (score 40)\n"
            "### 5. [ONS] `cvu-usitermica` — relevancia: media (score 30)\n"
        )
        c, _ = instalar({"tools/call": lambda p: _texto(texto)})
        nomes = {r.dataset for r in c.descobrir()}
        assert "cmo-semi-horario" in nomes
        assert "restricao_coff_eolica_usi" in nomes
        assert "restricao_coff_fotovoltaica" not in nomes
        assert "carga-energia" not in nomes
        assert "cvu-usitermica" not in nomes


# ============================================================== paginação
class TestPaginacao:
    @staticmethod
    def _pagina(n: int, has_more: bool, proximo: int | None) -> str:
        rodape = f"\n\n*[Paginacao: exibindo 1-{n} | has_more={has_more}"
        if proximo is not None:
            rodape += f" | next_offset={proximo}"
        rodape += "]*"
        return (
            "| a | b |\n|---|---|\n| 1 | 2 |"
            + rodape
            + '\n\n```result-schema\n{"query_id": "q1", "columns": []}\n```'
            + '\n\n```tiago-dados-abertos-sources\n'
            + '{"sources": [{"dataset": "cmo-semi-horario"}]}\n```'
        )

    def test_percorre_ate_has_more_false(self, instalar) -> None:
        paginas = [
            self._pagina(1, True, 1),
            self._pagina(1, True, 2),
            self._pagina(1, False, None),
        ]
        estado = {"i": 0}

        def proxima(p: dict[str, Any]) -> RespostaRpc:
            i = estado["i"]
            estado["i"] = i + 1
            return _texto(paginas[min(i, len(paginas) - 1)])

        c, _ = instalar({"tools/call": proxima})
        linhas, paginas_lidas = c.consultar_tudo("SELECT 1", limit=1)
        assert len(paginas_lidas) == 3
        assert len(linhas) == 3

    def test_estagnacao_aborta(self, instalar) -> None:
        """`next_offset` que não avança não pode girar para sempre."""
        c, _ = instalar({"tools/call": lambda p: _texto(self._pagina(1, True, 0))})
        with pytest.raises(RuntimeError, match="estagnou"):
            c.consultar_tudo("SELECT 1", limit=1)

    def test_sem_proveniencia_recusa(self, instalar) -> None:
        """Resultado sem `sources`/`result-schema` não é aceito."""
        c, _ = instalar(
            {"tools/call": lambda p: _texto("| a |\n|---|\n| 1 |")}
        )
        with pytest.raises(RuntimeError, match="proveniencia"):
            c.consultar_tudo("SELECT 1")

    def test_captura_proveniencia(self, instalar) -> None:
        c, _ = instalar({"tools/call": lambda p: _texto(self._pagina(1, False, None))})
        pag = c.executar_sql("SELECT 1", limit=1)
        assert pag.sources[0]["dataset"] == "cmo-semi-horario"
        assert pag.query_id == "q1"


# ================================================================== erros
class TestErros:
    def test_timeout_vira_network_error(self, instalar) -> None:
        c, _ = instalar({"tools/list": httpx.ReadTimeout("estourou")})
        r = c.verificar()
        assert r.estado is EstadoFonte.NETWORK_ERROR

    def test_falha_de_rede_vira_network_error(self, instalar) -> None:
        c, _ = instalar({"tools/list": httpx.ConnectError("DNS")})
        r = c.verificar()
        assert r.estado is EstadoFonte.NETWORK_ERROR

    def test_contrato_ausente(self, instalar) -> None:
        """`descrever_dataset` de dataset inexistente devolve erro do servidor."""
        def erro(p: dict[str, Any]) -> RespostaRpc:
            return RespostaRpc(
                {"jsonrpc": "2.0", "id": 3,
                 "error": {"code": -32602, "message": "dataset nao encontrado"}}
            )

        c, _ = instalar({"tools/call": erro})
        with pytest.raises(RuntimeError, match="nao encontrado"):
            c.descrever("dataset-inexistente")

    def test_sql_invalido_devolve_erro(self, instalar) -> None:
        def erro(p: dict[str, Any]) -> RespostaRpc:
            return RespostaRpc(
                {"jsonrpc": "2.0", "id": 3,
                 "error": {"code": -32000, "message": "SQL invalido: no such column"}}
            )

        c, _ = instalar({"tools/call": erro})
        with pytest.raises(RuntimeError, match="SQL invalido"):
            c.executar_sql("SELECT coluna_que_nao_existe FROM t")


# ============================================================ interpretação
class TestInterpretacao:
    def test_extrai_tabela_markdown(self, instalar) -> None:
        texto = (
            "| id_subsistema | din_instante | cmo |\n"
            "|---|---|---|\n"
            "| NE | 2025-09-01 00:00:00 | 296.78 |\n"
            "| S | 2025-09-01 00:00:00 | 296.78 |\n"
            "\n*[Paginacao: exibindo 1-2 | has_more=False]*\n"
            '\n```result-schema\n{"query_id":"q","columns":[{"name":"cmo","unit":"R$/MWh"}]}\n```'
            '\n```tiago-dados-abertos-sources\n{"sources":[{"dataset":"cmo-semi-horario"}]}\n```'
        )
        c, _ = instalar({"tools/call": lambda p: _texto(texto)})
        pag = c.executar_sql("SELECT 1")
        assert pag.colunas == ["id_subsistema", "din_instante", "cmo"]
        assert len(pag.linhas) == 2
        assert pag.linhas[0]["cmo"] == "296.78"
        assert pag.has_more is False

    def test_data_de_referencia_usa_coluna_temporal(self, instalar) -> None:
        texto = (
            "| din_instante | cmo |\n|---|---|\n"
            "| 2025-09-01 00:00:00 | 1.0 |\n"
            "| 2025-09-01 03:30:00 | 2.0 |\n"
            '\n```result-schema\n{"columns":[{"name":"din_instante","role":"temporal"}]}\n```'
            '\n```tiago-dados-abertos-sources\n{"sources":[{"dataset":"x"}]}\n```'
        )
        c, _ = instalar({"tools/call": lambda p: _texto(texto)})
        pag = c.executar_sql("SELECT 1")
        d = data_de_referencia(pag)
        assert d is not None
        assert d.hour == 3 and d.minute == 30


# ========================================================= seguranca do SQL
class TestSqlDestrutivo:
    """O servidor MCP bloqueia SQL destrutivo devolvendo texto de erro.

    Verificado em execucao real contra `DROP`, `DELETE`, `INSERT`, `CREATE`,
    `UPDATE`, `ATTACH`, `COPY` e multi-statement. Todos devolvem
    `[ERRO] Comando bloqueado: '<CMD>' nao e permitido.`

    O cliente NAO pode tratar isso como "consulta sem resultados": seria
    transformar um bloqueio de seguranca em sucesso vazio.
    """

    @pytest.mark.parametrize(
        "comando",
        ["DROP", "DELETE", "INSERT", "CREATE", "UPDATE", "ATTACH", "COPY"],
    )
    def test_comando_bloqueado_levanta_excecao(self, instalar, comando) -> None:
        texto = f"[ERRO] Comando bloqueado: '{comando}' nao e permitido.."
        c, _ = instalar({"tools/call": lambda p: _texto(texto)})

        with pytest.raises(ConsultaRecusada, match="bloqueado"):
            c.executar_sql(f"{comando} TABLE x")

    def test_multi_statement_bloqueado(self, instalar) -> None:
        texto = "[ERRO] Comando bloqueado: 'DROP' nao e permitido.."
        c, _ = instalar({"tools/call": lambda p: _texto(texto)})
        with pytest.raises(ConsultaRecusada):
            c.executar_sql("SELECT 1; DROP TABLE cmo")

    def test_erro_de_binder_levanta(self, instalar) -> None:
        """Coluna inexistente gera Binder Error, nao resultado vazio."""
        texto = "Error: Binder Error: Referenced column \"x\" not found in FROM clause"
        c, _ = instalar({"tools/call": lambda p: _texto(texto)})
        with pytest.raises(ConsultaRecusada, match="Binder"):
            c.executar_sql("SELECT x FROM t")

    def test_erro_de_parser_levanta(self, instalar) -> None:
        c, _ = instalar(
            {"tools/call": lambda p: _texto("Parser Error: syntax error at or near")}
        )
        with pytest.raises(ConsultaRecusada):
            c.executar_sql("SELEC * FORM t")

    def test_consulta_legitima_nao_e_afetada(self, instalar) -> None:
        """O detector nao pode gerar falso positivo em resultado normal."""
        texto = (
            "| id_subsistema | cmo |\n|---|---|\n| NE | 296.78 |\n"
            "\n*[Paginacao: exibindo 1-1 | has_more=False]*\n"
            '\n```result-schema\n{"query_id":"q","columns":[]}\n```'
            '\n```tiago-dados-abertos-sources\n{"sources":[{"dataset":"x"}]}\n```'
        )
        c, _ = instalar({"tools/call": lambda p: _texto(texto)})
        r = c.executar_sql("SELECT 1")
        assert len(r.linhas) == 1

    def test_consultar_tudo_propaga_recusa(self, instalar) -> None:
        """O laco de paginacao nao engole a recusa."""
        c, _ = instalar(
            {"tools/call": lambda p: _texto("[ERRO] Comando bloqueado: 'DROP'.")}
        )
        with pytest.raises(ConsultaRecusada):
            c.consultar_tudo("DROP TABLE x")


class TestDetectorDeErro:
    """Testes diretos do detector, incluindo casos que NAO devem disparar."""

    @pytest.mark.parametrize(
        "texto",
        [
            "[ERRO] Comando bloqueado: 'DROP' nao e permitido.",
            "Error: Binder Error: coluna nao existe",
            "Parser Error: syntax error",
            "Catalog Error: Table with name x does not exist",
        ],
    )
    def test_detecta(self, texto: str) -> None:
        assert _detectar_erro(texto) is not None

    @pytest.mark.parametrize(
        "texto",
        [
            "| id_subsistema | cmo |\n|---|---|\n| NE | 296.78 |",
            "",
            "## Datasets para: 'restricao eolica'",
            "*[Paginacao: exibindo 1-10 | has_more=True | next_offset=10]*",
        ],
    )
    def test_nao_detecta_falso_positivo(self, texto: str) -> None:
        assert _detectar_erro(texto) is None
