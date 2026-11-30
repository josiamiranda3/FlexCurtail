"""Testes de segurança: autenticação, autorização, CORS, rate limit, exposição.

Complementa os testes de API já existentes com ataques concretos — não apenas
"a rota responde 401", mas "a rota não vaza dado sem sessão" e "não dá para
escalar papel pelo corpo da requisição".
"""

from __future__ import annotations

import os

import pytest

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida (teste de banco)"
    ),
]

EMAIL_VIEWER = "sec-viewer@flexcurtail.test"
SENHA = "sec-test-12345"
EMAIL_ADMIN = "sec-admin@flexcurtail.test"


@pytest.fixture(scope="module")
def app_teste():
    os.environ["FLEXCURTAIL_DATABASE_URL"] = URL
    from fastapi.testclient import TestClient

    from app.cli import criar_usuario
    from app.core.db import sessao
    from app.main import app
    from tests.fixtures_api import garantir_dados_api

    criar_usuario(EMAIL_VIEWER, SENHA, "VIEWER", "Viewer")
    criar_usuario(EMAIL_ADMIN, SENHA, "ADMIN", "Admin")
    with sessao() as s:
        garantir_dados_api(s)

    with TestClient(app) as c:
        yield c


@pytest.fixture
def sessao_viewer(app_teste):
    r = app_teste.post(
        "/api/v1/auth/login", json={"email": EMAIL_VIEWER, "senha": SENHA}
    )
    assert r.status_code == 200
    return app_teste


@pytest.fixture
def sessao_admin(app_teste):
    r = app_teste.post(
        "/api/v1/auth/login", json={"email": EMAIL_ADMIN, "senha": SENHA}
    )
    assert r.status_code == 200
    return app_teste


class TestSemSessaoNaoVazaDado:
    """Sem cookie, nenhuma rota de leitura pode devolver conteúdo."""

    @pytest.mark.parametrize(
        "rota",
        [
            "/api/v1/events",
            "/api/v1/prices",
            "/api/v1/reconciliations",
            "/api/v1/audit",
            "/api/v1/overview/summary",
            "/api/v1/sources",
            "/api/v1/scenarios",
            "/api/v1/calculations",
            "/api/v1/executions",
            "/api/v1/config/integrations",
            "/api/v1/me",
        ],
    )
    def test_rota_protegida_exige_sessao(self, app_teste, rota: str) -> None:
        from fastapi.testclient import TestClient

        from app.main import app

        with TestClient(app) as sem_sessao:
            r = sem_sessao.get(rota)
            assert r.status_code == 401, f"{rota} respondeu {r.status_code}"
            corpo = r.json()
            assert corpo["error"]["code"] == "UNAUTHENTICATED"
            # Não pode vazar `items` nem dado algum.
            assert "items" not in corpo


class TestRBAC:
    """VIEWER não pode executar operações mutáveis de domínio."""

    def test_viewer_nao_executa_reconciliacao(self, sessao_viewer) -> None:
        from datetime import UTC, datetime, timedelta

        agora = datetime.now(UTC)
        r = sessao_viewer.post(
            "/api/v1/reconciliations/run",
            json={
                "de": (agora - timedelta(hours=2)).isoformat(),
                "ate": agora.isoformat(),
            },
        )
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "INSUFFICIENT_ROLE"

    def test_viewer_nao_cria_cenario(self, sessao_viewer) -> None:
        r = sessao_viewer.post(
            "/api/v1/scenarios",
            json={"nome": "Tentativa", "associacao_id": "X", "percentual": "10"},
        )
        assert r.status_code == 403

    def test_viewer_nao_executa_calculo(self, sessao_viewer) -> None:
        r = sessao_viewer.post("/api/v1/calculations/run?cenario_id=X")
        assert r.status_code == 403

    def test_viewer_pode_ler(self, sessao_viewer) -> None:
        r = sessao_viewer.get("/api/v1/events", params={"pageSize": 1})
        assert r.status_code == 200


