"""Testes de configuração do Gemini Analyst e do MCP do ONS.

Nenhum teste faz chamada real:
  - Gemini: só `Settings` e o adaptador com transporte injetado.
  - MCP: só resolução de endpoint (o `httpx.Client` não conecta na criação).

Cobre os 10 pontos exigidos pela tarefa de configuração controlada.
"""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.infrastructure.ons_mcp import ENDPOINT_PADRAO, ClienteOnsMcp

CHAVE_FICTICIA = "chave-ficticia-de-teste-nao-e-real-000"


def _settings(**kwargs) -> Settings:
    """Settings isolado do `.env` e do ambiente do processo.

    `_env_file=None` ignora o `.env`; os `monkeypatch.delenv` dos testes
    garantem que variáveis do shell não vazem para a asserção.
    """
    return Settings(_env_file=None, **kwargs)


@pytest.fixture(autouse=True)
def limpar_ambiente(monkeypatch):
    """Remove as variáveis que os testes manipulam.

    Sem isso, um `FLEXCURTAIL_GEMINI_API_KEY` exportado no shell faria o teste
    de "sem chave" falhar sem que o código estivesse errado.
    """
    for nome in (
        "FLEXCURTAIL_GEMINI_API_KEY",
        "FLEXCURTAIL_GEMINI_MODELO",
        "FLEXCURTAIL_GEMINI_MAX_TENTATIVAS",
        "FLEXCURTAIL_GEMINI_TIMEOUT_S",
        "FLEXCURTAIL_ONS_MCP_URL",
        "FLEXCURTAIL_RESEND_API_KEY",
    ):
        monkeypatch.delenv(nome, raising=False)
    yield


