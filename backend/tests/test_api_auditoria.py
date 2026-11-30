"""Testes da auditoria operacional pela API.

Complementam `verify_audit_real.py`: aqui o caminho é o HTTP real, incluindo a
distinção que a interface precisa fazer entre "cadeia vazia", "cadeia íntegra
com eventos" e "cadeia inválida".
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest

URL = os.environ.get("FLEXCURTAIL_DATABASE_URL", "").strip()

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not URL, reason="FLEXCURTAIL_DATABASE_URL nao definida (teste de banco)"
    ),
]

EMAIL = "api-test@flexcurtail.test"
SENHA = "api-test-12345"


@pytest.fixture(scope="module")
def cliente():
    os.environ["FLEXCURTAIL_DATABASE_URL"] = URL
    from fastapi.testclient import TestClient

    from app.cli import criar_usuario
    from app.core.db import sessao
    from app.main import app
    from tests.fixtures_api import garantir_dados_api

    criar_usuario(EMAIL, SENHA, "ADMIN", "API Test")
    with sessao() as s:
        garantir_dados_api(s)

    with TestClient(app) as c:
        r = c.post("/api/v1/auth/login", json={"email": EMAIL, "senha": SENHA})
        assert r.status_code == 200, r.text
        yield c


class TestOperacaoGeraAuditoria:
    def test_reconciliacao_produz_evento_auditavel(self, cliente) -> None:
        """Executar uma operação mutável DEVE deixar trilha."""
        antes = cliente.get("/api/v1/audit", params={"pageSize": 1}).json()["total"]

        agora = datetime.now(UTC)
        r = cliente.post(
            "/api/v1/reconciliations/run",
            json={
                "de": (agora - timedelta(days=2)).isoformat(),
                "ate": agora.isoformat(),
            },
        )
        assert r.status_code == 202, r.text

        depois = cliente.get("/api/v1/audit", params={"pageSize": 1}).json()["total"]
        assert depois > antes, "reconciliacao nao registrou evento de auditoria"

    def test_evento_registra_a_execucao(self, cliente) -> None:
        eventos = cliente.get(
            "/api/v1/audit", params={"pageSize": 10, "acao": "RECONCILIACAO_EXECUTADA"}
        ).json()["items"]
        assert len(eventos) > 0, "nenhum evento RECONCILIACAO_EXECUTADA"
        e = eventos[0]
        assert e["entidade_tipo"] == "execution"
        assert len(e["hash_atual"]) == 64
        assert e["sequencia"] > 0


class TestVerificacaoDaCadeia:
    def test_cadeia_integra_com_eventos(self, cliente) -> None:
        r = cliente.get("/api/v1/audit/verify")
        assert r.status_code == 200
        corpo = r.json()
        assert corpo["valida"] is True
        assert corpo["totalEventos"] > 0, "cadeia vazia nao comprova auditoria"

    def test_total_verificado_corresponde_ao_listado(self, cliente) -> None:
        verificacao = cliente.get("/api/v1/audit/verify").json()
        listagem = cliente.get("/api/v1/audit", params={"pageSize": 500}).json()
        assert verificacao["totalEventos"] == listagem["total"]


class TestContratoDeErro:
    def test_auditoria_exige_sessao(self) -> None:
        from fastapi.testclient import TestClient

        from app.main import app

        with TestClient(app) as sem_sessao:
            r = sem_sessao.get("/api/v1/audit/verify")
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "UNAUTHENTICATED"
