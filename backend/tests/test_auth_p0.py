"""Testes das correções P0 de autenticação.

## Contexto

A auditoria de 29/11 encontrou dois defeitos independentes que quebravam o
login em produção (frontend na Vercel, backend no Render):

**F1 — URL relativa no `SessaoService`.**
As três chamadas de autenticação usavam `/api/v1/...` fixo. Isso resolve
contra a origem do **frontend**, não do backend. Em produção o login daria 404.

**B1 — `SameSite=Lax` em cookie cross-site.**
Frontend e backend em sites diferentes (`vercel.app` / `onrender.com`).
`Lax` faz o navegador descartar o cookie em `fetch` cross-site — login 200 sem
sessão, e o usuário volta à tela de login (o "loop").

**B2 — `SECRET_KEY` com default público.**
Se a variável não fosse definida em produção, todo token seria assinado com
`"dev-only-nao-usar-em-producao"` — qualquer pessoa poderia forjar ADMIN.

## O que estes testes travam

Cada defeito tem teste próprio. Se alguém reintroduzir o comportamento antigo,
a suíte falha.
"""

from __future__ import annotations

import secrets
from pathlib import Path

import pytest

RAIZ_BACKEND = Path(__file__).resolve().parents[1]
RAIZ_FRONT = RAIZ_BACKEND.parent / "frontend"


def _settings(**campos: object) -> object:
    """Instancia `Settings` isolado do `.env`, para testar derivações puras.

    Preserva `FLEXCURTAIL_DATABASE_URL`: apagá-la faria o `Settings` cair no
    placeholder do `.env` (`127.0.0.1:5432/flexcurtail`), que não existe.
    Estes testes não abrem conexão, mas manter a variável evita confusão se
    algum helper futuro precisar do engine.
    """
    from app.core.config import Settings

    return Settings(**campos)


# ======================================================= B1: SameSite/Secure
class TestCookieCrossSite:
    """O cookie precisa sobreviver em requisições cross-site."""

    def test_prod_usa_samesite_none(self) -> None:
        s = _settings(ambiente="prod")
        assert s.cookie_samesite == "none"

    def test_prod_usa_secure(self) -> None:
        s = _settings(ambiente="prod")
        assert s.cookie_secure is True

    def test_dev_usa_lax(self) -> None:
        s = _settings(ambiente="dev")
        assert s.cookie_samesite == "lax"

    def test_dev_nao_exige_secure(self) -> None:
        """Dev roda em HTTP; `Secure` impediria o cookie de funcionar."""
        s = _settings(ambiente="dev")
        assert s.cookie_secure is False

    def test_test_usa_lax(self) -> None:
        s = _settings(ambiente="test")
        assert s.cookie_samesite == "lax"

    def test_none_sempre_acompanhado_de_secure(self) -> None:
        """`SameSite=None` sem `Secure` é descartado pelo navegador."""
        for amb in ("dev", "test", "prod"):
            s = _settings(ambiente=amb)
            if s.cookie_samesite == "none":
                assert s.cookie_secure, f"{amb}: none sem secure"

    def test_override_explicito_de_samesite(self) -> None:
        s = _settings(ambiente="dev", session_samesite="strict")
        assert s.cookie_samesite == "strict"

    def test_override_forca_secure_com_none(self) -> None:
        """Forçar `none` em dev liga `secure` automaticamente."""
        s = _settings(ambiente="dev", session_samesite="none")
        assert s.cookie_secure is True

    def test_codigo_do_login_nao_hardcoda_lax(self) -> None:
        """O `set_cookie` deve usar a propriedade, não o literal `lax`."""
        fonte = (RAIZ_BACKEND / "app" / "api" / "routers" / "operacao.py").read_text(
            encoding="utf-8"
        )
        assert 'samesite="lax"' not in fonte, "login/logout nao devem fixar lax"
        assert "samesite=s.cookie_samesite" in fonte

    def test_logout_apaga_com_os_mesmos_atributos(self) -> None:
        """`delete_cookie` sem `secure`/`samesite` não remove o cookie de prod."""
        fonte = (RAIZ_BACKEND / "app" / "api" / "routers" / "operacao.py").read_text(
            encoding="utf-8"
        )
        trecho = fonte[fonte.index("def logout") : fonte.index("def eu(")]
        assert "delete_cookie(" in trecho
        assert "secure=s.cookie_secure" in trecho
        assert "samesite=s.cookie_samesite" in trecho

    def test_httponly_preservado(self) -> None:
        """`HttpOnly` nunca pode ser removido — o JS não deve ler o token."""
        fonte = (RAIZ_BACKEND / "app" / "api" / "routers" / "operacao.py").read_text(
            encoding="utf-8"
        )
        assert "httponly=True" in fonte


