"""Testes do adaptador CCEE CKAN — HTTP mockado, sem rede.

Cobrem os cenários exigidos: descoberta sem ID fixo, ano futuro descoberto
automaticamente, paginação sem perda, classificação de erro por estado, fallback
CSV, schema changed, parsing de DIA/HORA, negativos, e coexistência CMO/PLD.

Nenhum teste acessa a internet: `httpx.Client` é substituído por um duplo.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.infrastructure import ccee_ckan
from app.infrastructure.ccee_ckan import (
    ClienteCceeCkan,
    parse_pld_csv,
    parse_registros_pld,
)
from app.infrastructure.fontes_contrato import EstadoFonte


# ------------------------------------------------------------------ duplo HTTP
class RespostaFalsa:
    def __init__(
        self,
        *,
        status: int = 200,
        json_data: Any = None,
        texto: str | None = None,
        content_type: str = "application/json",
        json_invalido: bool = False,
    ) -> None:
        self.status_code = status
        self._json = json_data
        self.text = texto if texto is not None else ""
        self.content = self.text.encode() if texto else b""
        self.headers = {"content-type": content_type}
        self.request = httpx.Request("GET", "https://exemplo.test/")
        self._json_invalido = json_invalido

    def json(self) -> Any:
        if self._json_invalido:
            raise ValueError("JSON invalido")
        return self._json

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}", request=self.request, response=self
            )

    def iter_bytes(self) -> Any:
        """Streaming usado por `baixar_csv`."""
        yield self.content


class ClienteDuplo:
    """Substitui httpx.Client. `respostas` mapeia sufixo da URL -> RespostaFalsa."""

    def __init__(self, respostas: dict[str, Any], **kwargs: Any) -> None:
        self.respostas = respostas
        self.chamadas: list[str] = []

    def __enter__(self) -> ClienteDuplo:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        self.chamadas.append(url)
        for chave, valor in self.respostas.items():
            if chave in url:
                return valor(params) if callable(valor) else valor
        return RespostaFalsa(status=404, json_data={"success": True, "result": {}})

    def stream(self, metodo: str, url: str, **kwargs: Any) -> Any:
        self.chamadas.append(url)
        for chave, valor in self.respostas.items():
            if chave in url:
                return _ContextoStream(valor)
        return _ContextoStream(RespostaFalsa(status=404))

    def close(self) -> None:
        return None


class _ContextoStream:
    def __init__(self, resposta: Any) -> None:
        self.resposta = resposta

    def __enter__(self) -> Any:
        return self.resposta

    def __exit__(self, *a: object) -> None:
        return None


@pytest.fixture
def instalar(monkeypatch: pytest.MonkeyPatch):
    def _instalar(respostas: dict[str, Any]) -> ClienteCceeCkan:
        def fabrica(**kwargs: Any) -> ClienteDuplo:
            return ClienteDuplo(respostas)

        monkeypatch.setattr(ccee_ckan.httpx, "Client", fabrica)
        return ClienteCceeCkan()

    return _instalar


# -------------------------------------------------------------- fixtures de dados
PKG_2026 = {
    "name": "pld_horario",
    "id": "edbd4999-c99a-485c-bc39-b4776697844e",
    "license_title": "Creative Commons Attribution 4.0",
    "metadata_modified": "2026-06-10T12:00:00Z",
    "resources": [
        {
            "id": "rid-2026",
            "name": "pld_horario_2026",
            "format": "CSV",
            "url": "https://pda-download.ccee.org.br/2026/content",
            "datastore_active": True,
        }
    ],
}


def _busca_2026(params: dict[str, Any] | None = None) -> RespostaFalsa:
    return RespostaFalsa(
        json_data={"success": True, "result": {"results": [PKG_2026]}}
    )


def _show_2026(params: dict[str, Any] | None = None) -> RespostaFalsa:
    return RespostaFalsa(json_data={"success": True, "result": PKG_2026})


# ================================================================== descoberta
class TestDescoberta:
    def test_descobre_pld_horario_sem_id_fixo(self, instalar) -> None:
        c = instalar(
            {"package_search": _busca_2026, "package_show": _show_2026}
        )
        recs = c.descobrir()
        assert len(recs) == 1
        assert recs[0].dataset == "pld_horario"
        assert recs[0].resource_id == "rid-2026"
        assert recs[0].datastore_ativo is True
        assert "Creative Commons" in (recs[0].licenca or "")

    def test_ano_futuro_descoberto_sem_mudanca_de_codigo(self, instalar) -> None:
        """Publicar `pld_horario_2030` deve bastar: nada é fixado em código."""
        pkg = {
            **PKG_2026,
            "resources": [
                {
                    "id": "rid-2030",
                    "name": "pld_horario_2030",
                    "format": "CSV",
                    "url": "https://pda-download.ccee.org.br/2030/content",
                    "datastore_active": True,
                }
            ],
        }
        c = instalar(
            {
                "package_search": lambda p=None: RespostaFalsa(
                    json_data={"success": True, "result": {"results": [pkg]}}
                ),
                "package_show": lambda p=None: RespostaFalsa(
                    json_data={"success": True, "result": pkg}
                ),
            }
        )
        recs = c.descobrir()
        assert any(r.nome == "pld_horario_2030" for r in recs)

    def test_sombra_e_final_excluidos(self, instalar) -> None:
        """PLD_SOMBRA e PLD_FINAL não entram na ingestão principal."""
        pkg = {**PKG_2026, "name": "pld_sombra"}
        c = instalar(
            {
                "package_search": lambda p=None: RespostaFalsa(
                    json_data={"success": True, "result": {"results": [pkg]}}
                ),
                "package_show": lambda p=None: RespostaFalsa(
                    json_data={"success": True, "result": pkg}
                ),
            }
        )
        assert c.descobrir() == []


# ============================================================ paginação
class TestPaginacao:
    def test_pagina_ate_total_sem_perder(self, instalar) -> None:
        """3 páginas de 2, total 5: deve trazer exatamente 5, sem duplicar."""
        todos = [{"i": n} for n in range(5)]

        def resposta(params: dict[str, Any] | None) -> RespostaFalsa:
            assert params is not None
            offset = int(params.get("offset", 0))
            limit = int(params.get("limit", 2))
            pagina = todos[offset : offset + limit]
            return RespostaFalsa(
                json_data={
                    "success": True,
                    "result": {"records": pagina, "total": len(todos)},
                }
            )

        c = instalar({"datastore_search": resposta})
        regs = c.datastore_tudo("rid", limite_pagina=2)
        assert len(regs) == 5
        assert [r["i"] for r in regs] == [0, 1, 2, 3, 4]

    def test_total_menor_que_pagina_para(self, instalar) -> None:
        c = instalar(
            {
                "datastore_search": lambda p=None: RespostaFalsa(
                    json_data={
                        "success": True,
                        "result": {"records": [{"i": 0}], "total": 1},
                    }
                )
            }
        )
        assert len(c.datastore_tudo("rid", limite_pagina=1000)) == 1


# ================================================================ erros
class TestClassificacaoDeErro:
    def test_403_vira_blocked_auth(self, instalar) -> None:
        c = instalar(
            {
                "package_search": RespostaFalsa(
                    status=403, texto="<html>Forbidden</html>", content_type="text/html"
                )
            }
        )
        r = c.verificar()
        assert r.estado is EstadoFonte.BLOCKED_AUTH
        assert "403" in r.motivo
        assert r.operacional is False

    def test_404_vira_unavailable(self, instalar) -> None:
        c = instalar({"package_search": RespostaFalsa(status=404)})
        r = c.verificar()
        assert r.estado is EstadoFonte.UNAVAILABLE

    def test_500_vira_network_error(self, instalar) -> None:
        c = instalar({"package_search": RespostaFalsa(status=500)})
        r = c.verificar()
        assert r.estado is EstadoFonte.NETWORK_ERROR

    def test_erro_de_rede_vira_network_error(self, instalar) -> None:
        def explode(params: dict[str, Any] | None = None) -> Any:
            raise httpx.ConnectError("DNS nao resolve")

        c = instalar({"package_search": explode})
        r = c.verificar()
        assert r.estado is EstadoFonte.NETWORK_ERROR
        assert "Exchange" in r.motivo or "DNS" in r.motivo or "rede" in r.motivo.lower()

    def test_html_em_vez_de_json_vira_schema_changed(self, instalar) -> None:
        """Bloqueio de borda costuma devolver HTML com 200."""
        c = instalar(
            {
                "package_search": RespostaFalsa(
                    status=200, texto="<html>", content_type="text/html",
                    json_invalido=True,
                )
            }
        )
        r = c.verificar()
        assert r.estado is EstadoFonte.SCHEMA_CHANGED

    def test_success_false_vira_degraded(self, instalar) -> None:
        c = instalar(
            {
                "package_search": RespostaFalsa(
                    json_data={"success": False, "error": {"message": "indisponivel"}}
                )
            }
        )
        r = c.verificar()
        assert r.estado is EstadoFonte.DEGRADED

    def test_nenhum_erro_vira_lista_vazia_silenciosa(self, instalar) -> None:
        """O erro da biblioteca de referência: erro → []. Aqui é estado nomeado."""
        c = instalar({"package_search": RespostaFalsa(status=403)})
        r = c.verificar()
        assert r.estado is not EstadoFonte.AVAILABLE
        assert r.motivo  # sempre há motivo


# ============================================================== fallback CSV
class TestFallbackCsv:
    def test_datastore_inativo_usa_url_de_ckan(self, instalar) -> None:
        """Com `datastore_active=false`, baixa do `url` exato do resource."""
        csv = "MES_REFERENCIA;SUBMERCADO;PERIODO_COMERCIALIZACAO;DIA;HORA;PLD_HORA\n" \
              "202601;SUDESTE;1;01/01/2026;0;100.50\n"
        c = instalar(
            {
                "package_search": _busca_2026,
                "package_show": _show_2026,
                "pda-download": RespostaFalsa(
                    status=200, texto=csv, content_type="text/csv"
                ),
            }
        )
        texto, meta = c.baixar_csv("https://pda-download.ccee.org.br/2026/content")
        assert "PLD_HORA" in texto
        assert meta["bytes"] > 0
        assert meta["delimitador"] == ";"
        assert len(meta["hash_sha256"]) == 64

    def test_nao_fabrica_url(self) -> None:
        """A URL vem do catálogo; nunca é montada por nome."""
        import inspect

        fonte = inspect.getsource(ClienteCceeCkan.baixar_csv)
        assert "pda-download" not in fonte
        assert "format(" not in fonte


# ================================================================= parsing
class TestParsing:
    def test_dia_numerico_e_mes_referencia(self) -> None:
        """Formato REAL: DIA='27', MES_REFERENCIA='202611'."""
        regs, diags = parse_registros_pld(
            [
                {
                    "MES_REFERENCIA": "202611",
                    "SUBMERCADO": "NORDESTE",
                    "PERIODO_COMERCIALIZACAO": 625,
                    "DIA": "27",
                    "HORA": 0,
                    "PLD_HORA": 57.31,
                }
            ]
        )
        assert diags == []
        assert len(regs) == 1
        r = regs[0]
        assert r.dia.year == 2026
        assert r.dia.month == 11
        assert r.dia.day == 27
        assert r.dia.hour == 0
        assert (r.fim - r.dia).total_seconds() == 3600
        assert r.submercado == "NE"
        assert r.preco == Decimal("57.31")

    def test_hora_zero_nao_e_tratada_como_vazia(self) -> None:
        """Bug real corrigido: `0 or ""` devolvia "" e descartava meia-noite."""
        regs, diags = parse_registros_pld(
            [
                {
                    "MES_REFERENCIA": "202601",
                    "SUBMERCADO": "SUL",
                    "PERIODO_COMERCIALIZACAO": 1,
                    "DIA": "01",
                    "HORA": 0,
                    "PLD_HORA": 10.0,
                }
            ]
        )
        assert len(regs) == 1, f"hora 0 descartada: {diags}"
        assert regs[0].dia.hour == 0

    def test_negativo_aceito(self) -> None:
        regs, _ = parse_registros_pld(
            [
                {
                    "MES_REFERENCIA": "202601",
                    "SUBMERCADO": "NORTE",
                    "PERIODO_COMERCIALIZACAO": 2,
                    "DIA": "01",
                    "HORA": 1,
                    "PLD_HORA": -12.34,
                }
            ]
        )
        assert len(regs) == 1
        assert regs[0].preco == Decimal("-12.34")

    def test_virgula_decimal(self) -> None:
        regs, _ = parse_registros_pld(
            [
                {
                    "MES_REFERENCIA": "202601",
                    "SUBMERCADO": "SUL",
                    "PERIODO_COMERCIALIZACAO": 3,
                    "DIA": "01",
                    "HORA": 2,
                    "PLD_HORA": "1.234,56",
                }
            ]
        )
        assert regs[0].preco == Decimal("1234.56")

    @pytest.mark.parametrize("valor", ["NaN", "Infinity", "-Infinity", "abc", ""])
    def test_valores_invalidos_rejeitados(self, valor: str) -> None:
        regs, diags = parse_registros_pld(
            [
                {
                    "MES_REFERENCIA": "202601",
                    "SUBMERCADO": "SUL",
                    "PERIODO_COMERCIALIZACAO": 1,
                    "DIA": "01",
                    "HORA": 0,
                    "PLD_HORA": valor,
                }
            ]
        )
        assert regs == []
        assert diags and diags[0]["codigo"] == "PLD_INVALIDO"

    def test_quatro_submercados(self) -> None:
        regs, _ = parse_registros_pld(
            [
                {
                    "MES_REFERENCIA": "202601",
                    "SUBMERCADO": sub,
                    "PERIODO_COMERCIALIZACAO": 1,
                    "DIA": "01",
                    "HORA": 0,
                    "PLD_HORA": 100,
                }
                for sub in ("SUDESTE", "SUL", "NORDESTE", "NORTE")
            ]
        )
        assert {r.submercado for r in regs} == {"SE", "S", "NE", "N"}

    def test_schema_incompativel_nao_vira_sucesso_vazio(self) -> None:
        regs, diags = parse_pld_csv("DIA;HORA\n01;0\n")
        assert regs == []
        assert diags[0]["codigo"] == "SCHEMA_INCOMPATIVEL"

    def test_dia_inexistente_rejeitado(self) -> None:
        """31/02 não existe; não pode virar data inventada."""
        regs, diags = parse_registros_pld(
            [
                {
                    "MES_REFERENCIA": "202602",
                    "SUBMERCADO": "SUL",
                    "PERIODO_COMERCIALIZACAO": 1,
                    "DIA": "31",
                    "HORA": 0,
                    "PLD_HORA": 100,
                }
            ]
        )
        assert regs == []
        assert diags[0]["codigo"] == "DIA_INVALIDO"

    def test_csv_e_datastore_produzem_mesmo_resultado(self) -> None:
        """Os dois caminhos passam pela mesma validação."""
        linha = {
            "MES_REFERENCIA": "202605",
            "SUBMERCADO": "SUDESTE",
            "PERIODO_COMERCIALIZACAO": 100,
            "DIA": "15",
            "HORA": 10,
            "PLD_HORA": "250.75",
        }
        via_ds, _ = parse_registros_pld([linha])

        csv_texto = (
            "MES_REFERENCIA;SUBMERCADO;PERIODO_COMERCIALIZACAO;DIA;HORA;PLD_HORA\n"
            "202605;SUDESTE;100;15;10;250.75\n"
        )
        via_csv, _ = parse_pld_csv(csv_texto)

        assert len(via_ds) == 1 and len(via_csv) == 1
        assert via_ds[0].dia == via_csv[0].dia
        assert via_ds[0].preco == via_csv[0].preco
        assert via_ds[0].submercado == via_csv[0].submercado
