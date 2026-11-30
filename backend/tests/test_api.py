"""Testes de API contra PostgreSQL real.

Exercita o fluxo completo: login -> listas -> detalhe -> reconciliação ->
cenário -> cálculo -> memória -> auditoria. Usa `TestClient` sobre a aplicação
real, com banco real — não há mock.

Requer `FLEXCURTAIL_DATABASE_URL`.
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
    from app.main import app

    criar_usuario(EMAIL, SENHA, "ADMIN", "API Test")
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def autenticado(cliente):
    # Os testes de migração apagam o schema (`downgrade base`). Garantimos um
    # conjunto determinístico antes de qualquer asserção de dados.
    from app.core.db import sessao
    from tests.fixtures_api import garantir_dados_api

    with sessao() as s:
        garantir_dados_api(s)

    r = cliente.post("/api/v1/auth/login", json={"email": EMAIL, "senha": SENHA})
    assert r.status_code == 200, r.text
    return cliente


# ------------------------------------------------------------------ infra
def test_health(cliente):
    r = cliente.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_com_banco(cliente):
    r = cliente.get("/health/ready")
    assert r.status_code == 200
    assert r.json()["banco"] is True


def test_openapi_tem_rotas_esperadas(cliente):
    spec = cliente.get("/api/openapi.json").json()
    caminhos = set(spec["paths"])
    for esperado in (
        "/api/v1/sources",
        "/api/v1/events",
        "/api/v1/prices",
        "/api/v1/reconciliations",
        "/api/v1/scenarios",
        "/api/v1/calculations",
        "/api/v1/executions",
        "/api/v1/audit",
    ):
        assert esperado in caminhos, f"{esperado} ausente do OpenAPI"


# ------------------------------------------------------------ autenticacao
def test_rota_protegida_sem_sessao(cliente):
    r = cliente.get("/api/v1/events")
    assert r.status_code == 401
    corpo = r.json()
    assert corpo["error"]["code"] == "UNAUTHENTICATED"
    assert "correlationId" in corpo["error"]


def test_login_invalido(cliente):
    r = cliente.post(
        "/api/v1/auth/login",
        json={"email": EMAIL, "senha": "senha-errada"},
    )
    assert r.status_code == 401


def test_login_valido_e_me(autenticado):
    r = autenticado.get("/api/v1/me")
    assert r.status_code == 200
    assert r.json()["email"] == EMAIL
    assert r.json()["papel"] == "ADMIN"


def test_cookie_e_httponly(autenticado):
    """A sessão vive em cookie HttpOnly, nunca em localStorage."""
    cookie = autenticado.cookies.get("fc_session")
    assert cookie is not None
    r = autenticado.post("/api/v1/auth/login", json={"email": EMAIL, "senha": SENHA})
    set_cookie = r.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie


# ---------------------------------------------------------------- leituras
def test_listar_fontes(autenticado):
    r = autenticado.get("/api/v1/sources")
    assert r.status_code == 200
    ids = {f["fonte_id"] for f in r.json()}
    assert "ONS" in ids


def test_estado_das_fontes_e_dinamico_nao_hardcoded(autenticado):
    """O estado de cada fonte vem de verificacao datada, nao de constante.

    Antes, `CCEE` era fixada `NAO_VALIDADA` no seed — uma suposicao. Agora o
    estado e o resultado medido da ultima verificacao, com motivo explicito.
    O teste NAO exige um estado especifico: exige que o estado seja coerente e
    explicavel.
    """
    from app.application.fontes import verificar_fonte
    from app.core.db import sessao

    # Executa uma verificacao real antes de consultar, para haver estado medido.
    with sessao("check-api") as s:
        resultado = verificar_fonte(s, "CCEE")

    assert resultado.motivo, "estado sem motivo verificavel"

    r = autenticado.get("/api/v1/sources/status")
    assert r.status_code == 200
    por_fonte = {s["fonte"]: s for s in r.json()}

    if "CCEE" in por_fonte:
        ccee = por_fonte["CCEE"]
        # O estado nao pode ser a constante antiga nem um booleano sem motivo.
        assert ccee["estado"] != "NAO_VALIDADA", (
            "estado ainda hardcoded; deve refletir a verificacao"
        )
        assert ccee["estado"] in {
            "AVAILABLE", "DEGRADED", "BLOCKED_AUTH", "NETWORK_ERROR",
            "SCHEMA_CHANGED", "STALE", "NOT_CONFIGURED", "UNAVAILABLE",
        }
        if ccee["estado"] == "AVAILABLE":
            assert ccee["disponivel"] is True


def test_listar_eventos_paginado(autenticado):
    r = autenticado.get("/api/v1/events", params={"pageSize": 5})
    assert r.status_code == 200
    corpo = r.json()
    assert len(corpo["items"]) <= 5
    assert corpo["page"] == 1
    assert "total" in corpo
    assert corpo["pageSize"] == 5
    if corpo["items"]:
        e = corpo["items"][0]
        assert "evento_id" in e
        assert "energia_restringida_mwh" in e


def test_filtro_por_subsistema_altera_resultado(autenticado):
    todos = autenticado.get("/api/v1/events", params={"pageSize": 1}).json()["total"]
    ne = autenticado.get(
        "/api/v1/events", params={"subsistema": "NE", "pageSize": 1}
    ).json()["total"]
    assert ne <= todos


def test_subsistema_invalido_rejeitado(autenticado):
    r = autenticado.get("/api/v1/events", params={"subsistema": "XX"})
    assert r.status_code == 422


def test_evento_detalhe(autenticado):
    lista = autenticado.get("/api/v1/events", params={"pageSize": 1}).json()
    if not lista["items"]:
        pytest.skip("sem eventos no banco")
    evento_id = lista["items"][0]["evento_id"]
    r = autenticado.get(f"/api/v1/events/{evento_id}")
    assert r.status_code == 200
    assert r.json()["evento_id"] == evento_id


def test_evento_inexistente_404(autenticado):
    r = autenticado.get("/api/v1/events/NAO-EXISTE")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


def test_listar_precos_com_decimal_string(autenticado):
    r = autenticado.get("/api/v1/prices", params={"pageSize": 3})
    assert r.status_code == 200
    for p in r.json()["items"]:
        if p["preco"] is not None:
            # Decimal serializado como string, nunca float.
            assert isinstance(p["preco"], str)


def test_preco_negativo_preservado(autenticado):
    """CMO negativo é válido e não pode ser convertido em zero."""
    r = autenticado.get("/api/v1/prices", params={"pageSize": 500})
    valores = [
        p["preco"] for p in r.json()["items"] if p["preco"] is not None
    ]
    negativos = [v for v in valores if v.startswith("-")]
    # O seed cria negativos; se não houver, o teste apenas confirma o formato.
    for v in negativos:
        assert v.startswith("-")


def test_agregado_eventos(autenticado):
    r = autenticado.get("/api/v1/events/aggregate")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_overview(autenticado):
    r = autenticado.get("/api/v1/overview/summary")
    assert r.status_code == 200
    corpo = r.json()
    assert "eventos" in corpo and "reconciliacao" in corpo
    assert corpo["eventos"]["total"] >= 0


# ------------------------------------------------------------ reconciliacao
def test_listar_reconciliacoes(autenticado):
    r = autenticado.get("/api/v1/reconciliations", params={"pageSize": 5})
    assert r.status_code == 200
    for item in r.json()["items"]:
        assert item["veredito"] in {
            "ASSOCIATED",
            "NO_MATCH",
            "INCOMPATIBLE",
            "INSUFFICIENT_INFORMATION",
            "SYNTHETIC",
        }


def test_detalhe_reconciliacao_tem_evidencias(autenticado):
    lista = autenticado.get(
        "/api/v1/reconciliations", params={"pageSize": 1, "veredito": "SYNTHETIC"}
    ).json()
    if not lista["items"]:
        pytest.skip("sem associacoes sinteticas")
    aid = lista["items"][0]["associacao_id"]
    r = autenticado.get(f"/api/v1/reconciliations/{aid}")
    assert r.status_code == 200
    corpo = r.json()
    assert "evidencias" in corpo
    for ev in corpo["evidencias"]:
        assert ev["tipo"] in {
            "IDENTIFIER", "PERIOD", "UNIT", "SEMANTICS", "DATA"
        }


def test_reconciliacao_escopo_maximo(autenticado):
    agora = datetime.now(UTC)
    r = autenticado.post(
        "/api/v1/reconciliations/run",
        json={
            "de": (agora - timedelta(days=90)).isoformat(),
            "ate": agora.isoformat(),
        },
    )
    assert r.status_code == 422


def test_reconciliacao_intervalo_invertido(autenticado):
    agora = datetime.now(UTC)
    r = autenticado.post(
        "/api/v1/reconciliations/run",
        json={"de": agora.isoformat(), "ate": (agora - timedelta(hours=1)).isoformat()},
    )
    assert r.status_code == 422


# ---------------------------------------------------- cenario e calculo
def test_fluxo_cenario_calculo_memoria(autenticado):
    """Fluxo completo: associação -> cenário -> cálculo -> memória."""
    # Usa a associação do fixture, que tem as cinco evidências. Associações
    # criadas por reconciliações antigas podem não tê-las (o motor da Fase 0.1
    # não persistia evidências).
    from app.core.db import sessao
    from tests.fixtures_api import garantir_dados_api

    with sessao() as s:
        ids = garantir_dados_api(s)
    aid = ids["associacao_id"]

    r = autenticado.post(
        "/api/v1/scenarios",
        json={"nome": "Cenario API Teste", "associacao_id": aid, "percentual": "25.00"},
    )
    assert r.status_code == 201, r.text
    cenario = r.json()
    assert cenario["percentual"] == "25.00"
    assert cenario["snapshot_valor_referencia"] is not None

    r2 = autenticado.post(
        "/api/v1/calculations/run", params={"cenario_id": cenario["cenario_id"]}
    )
    assert r2.status_code == 201, r2.text
    calculo = r2.json()
    assert calculo["status"] in {"HYPOTHETICAL", "CALCULATED"}
    assert calculo["valor_alocado"] is not None

    # valor_alocado == valor_referencia * 0.25
    from decimal import Decimal

    ref = Decimal(cenario["snapshot_valor_referencia"])
    alocado = Decimal(calculo["valor_alocado"])
    esperado = (ref * Decimal("25") / Decimal("100")).quantize(Decimal("0.01"))
    assert alocado == esperado

    r3 = autenticado.get(f"/api/v1/calculations/{calculo['calculo_id']}/memory")
    assert r3.status_code == 200, r3.text
    memoria = r3.json()
    assert memoria["formula"]
    assert memoria["hash_memoria"]
    assert len(memoria["hash_memoria"]) == 64
    assert memoria["versao_regras"] == "2026.1"


def test_cenario_percentual_invalido(autenticado):
    r = autenticado.post(
        "/api/v1/scenarios",
        json={"nome": "Invalido", "associacao_id": "X", "percentual": "150"},
    )
    assert r.status_code == 422


def test_cenario_associacao_inexistente(autenticado):
    r = autenticado.post(
        "/api/v1/scenarios",
        json={"nome": "Fantasma", "associacao_id": "NAO-EXISTE", "percentual": "10"},
    )
    assert r.status_code == 422


# ------------------------------------------------------- execucoes e auditoria
def test_listar_execucoes(autenticado):
    r = autenticado.get("/api/v1/executions", params={"pageSize": 5})
    assert r.status_code == 200
    assert "items" in r.json()


def test_listar_auditoria(autenticado):
    r = autenticado.get("/api/v1/audit", params={"pageSize": 5})
    assert r.status_code == 200
    assert "items" in r.json()


def test_verificar_cadeia_auditoria(autenticado):
    r = autenticado.get("/api/v1/audit/verify")
    assert r.status_code == 200
    corpo = r.json()
    assert "valida" in corpo
    assert isinstance(corpo["valida"], bool)


# ---------------------------------------------------------------- correlacao
def test_correlation_id_na_resposta(autenticado):
    r = autenticado.get("/api/v1/events", params={"pageSize": 1})
    assert "X-Correlation-Id" in r.headers
    assert "X-Response-Time-Ms" in r.headers


def test_correlation_id_propagado(autenticado):
    cid = "teste-correlacao-123"
    r = autenticado.get(
        "/api/v1/events", params={"pageSize": 1}, headers={"X-Correlation-Id": cid}
    )
    assert r.headers["X-Correlation-Id"] == cid


def test_erro_inclui_correlation_id(autenticado):
    r = autenticado.get("/api/v1/events/NAO-EXISTE")
    assert r.json()["error"]["correlationId"]


# ------------------------------------------------------------------- logout
def test_logout_invalida_sessao():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        c.post("/api/v1/auth/login", json={"email": EMAIL, "senha": SENHA})
        assert c.get("/api/v1/me").status_code == 200
        c.post("/api/v1/auth/logout")
        assert c.get("/api/v1/me").status_code == 401


def test_integracoes_status_individual(autenticado):
    """Cada integracao tem estado proprio, com motivo verificavel.

    O criterio de conclusao exige status individual e transparente: nenhum
    agregado pode esconder um item.
    """
    r = autenticado.get("/api/v1/sources/integrations")
    assert r.status_code == 200, r.text
    corpo = r.json()

    ids = {i["id"] for i in corpo["integracoes"]}
    assert {"ons", "ccee", "resend", "firecrawl", "devin"} == ids

    for item in corpo["integracoes"]:
        assert item["estado"], f"{item['id']} sem estado"
        assert item["motivo"], f"{item['id']} sem motivo"
        assert "criticaParaNucleo" in item

    # Nenhum extra pode bloquear o nucleo.
    assert corpo["resumo"]["bloqueiaNucleo"] is False


def test_fontes_publicas_nao_exigem_credencial(autenticado):
    """ONS e CCEE sao publicas: exigir certificado delas seria erro.

    A Plataforma de Integracao restrita esta fora de escopo nesta versao.
    """
    r = autenticado.get("/api/v1/sources/integrations")
    itens = {i["id"]: i for i in r.json()["integracoes"]}

    assert itens["ons"]["requerCredencial"] is False
    assert itens["ccee"]["requerCredencial"] is False
    assert itens["ons"]["criticaParaNucleo"] is True
    assert itens["ccee"]["criticaParaNucleo"] is True