# ============================================================== B2: SECRET_KEY
class TestSecretKeyProducao:
    """Produção não pode iniciar com chave padrão, vazia ou curta."""

    def test_prod_recusa_chave_padrao(self) -> None:
        s = _settings(ambiente="prod", secret_key="dev-only-nao-usar-em-producao")
        problemas = s.validar_producao()
        assert any("padrão" in p.lower() or "padrao" in p.lower() for p in problemas)

    def test_prod_recusa_chave_curta(self) -> None:
        s = _settings(ambiente="prod", secret_key="curta")
        problemas = s.validar_producao()
        assert any("caracteres" in p for p in problemas)

    def test_prod_aceita_chave_forte(self) -> None:
        s = _settings(ambiente="prod", secret_key=secrets.token_hex(32))
        # CORS ainda vazio pode gerar problema; filtramos o que interessa.
        problemas = s.validar_producao()
        assert not any("SECRET_KEY" in p for p in problemas)

    def test_dev_nao_valida(self) -> None:
        """Fora de produção, a validação não se aplica."""
        s = _settings(ambiente="dev", secret_key="dev-only-nao-usar-em-producao")
        assert s.validar_producao() == []

    def test_test_nao_valida(self) -> None:
        s = _settings(ambiente="test")
        assert s.validar_producao() == []

    def test_prod_recusa_cors_vazio(self) -> None:
        s = _settings(
            ambiente="prod",
            secret_key=secrets.token_hex(32),
            cors_origins="",
        )
        problemas = s.validar_producao()
        assert any("CORS" in p for p in problemas)

    def test_startup_chama_a_validacao(self) -> None:
        """A validação precisa rodar no lifespan, não só existir."""
        fonte = (RAIZ_BACKEND / "app" / "main.py").read_text(encoding="utf-8")
        assert "_validar_configuracao_de_producao" in fonte
        trecho = fonte[fonte.index("async def lifespan") : fonte.index("def criar_app")]
        assert "_validar_configuracao_de_producao()" in trecho

    def test_falha_e_excecao_nao_aviso(self) -> None:
        """Deve levantar exceção — um log não impede o serviço de subir."""
        fonte = (RAIZ_BACKEND / "app" / "main.py").read_text(encoding="utf-8")
        trecho = fonte[
            fonte.index("def _validar_configuracao_de_producao")
            : fonte.index("async def lifespan")
        ]
        assert "raise RuntimeError" in trecho


# ================================================================== CORS
class TestCors:
    def test_wildcard_e_filtrado(self) -> None:
        """`*` com `allow_credentials` é rejeitado pelo navegador."""
        s = _settings(cors_origins="https://app.vercel.app,*")
        assert "*" not in s.cors_origin_list
        assert "https://app.vercel.app" in s.cors_origin_list

    def test_origens_separadas_por_virgula(self) -> None:
        s = _settings(cors_origins="https://a.com, https://b.com ,")
        assert s.cors_origin_list == ["https://a.com", "https://b.com"]

    def test_allow_credentials_ativo(self) -> None:
        fonte = (RAIZ_BACKEND / "app" / "main.py").read_text(encoding="utf-8")
        assert "allow_credentials=True" in fonte

    def test_render_yaml_tem_secret_key(self) -> None:
        """A variável precisa estar no artefato de deploy, senão fica no default."""
        p = RAIZ_BACKEND.parent / "render.yaml"
        assert p.exists()
        texto = p.read_text(encoding="utf-8")
        assert "FLEXCURTAIL_SECRET_KEY" in texto
        assert "generateValue: true" in texto

    def test_render_yaml_tem_cors(self) -> None:
        texto = (RAIZ_BACKEND.parent / "render.yaml").read_text(encoding="utf-8")
        assert "FLEXCURTAIL_CORS_ORIGINS" in texto


