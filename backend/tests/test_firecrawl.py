"""Testes do adaptador Firecrawl — mocks, sem rede.

Cobrem: quarentena obrigatória, validação de URL, erros distintos,
limite de tamanho, proveniência e a garantia de que conteúdo externo
**nunca** é tratado como dado oficial.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.infrastructure import firecrawl as mod
from app.infrastructure.firecrawl import (
    ORIGEM_CONTEUDO_EXTERNO,
    EstadoColeta,
    FirecrawlCliente,
    ResultadoColetaPublica,
    url_publica_valida,
)

CHAVE_FALSA = "fc-teste-NAO-E-CHAVE-REAL-000000000000"

CONTEUDO_MD = "# Título\n\nConteúdo de exemplo sobre o setor elétrico."


class RespostaFalsa:
    def __init__(
        self,
        *,
        status: int = 200,
        corpo: Any = None,
        texto: str = "",
    ) -> None:
        self.status_code = status
        self._corpo = corpo if corpo is not None else {
            "success": True,
            "data": {"markdown": CONTEUDO_MD, "metadata": {"title": "Doc"}},
        }
        self.text = texto

    def json(self) -> Any:
        if self._corpo is None:
            raise ValueError("sem json")
        return self._corpo


class TransporteFalso:
    def __init__(self, respostas: list[Any]) -> None:
        self.respostas = respostas
        self.chamadas: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas.append({"url": url, **kwargs})
        if not self.respostas:
            return RespostaFalsa()
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class _SettingsSemChave:
    firecrawl_api_key = None


class TestQuarentena:
    """O ponto central: conteúdo externo NUNCA é confiável nem ingerível."""

    def test_conteudo_coletado_e_marcado_nao_confiavel(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)

        r = c.coletar("https://exemplo.com/doc")

        assert r.estado is EstadoColeta.COLETADO
        assert r.confiavel is False
        assert r.pode_ingerir is False
        assert r.origem == ORIGEM_CONTEUDO_EXTERNO

    def test_artefato_externo_declara_quarentena(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("https://exemplo.com/doc")

        meta = r.para_artefato_externo()
        assert meta["origem"] == ORIGEM_CONTEUDO_EXTERNO
        assert meta["confiavel"] is False
        assert meta["pode_ingerir"] is False
        assert meta["url"] == "https://exemplo.com/doc"
        assert len(meta["hash_sha256"]) == 64

    @pytest.mark.parametrize("estado", list(EstadoColeta))
    def test_nenhum_estado_permite_ingestao(self, estado: EstadoColeta) -> None:
        r = ResultadoColetaPublica(estado=estado, detalhe="x", url="u")
        assert r.confiavel is False
        assert r.pode_ingerir is False
        assert r.origem == ORIGEM_CONTEUDO_EXTERNO


class TestValidacaoDeUrl:
    @pytest.mark.parametrize(
        "url",
        [
            "https://exemplo.com/doc",
            "http://exemplo.com",
            "https://dados.ons.org.br/dataset",
        ],
    )
    def test_urls_publicas_aceitas(self, url: str) -> None:
        ok, _ = url_publica_valida(url)
        assert ok

    @pytest.mark.parametrize(
        "url",
        [
            "",
            "file:///etc/passwd",
            "ftp://exemplo.com",
            "javascript:alert(1)",
            "http://127.0.0.1/admin",
            "http://localhost/x",
            "http://0.0.0.0/x",
            "https://metadata.google.internal/x",
            "https://algo.local/x",
        ],
    )
    def test_urls_perigosas_rejeitadas(self, url: str) -> None:
        ok, motivo = url_publica_valida(url)
        assert not ok, f"{url} deveria ser rejeitada"
        assert motivo

    def test_url_interna_nao_chama_rede(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("http://127.0.0.1:8000/admin")
        assert r.estado is EstadoColeta.URL_INVALIDA
        assert not t.chamadas


class TestSemCredencial:
    def test_nao_configurado_nao_chama_rede(self, monkeypatch) -> None:
        monkeypatch.setattr(mod, "get_settings", lambda: _SettingsSemChave())
        c = FirecrawlCliente(api_key=None)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.NAO_CONFIGURADO
        assert r.configurada is False

    def test_mensagem_lembra_que_fontes_primarias_nao_dependem(self, monkeypatch) -> None:
        monkeypatch.setattr(mod, "get_settings", lambda: _SettingsSemChave())
        c = FirecrawlCliente(api_key=None)
        r = c.coletar("https://exemplo.com")
        assert "ONS" in r.detalhe or "primaria" in r.detalhe.lower()


class TestColeta:
    def test_coleta_bem_sucedida(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("https://exemplo.com/doc")

        assert r.estado is EstadoColeta.COLETADO
        assert r.conteudo == CONTEUDO_MD
        assert r.titulo == "Doc"
        assert r.http_status == 200
        assert r.bytes_conteudo > 0
        assert r.versao_api == "v2"

    def test_hash_do_conteudo_e_sha256(self) -> None:
        import hashlib

        t = TransporteFalso([RespostaFalsa()])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("https://exemplo.com/doc")
        esperado = hashlib.sha256(CONTEUDO_MD.encode()).hexdigest()
        assert r.hash_sha256 == esperado

    def test_usa_endpoint_v2(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        c.coletar("https://exemplo.com/doc")
        assert "/v2/scrape" in t.chamadas[0]["url"]

    def test_payload_minimo_documentado(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        c.coletar("https://exemplo.com/doc")
        corpo = t.chamadas[0]["json"]
        assert corpo["url"] == "https://exemplo.com/doc"
        assert "formats" in corpo
        assert "onlyMainContent" in corpo


class TestErros:
    def test_success_false_vira_falha_provedor(self) -> None:
        t = TransporteFalso([
            RespostaFalsa(corpo={"success": False, "error": "bloqueado"})
        ])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.FALHA_PROVEDOR
        assert "bloqueado" in r.detalhe

    def test_404_vira_falha_provedor(self) -> None:
        t = TransporteFalso([RespostaFalsa(status=404, texto="not found")])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.FALHA_PROVEDOR
        assert r.http_status == 404

    def test_429_vira_limite_excedido(self) -> None:
        t = TransporteFalso([RespostaFalsa(status=429), RespostaFalsa(status=429)])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=2)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.LIMITE_EXCEDIDO

    def test_erro_de_rede(self) -> None:
        import httpx

        t = TransporteFalso([httpx.ConnectError("dns"), httpx.ConnectError("dns")])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=2)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.FALHA_REDE

    def test_timeout(self) -> None:
        import httpx

        t = TransporteFalso([httpx.ReadTimeout("t"), httpx.ReadTimeout("t")])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=2)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.FALHA_REDE

    def test_resposta_sem_data(self) -> None:
        t = TransporteFalso([RespostaFalsa(corpo={"success": True})])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.RESPOSTA_INVALIDA

    def test_markdown_vazio_vira_resposta_invalida(self) -> None:
        t = TransporteFalso([
            RespostaFalsa(corpo={"success": True, "data": {"markdown": "  "}})
        ])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.RESPOSTA_INVALIDA

    def test_conteudo_grande_e_rejeitado(self, monkeypatch) -> None:
        monkeypatch.setattr(mod, "MAX_BYTES_CONTEUDO", 10)
        t = TransporteFalso([
            RespostaFalsa(corpo={"success": True, "data": {"markdown": "x" * 100}})
        ])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.CONTEUDO_GRANDE

    def test_5xx_retenta_e_depois_sucede(self) -> None:
        t = TransporteFalso([RespostaFalsa(status=503), RespostaFalsa()])
        c = FirecrawlCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=2)
        r = c.coletar("https://exemplo.com")
        assert r.estado is EstadoColeta.COLETADO


class TestNaoSubstituiFontes:
    """Garantias estruturais: o módulo não toca dado de domínio."""

    def test_modulo_nao_importa_schema_de_dominio(self) -> None:
        """Não importa ORM nem define tipo de preço.

        O docstring PODE mencionar CMO/PLD — ele explica que o módulo não os
        produz. O que importa é não haver import nem atribuição.
        """
        import inspect

        fonte = inspect.getsource(mod)
        for termo in (
            "from app.persistence.schema",
            "from app.persistence.repositories",
            "PriceObservation(",
            "tipo_preco =",
            "tipo_preco=",
        ):
            assert termo not in fonte, f"firecrawl.py nao deve conter {termo!r}"

    def test_modulo_nao_escreve_no_banco(self) -> None:
        import inspect

        fonte = inspect.getsource(mod)
        for termo in ("session.add", "session.execute", "session.commit", "INSERT INTO"):
            assert termo not in fonte, f"firecrawl.py nao deve escrever: {termo}"

    def test_nao_existe_funcao_de_ingestao(self) -> None:
        """Não há caminho de código que ingira conteúdo externo no domínio."""
        funcoes = [n for n in dir(mod) if not n.startswith("_")]
        for proibida in ("ingerir", "persistir", "gravar", "importar_dados"):
            assert not any(proibida in f.lower() for f in funcoes), (
                f"firecrawl.py nao deve expor funcao de {proibida}"
            )
