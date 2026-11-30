"""Testes das integrações externas.

O ponto central: **sem credencial, nada é enviado e nada é fingido**. Um teste
que verificasse apenas "não lançou exceção" aceitaria uma integração silenciosa
e falsa. Aqui verificamos o contrato de honestidade.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.infrastructure import integracoes


@pytest.fixture
def sem_credenciais(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ambiente sem RESEND_API_KEY e sem FIRECRAWL_API_KEY."""
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()

    def _settings() -> Settings:
        return Settings(
            resend_api_key=None,
            firecrawl_api_key=None,
        )

    monkeypatch.setattr(config_mod, "get_settings", _settings)
    monkeypatch.setattr(integracoes, "get_settings", _settings)


class TestResendSemCredencial:
    def test_nao_envia_e_declara_nao_configurada(
        self, sem_credenciais: None
    ) -> None:
        r = integracoes.enviar_alerta(
            destinatario="a@b.test", assunto="x", corpo_texto="y"
        )
        assert r.configurada is False
        assert r.enviada is False
        assert "ausente" in r.detalhe.lower()

    def test_nao_faz_chamada_de_rede(self, sem_credenciais: None) -> None:
        """Sem chave, nenhum cliente HTTP pode ser instanciado."""

        class _Proibido:
            def __init__(self, *a: object, **k: object) -> None:
                raise AssertionError("nao deveria abrir conexao sem credencial")

        original = integracoes.httpx.Client
        integracoes.httpx.Client = _Proibido  # type: ignore[assignment]
        try:
            r = integracoes.enviar_alerta(
                destinatario="a@b.test", assunto="x", corpo_texto="y"
            )
            assert r.enviada is False
        finally:
            integracoes.httpx.Client = original  # type: ignore[assignment]


class TestFirecrawlSemCredencial:
    def test_nao_coleta_e_declara_nao_configurada(
        self, sem_credenciais: None
    ) -> None:
        r = integracoes.coletar_pagina("https://exemplo.test/doc")
        assert r.configurada is False
        assert r.coletada is False
        assert r.conteudo == ""
        assert r.hash_sha256 == ""
        assert r.url == "https://exemplo.test/doc"

    def test_nao_faz_chamada_de_rede(self, sem_credenciais: None) -> None:
        class _Proibido:
            def __init__(self, *a: object, **k: object) -> None:
                raise AssertionError("nao deveria abrir conexao sem credencial")

        original = integracoes.httpx.Client
        integracoes.httpx.Client = _Proibido  # type: ignore[assignment]
        try:
            r = integracoes.coletar_pagina("https://exemplo.test/doc")
            assert r.coletada is False
        finally:
            integracoes.httpx.Client = original  # type: ignore[assignment]


class TestTemplatesAlerta:
    def test_alerta_ingestao_tem_contexto(self) -> None:
        assunto, corpo = integracoes.montar_alerta_falha_ingestao(
            dataset="restricao_coff_eolica_tm",
            url="https://exemplo.test/a.csv",
            erro="404",
            ingestion_id="ING-1",
        )
        assert "ingestao" in assunto.lower()
        assert "restricao_coff_eolica_tm" in corpo
        assert "ING-1" in corpo
        assert "404" in corpo
        # Nao promete nada que nao aconteceu.
        assert "prejuizo" not in corpo.lower()

    def test_alerta_processamento_tem_contexto(self) -> None:
        assunto, corpo = integracoes.montar_alerta_falha_processamento(
            execucao_id="REC-1", tipo="RECONCILIATION", erro="timeout"
        )
        assert "processamento" in assunto.lower()
        assert "REC-1" in corpo
        assert "timeout" in corpo

    def test_corpo_e_texto_simples(self) -> None:
        """Sem HTML: evita injecao e garante compatibilidade."""
        _, corpo = integracoes.montar_alerta_falha_ingestao(
            dataset="d", url="u", erro="e", ingestion_id="i"
        )
        assert "<script" not in corpo.lower()
        assert "<html" not in corpo.lower()


class TestConfiguradoComChave:
    def test_resend_configurado_quando_ha_chave(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from pydantic import SecretStr

        def _settings() -> Settings:
            return Settings(resend_api_key=SecretStr("re_teste_123"))

        monkeypatch.setattr(integracoes, "get_settings", _settings)
        s = _settings()
        assert s.resend_configurado is True

    def test_firecrawl_nao_configurado_sem_chave(self) -> None:
        s = Settings(firecrawl_api_key=None)
        assert s.firecrawl_configurado is False


class TestErroDeRede:
    def test_falha_de_rede_nao_vira_sucesso(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Uma excecao de rede nao pode ser reportada como envio bem-sucedido."""
        from pydantic import SecretStr

        monkeypatch.setattr(
            integracoes,
            "get_settings",
            lambda: Settings(resend_api_key=SecretStr("re_x")),
        )

        class _Falha:
            def __init__(self, *a: object, **k: object) -> None:
                pass

            def __enter__(self) -> _Falha:
                return self

            def __exit__(self, *a: object) -> None:
                return None

            def post(self, *a: object, **k: object) -> object:
                raise integracoes.httpx.RequestError("sem rede")

        monkeypatch.setattr(integracoes.httpx, "Client", _Falha)
        r = integracoes.enviar_alerta(
            destinatario="a@b.test", assunto="x", corpo_texto="y"
        )
        assert r.configurada is True
        assert r.enviada is False
        assert "rede" in r.detalhe.lower()