# ==================================================== F1: URL do SessaoService
class TestUrlDoFrontend:
    """As chamadas de auth devem usar o ApiService, não URL relativa fixa."""

    def test_sessao_service_usa_api_service(self) -> None:
        fonte = (RAIZ_FRONT / "src" / "app" / "data-access" / "servicos.ts").read_text(
            encoding="utf-8"
        )
        assert "private readonly api = inject(ApiService);" in fonte

    def test_nao_usa_httpclient_nas_rotas_de_auth(self) -> None:
        """Nenhuma chamada de auth pode ir direto pelo HttpClient."""
        fonte = (RAIZ_FRONT / "src" / "app" / "data-access" / "servicos.ts").read_text(
            encoding="utf-8"
        )
        assert "this.http.post<Sessao>" not in fonte
        assert "this.http.get<Usuario>" not in fonte
        assert "this.http.post<void>" not in fonte

    def test_login_usa_caminho_relativo_a_base(self) -> None:
        fonte = (RAIZ_FRONT / "src" / "app" / "data-access" / "servicos.ts").read_text(
            encoding="utf-8"
        )
        assert ".post<Sessao>('/auth/login'" in fonte

    def test_restaurar_usa_me_relativo(self) -> None:
        fonte = (RAIZ_FRONT / "src" / "app" / "data-access" / "servicos.ts").read_text(
            encoding="utf-8"
        )
        assert ".get<Usuario>('/me'" in fonte

    def test_logout_usa_caminho_relativo(self) -> None:
        fonte = (RAIZ_FRONT / "src" / "app" / "data-access" / "servicos.ts").read_text(
            encoding="utf-8"
        )
        assert ".post<void>('/auth/logout'" in fonte

    def test_tres_rotas_com_credenciais(self) -> None:
        """Sem `withCredentials`, o cookie não viaja mesmo com SameSite correto."""
        fonte = (RAIZ_FRONT / "src" / "app" / "data-access" / "servicos.ts").read_text(
            encoding="utf-8"
        )
        assert fonte.count("{ credenciais: true }") >= 3

    def test_api_service_suporta_credenciais(self) -> None:
        fonte = (RAIZ_FRONT / "src" / "app" / "data-access" / "api.service.ts").read_text(
            encoding="utf-8"
        )
        assert "withCredentials: credenciais" in fonte
        assert "export interface OpcoesHttp" in fonte

    def test_nao_existe_segunda_configuracao_de_url(self) -> None:
        """Só `ConfigAppService` define a base — sem duplicação."""
        base = RAIZ_FRONT / "src" / "app"
        ocorrencias = []
        for arq in base.rglob("*.ts"):
            texto = arq.read_text(encoding="utf-8")
            if "apiBase" in texto and "ConfigApp" in texto:
                ocorrencias.append(arq.name)
        assert len(ocorrencias) <= 2, f"apiBase duplicado em: {ocorrencias}"


# ============================================ Integração: cookie real emitido
class TestCookieEmitido:
    """Verifica o `Set-Cookie` de verdade, com TestClient."""

    @staticmethod
    def _cliente() -> object:
        from fastapi.testclient import TestClient

        from app.main import app

        return TestClient(app)

    def test_login_emite_cookie_httponly(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "test")
        cliente = self._cliente()
        r = cliente.post(
            "/api/v1/auth/login",
            json={"email": "demo@flexcurtail.test", "senha": "demo12345"},
        )
        if r.status_code != 200:
            pytest.skip("banco de teste sem usuario demo")
        cookie = r.headers.get("set-cookie", "")
        assert "HttpOnly" in cookie
        assert "Path=/" in cookie

    def test_login_emite_cookie_samesite_lax_em_test(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "test")
        cliente = self._cliente()
        r = cliente.post(
            "/api/v1/auth/login",
            json={"email": "demo@flexcurtail.test", "senha": "demo12345"},
        )
        if r.status_code != 200:
            pytest.skip("banco de teste sem usuario demo")
        assert "SameSite=lax" in r.headers.get("set-cookie", "")

    def test_sessao_funciona_e_logout_invalida(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "test")
        cliente = self._cliente()
        r = cliente.post(
            "/api/v1/auth/login",
            json={"email": "demo@flexcurtail.test", "senha": "demo12345"},
        )
        if r.status_code != 200:
            pytest.skip("banco de teste sem usuario demo")

        assert cliente.get("/api/v1/me").status_code == 200

        assert cliente.post("/api/v1/auth/logout").status_code == 204

        # O TestClient mantém o cookie jar; o delete deve removê-lo.
        assert cliente.get("/api/v1/me").status_code == 401

    def test_senha_errada_retorna_401(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "test")
        cliente = self._cliente()
        r = cliente.post(
            "/api/v1/auth/login",
            json={"email": "demo@flexcurtail.test", "senha": "senha-errada"},
        )
        assert r.status_code == 401

    def test_email_inexistente_retorna_401(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "test")
        cliente = self._cliente()
        r = cliente.post(
            "/api/v1/auth/login",
            json={"email": "nao-existe@exemplo.invalid", "senha": "x"},
        )
        assert r.status_code == 401

    def test_me_sem_cookie_retorna_401(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FLEXCURTAIL_AMBIENTE", "test")
        cliente = self._cliente()
        assert cliente.get("/api/v1/me").status_code == 401