# ============================================================ 1. API KEY
class TestApiKey:
    def test_variavel_e_reconhecida(self, monkeypatch) -> None:
        """`FLEXCURTAIL_GEMINI_API_KEY` chega ao campo `gemini_api_key`."""
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_API_KEY", CHAVE_FICTICIA)
        s = _settings()
        assert isinstance(s.gemini_api_key, SecretStr)
        assert s.gemini_configurado is True

    def test_ausente_nao_configura(self) -> None:
        s = _settings()
        assert s.gemini_api_key is None
        assert s.gemini_configurado is False

    def test_vazia_nao_configura(self, monkeypatch) -> None:
        """`.env` com `FLEXCURTAIL_GEMINI_API_KEY=` vira SecretStr(''), que
        NÃO é None. O helper `_tem_segredo` exige conteúdo."""
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_API_KEY", "")
        s = _settings()
        assert s.gemini_configurado is False

    def test_so_espacos_nao_configura(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_API_KEY", "   ")
        s = _settings()
        assert s.gemini_configurado is False

    def test_valor_nunca_aparece_no_repr(self, monkeypatch) -> None:
        """`SecretStr` mascara o valor em repr/serialização."""
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_API_KEY", CHAVE_FICTICIA)
        s = _settings()
        assert CHAVE_FICTICIA not in repr(s)
        assert CHAVE_FICTICIA not in str(s)
        assert CHAVE_FICTICIA not in s.model_dump_json()
        assert CHAVE_FICTICIA not in repr(s.gemini_api_key)

    def test_valor_acessivel_so_por_get_secret_value(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_API_KEY", CHAVE_FICTICIA)
        s = _settings()
        assert s.gemini_api_key is not None
        assert s.gemini_api_key.get_secret_value() == CHAVE_FICTICIA


# ============================================================== 2. MODELO
class TestModelo:
    def test_padrao_e_gemini_2_5_flash(self) -> None:
        assert _settings().gemini_modelo == "gemini-2.5-flash"

    def test_pode_ser_trocado_por_ambiente(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_MODELO", "outro-modelo")
        assert _settings().gemini_modelo == "outro-modelo"

    def test_nao_ha_fallback_de_modelo(self) -> None:
        """O código não tem lista de modelos alternativos."""
        import inspect

        from app.infrastructure import gemini as mod

        fonte = inspect.getsource(mod)
        assert "gemini-2.5-pro" not in fonte
        assert "gemini-1.5" not in fonte
        assert "gemini-pro" not in fonte


# ========================================================= 3. TENTATIVAS
class TestTentativas:
    def test_pode_ser_configurado_como_1(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_MAX_TENTATIVAS", "1")
        assert _settings().gemini_max_tentativas == 1

    def test_uma_tentativa_significa_uma_chamada(self) -> None:
        """Com `max_tentativas=1`, o adaptador faz exatamente 1 POST."""
        from app.infrastructure.gemini import GeminiCliente

        class Transporte:
            def __init__(self) -> None:
                self.chamadas = 0

            def post(self, *a, **k):
                self.chamadas += 1
                raise ConnectionError("falha simulada")

        t = Transporte()
        c = GeminiCliente(
            api_key=CHAVE_FICTICIA,
            base_url="https://example.invalid",
            _transporte=t,
            _estado_circuito={},
            max_tentativas=1,
        )
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.estado == "FALHA_REDE"
        assert t.chamadas == 1, "com 1 tentativa nao pode haver retry"

    def test_circuito_abre_apos_falhas(self) -> None:
        from app.infrastructure.gemini import GeminiCliente

        class Transporte:
            def post(self, *a, **k):
                raise ConnectionError("falha")

        estado: dict = {}
        c = GeminiCliente(
            api_key=CHAVE_FICTICIA,
            base_url="https://example.invalid",
            _transporte=Transporte(),
            _estado_circuito=estado,
            max_tentativas=1,
        )
        for _ in range(6):
            c.gerar(prompt_sistema="s", prompt_usuario="u")
        # Depois de várias falhas, o circuito impede novas tentativas.
        assert estado.get("aberto_em") is not None


# =============================================================== 4. MCP
class TestMcpUrl:
    def test_campo_existe_em_settings(self) -> None:
        """DEFEITO CORRIGIDO: o campo não existia e o `.env.example` já o
        declarava. O `getattr` em `ons_mcp.py` mascarava o problema."""
        assert "ons_mcp_url" in Settings.model_fields

    def test_padrao_e_string_vazia(self) -> None:
        assert _settings().ons_mcp_url == ""

    def test_endpoint_padrao_quando_vazio(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_ONS_MCP_URL", "")
        from app.core.config import get_settings

        get_settings.cache_clear()
        cliente = ClienteOnsMcp()
        try:
            assert cliente.endpoint == ENDPOINT_PADRAO
        finally:
            cliente.fechar()
            get_settings.cache_clear()

    def test_endpoint_customizado_quando_preenchido(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_ONS_MCP_URL", "https://espelho.invalid/mcp/")
        from app.core.config import get_settings

        get_settings.cache_clear()
        cliente = ClienteOnsMcp()
        try:
            assert cliente.endpoint == "https://espelho.invalid/mcp/"
        finally:
            cliente.fechar()
            get_settings.cache_clear()

    def test_endpoint_explicito_tem_precedencia(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_ONS_MCP_URL", "https://espelho.invalid/mcp/")
        from app.core.config import get_settings

        get_settings.cache_clear()
        cliente = ClienteOnsMcp(endpoint="https://explicito.invalid/x")
        try:
            assert cliente.endpoint == "https://explicito.invalid/x/"
        finally:
            cliente.fechar()
            get_settings.cache_clear()

    def test_endpoint_com_barra_final_e_normalizado(self) -> None:
        from app.core.config import get_settings

        get_settings.cache_clear()
        c = ClienteOnsMcp(endpoint="https://exemplo.invalid/mcp")
        try:
            assert c.endpoint.endswith("/")
            assert not c.endpoint.endswith("//")
        finally:
            c.fechar()

    def test_sem_getattr_defensivo(self) -> None:
        """O código não deve mais contornar a ausência do campo."""
        import inspect

        from app.infrastructure import ons_mcp

        fonte = inspect.getsource(ons_mcp)
        assert 'getattr(s, "ons_mcp_url"' not in fonte
        assert "getattr(settings, \"ons_mcp_url\"" not in fonte


# ============================================================ 5. RESEND
class TestResend:
    def test_resend_e_opcional(self) -> None:
        s = _settings()
        assert s.resend_configurado is False

    def test_resend_vazio_nao_configura(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_RESEND_API_KEY", "")
        assert _settings().resend_configurado is False

    def test_resend_e_campo_distinto_de_gemini(self, monkeypatch) -> None:
        """Chave Gemini não configura Resend, e vice-versa."""
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_API_KEY", CHAVE_FICTICIA)
        s = _settings()
        assert s.gemini_configurado is True
        assert s.resend_configurado is False

    def test_produto_nao_depende_de_resend(self) -> None:
        """O motor de reconciliação não importa a integração de e-mail."""
        import inspect

        from app.application import reconciliacao

        fonte = inspect.getsource(reconciliacao).lower()
        assert "resend" not in fonte


# ================================================= 6. SEM VAZAMENTO
class TestSemVazamento:
    def test_settings_nao_serializa_segredos(self, monkeypatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_GEMINI_API_KEY", CHAVE_FICTICIA)
        monkeypatch.setenv("FLEXCURTAIL_RESEND_API_KEY", CHAVE_FICTICIA)
        s = _settings()
        dump = s.model_dump_json()
        assert CHAVE_FICTICIA not in dump
        assert "**********" in dump or "SecretStr" in dump or "**" in dump

    def test_adaptador_nao_vaza_chave_em_erro(self) -> None:
        from app.infrastructure.gemini import GeminiCliente

        class Transporte:
            def post(self, *a, **k):
                raise ConnectionError(f"falha com {CHAVE_FICTICIA}")

        c = GeminiCliente(
            api_key=CHAVE_FICTICIA,
            base_url="https://example.invalid",
            _transporte=Transporte(),
            _estado_circuito={},
            max_tentativas=1,
        )
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert CHAVE_FICTICIA not in r.detalhe
        assert "***" in r.detalhe

    def test_chave_vai_no_header_nao_na_url(self) -> None:
        from app.infrastructure.gemini import GeminiCliente

        class Transporte:
            def __init__(self) -> None:
                self.url = ""
                self.headers: dict = {}

            def post(self, url, **kw):
                self.url = url
                self.headers = kw.get("headers", {})
                raise ConnectionError("para o teste")

        t = Transporte()
        c = GeminiCliente(
            api_key=CHAVE_FICTICIA,
            base_url="https://example.invalid",
            _transporte=t,
            _estado_circuito={},
            max_tentativas=1,
        )
        c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert CHAVE_FICTICIA not in t.url
        assert t.headers.get("x-goog-api-key") == CHAVE_FICTICIA

    def test_env_example_nao_contem_segredo(self) -> None:
        """O `.env.example` tem as variáveis vazias — nunca valores reais."""
        from pathlib import Path

        exemplo = Path(__file__).resolve().parents[1] / ".env.example"
        if not exemplo.exists():
            pytest.skip(".env.example ausente")

        texto = exemplo.read_text(encoding="utf-8")
        for linha in texto.splitlines():
            if not linha.startswith("FLEXCURTAIL_GEMINI_API_KEY="):
                continue
            valor = linha.split("=", 1)[1].strip()
            assert valor == "", "a chave de exemplo deve estar vazia"

    def test_env_example_documenta_variaveis_exigidas(self) -> None:
        from pathlib import Path

        exemplo = Path(__file__).resolve().parents[1] / ".env.example"
        if not exemplo.exists():
            pytest.skip(".env.example ausente")

        texto = exemplo.read_text(encoding="utf-8")
        for var in (
            "FLEXCURTAIL_GEMINI_API_KEY",
            "FLEXCURTAIL_GEMINI_MODELO",
            "FLEXCURTAIL_GEMINI_MAX_TENTATIVAS",
            "FLEXCURTAIL_ONS_MCP_URL",
            "FLEXCURTAIL_RESEND_API_KEY",
        ):
            assert var in texto, f"{var} nao documentada no .env.example"


# ==================================== 7. INDEPENDENCIA DO MOTOR
class TestIndependencia:
    def test_reconciliacao_nao_importa_gemini(self) -> None:
        import inspect

        from app.application import reconciliacao

        assert "gemini" not in inspect.getsource(reconciliacao).lower()

    def test_gemini_sem_chave_nao_faz_chamada(self) -> None:
        from app.infrastructure.gemini import GeminiCliente

        class Transporte:
            def __init__(self) -> None:
                self.chamadas = 0

            def post(self, *a, **k):
                self.chamadas += 1
                raise AssertionError("nao deveria chamar")

        t = Transporte()
        c = GeminiCliente(
            api_key="",
            base_url="https://example.invalid",
            _transporte=t,
            _estado_circuito={},
        )
        r = c.gerar(prompt_sistema="s", prompt_usuario="u")
        assert r.estado == "NAO_CONFIGURADO"
        assert t.chamadas == 0