class TestNaoEscalaPapelPeloCorpo:
    """O papel vem do banco, não do payload."""

    def test_login_ignora_campo_papel(self, app_teste) -> None:
        from fastapi.testclient import TestClient

        from app.main import app

        with TestClient(app) as c:
            r = c.post(
                "/api/v1/auth/login",
                json={
                    "email": EMAIL_VIEWER,
                    "senha": SENHA,
                    "papel": "ADMIN",
                    "role": "ADMIN",
                },
            )
            assert r.status_code == 200
            # Mesmo pedindo ADMIN no corpo, o papel é VIEWER.
            assert r.json()["usuario"]["papel"] == "VIEWER"

    def test_me_reflete_papel_do_banco(self, sessao_viewer) -> None:
        r = sessao_viewer.get("/api/v1/me")
        assert r.status_code == 200
        assert r.json()["papel"] == "VIEWER"


class TestCookieSeguro:
    def test_cookie_e_httponly_e_samesite(self, app_teste) -> None:
        r = app_teste.post(
            "/api/v1/auth/login", json={"email": EMAIL_VIEWER, "senha": SENHA}
        )
        cookie = r.headers.get("set-cookie", "").lower()
        assert "httponly" in cookie, "cookie sem HttpOnly"
        assert "samesite=lax" in cookie, "cookie sem SameSite"

    def test_token_adulterado_e_rejeitado(self, app_teste) -> None:
        from fastapi.testclient import TestClient

        from app.main import app

        with TestClient(app) as c:
            c.cookies.set("fc_session", "payload.falso")
            r = c.get("/api/v1/me")
            assert r.status_code == 401


class TestErroNaoVazaInterno:
    def test_404_nao_expoe_stack(self, sessao_admin) -> None:
        r = sessao_admin.get("/api/v1/events/NAO-EXISTE")
        assert r.status_code == 404
        corpo = r.text.lower()
        for proibido in ("traceback", "file \"", "line ", "sqlalchemy", "psycopg"):
            assert proibido not in corpo, f"resposta vazou {proibido!r}"

    def test_erro_tem_correlation_id(self, sessao_admin) -> None:
        r = sessao_admin.get("/api/v1/events/NAO-EXISTE")
        assert r.json()["error"]["correlationId"]


class TestCORS:
    def test_origem_nao_autorizada_nao_recebe_allow_origin(
        self, app_teste
    ) -> None:
        r = app_teste.options(
            "/api/v1/events",
            headers={
                "Origin": "https://site-malicioso.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        permitido = r.headers.get("access-control-allow-origin", "")
        assert "site-malicioso" not in permitido

    def test_origem_autorizada_recebe_allow_origin(self, app_teste) -> None:
        from app.core.config import get_settings

        origem = get_settings().cors_origin_list[0]
        r = app_teste.options(
            "/api/v1/events",
            headers={
                "Origin": origem,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert r.headers.get("access-control-allow-origin") in {origem, "*"}


class TestRateLimit:
    def test_limite_configurado_e_positivo(self) -> None:
        from app.core.config import get_settings

        assert get_settings().rate_limit_por_minuto > 0

    def test_excesso_de_requisicoes_retorna_429(self, app_teste) -> None:
        """Dispara acima do limite e exige 429 com código estável."""
        from app.core.config import get_settings

        limite = get_settings().rate_limit_por_minuto
        # Usa um cliente sem sessão: o rate limit é por IP, antes da auth.
        codigos = set()
        for _ in range(limite + 5):
            r = app_teste.get("/api/v1/events")
            codigos.add(r.status_code)
            if r.status_code == 429:
                corpo = r.json()
                assert corpo["error"]["code"] == "RATE_LIMITED"
                break

        assert 429 in codigos, (
            f"nenhum 429 apos {limite + 5} requisicoes; codigos vistos: {codigos}"
        )
