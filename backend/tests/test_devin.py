"""Testes do adaptador Devin — API v3 (Service User, escopo de organização).

## Contexto da migração

A validação real de 28/11 contra `/v1/sessions` devolveu **HTTP 403
Unauthorized** com credencial `cog_`. A documentação oficial define `cog_` como
credencial de Service User, que autentica apenas em
`/v3/organizations/{org_id}/*`.

Contrato verificado em `docs.devin.ai/v3-openapi.yaml`:

    POST /v3/organizations/{org_id}/sessions
        Request  SessionCreateRequest : { prompt (obrigatório), ... }
        Response 200 SessionResponse  : session_id, url, status, org_id,
                                        created_at, updated_at, acus_consumed,
                                        tags, pull_requests
        Erros    ProblemDetail (RFC 9457): title, status, detail, error_code

## O que estes testes protegem

  - URL inclui o `org_id` (sem ele a v3 não existe);
  - Bearer com a chave;
  - apenas campos documentados vão no payload;
  - `create_as_user_id` NUNCA é enviado (sem impersonação);
  - `repos`/`repo_url` NUNCA são enviados (sem GitHub);
  - `idempotent` NÃO é enviado (não existe em v3);
  - cada código HTTP (400/401/403/404/409/410/422/429/5xx) tem causa explícita;
  - timeout e falha de rede nunca viram sucesso;
  - a chave nunca aparece em mensagem de erro.
"""

from __future__ import annotations

import json

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.infrastructure import devin

ORG = "org-4882b75f5da54d1b81977837d581ac90"
CHAVE = "cog_teste_ficticia_nao_real_000000000000000000000"


# --------------------------------------------------------------------- fixtures
def _config(**over: object) -> Settings:
    base: dict[str, object] = {
        "devin_api_key": SecretStr(CHAVE),
        "devin_org_id": ORG,
    }
    base.update(over)
    return Settings(**base)  # type: ignore[arg-type]


@pytest.fixture
def sem_chave(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        devin, "get_settings", lambda: _config(devin_api_key=None)
    )


@pytest.fixture
def sem_org(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(devin, "get_settings", lambda: _config(devin_org_id=""))


@pytest.fixture
def com_chave(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(devin, "get_settings", lambda: _config())


class ClienteFalso:
    """Cliente HTTP que registra a requisição e devolve resposta controlada."""

    ultima_url: str = ""
    ultimo_json: dict[str, object] | None = None
    ultimos_headers: dict[str, str] | None = None
    chamadas: int = 0

    def __init__(
        self,
        *,
        status: int = 200,
        corpo: object = None,
        texto: str = "",
        excecao: Exception | None = None,
        json_invalido: bool = False,
    ) -> None:
        self.status = status
        self.corpo = corpo
        self.texto = texto
        self.excecao = excecao
        self.json_invalido = json_invalido
        tipo = type(self)
        tipo.ultima_url = ""
        tipo.ultimo_json = None
        tipo.ultimos_headers = None
        tipo.chamadas = 0

    def __enter__(self) -> ClienteFalso:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def _registrar(self, url: str, kwargs: dict[str, object]) -> None:
        tipo = type(self)
        tipo.ultima_url = url
        tipo.ultimo_json = kwargs.get("json")  # type: ignore[assignment]
        tipo.ultimos_headers = kwargs.get("headers")  # type: ignore[assignment]
        tipo.chamadas += 1

    def post(self, url: str, **kwargs: object) -> ClienteFalso:
        self._registrar(url, kwargs)
        if self.excecao:
            raise self.excecao
        return self

    def get(self, url: str, **kwargs: object) -> ClienteFalso:
        self._registrar(url, kwargs)
        if self.excecao:
            raise self.excecao
        return self

    @property
    def text(self) -> str:
        return self.texto

    @property
    def status_code(self) -> int:
        return self.status

    def json(self) -> object:
        if self.json_invalido:
            raise ValueError("nao e json")
        return self.corpo


def _instalar(monkeypatch: pytest.MonkeyPatch, fake: ClienteFalso) -> None:
    monkeypatch.setattr(devin.httpx, "Client", lambda **kw: fake)


RESPOSTA_OK = {
    "session_id": "devin-abc123",
    "url": "https://app.devin.ai/sessions/devin-abc123",
    "status": "new",
    "org_id": ORG,
    "created_at": 1764000000,
    "updated_at": 1764000000,
    "acus_consumed": 0.0,
    "tags": [],
    "pull_requests": [],
}


# ===================================================== 1. URL E ORGANIZAÇÃO
class TestUrlV3:
    def test_url_inclui_org_id(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        devin.criar_sessao(prompt="analise conceitual")

        assert fake.ultima_url == (
            f"https://api.devin.ai/v3/organizations/{ORG}/sessions"
        )

    def test_versao_declarada_e_v3(self) -> None:
        assert devin.VERSAO_API == "v3"

    def test_sem_org_id_nao_chama_rede(
        self, sem_org: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        r = devin.criar_sessao(prompt="x")

        assert r.configurada is False
        assert r.criada is False
        assert "ORG_ID" in r.detalhe
        assert fake.chamadas == 0, "sem org_id a URL v3 nao pode ser montada"

    def test_url_de_consulta_inclui_org_e_id(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        devin.consultar_sessao("devin-abc123")

        assert fake.ultima_url == (
            f"https://api.devin.ai/v3/organizations/{ORG}/sessions/devin-abc123"
        )


# ============================================================ 2. AUTENTICAÇÃO
class TestAutenticacao:
    def test_bearer_com_a_chave(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        devin.criar_sessao(prompt="x")

        assert fake.ultimos_headers is not None
        assert fake.ultimos_headers["Authorization"] == f"Bearer {CHAVE}"

    def test_content_type_json(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        devin.criar_sessao(prompt="x")

        assert fake.ultimos_headers is not None
        assert fake.ultimos_headers["Content-Type"] == "application/json"

    def test_sem_chave_nao_chama_rede(
        self, sem_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        r = devin.criar_sessao(prompt="x")

        assert r.configurada is False
        assert fake.chamadas == 0


# ================================================================= 3. PAYLOAD
class TestPayload:
    def _payload(
        self, monkeypatch: pytest.MonkeyPatch, **kw: object
    ) -> dict[str, object]:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)
        devin.criar_sessao(prompt="teste", **kw)  # type: ignore[arg-type]
        assert fake.ultimo_json is not None
        return fake.ultimo_json

    def test_prompt_obrigatorio(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        p = self._payload(monkeypatch)
        assert p["prompt"] == "teste"

    def test_sem_idempotent(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`idempotent` era campo de v1. Não existe no contrato v3."""
        p = self._payload(monkeypatch)
        assert "idempotent" not in p
        assert "idempotent_id" not in p

    def test_sem_create_as_user_id(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sem impersonação: a sessão nasce sob o Service User."""
        p = self._payload(monkeypatch)
        assert "create_as_user_id" not in p

    def test_sem_repos(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sem GitHub conectado, nenhum parâmetro de repositório é enviado."""
        p = self._payload(monkeypatch)
        assert "repos" not in p
        assert "repo_url" not in p

    def test_titulo_incluido_quando_informado(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        p = self._payload(monkeypatch, titulo="Análise de arquitetura")
        assert p["title"] == "Análise de arquitetura"

    def test_titulo_omitido_quando_ausente(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        p = self._payload(monkeypatch)
        assert "title" not in p

    def test_tags(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        p = self._payload(monkeypatch, tags=["flexcurtail", "validacao"])
        assert p["tags"] == ["flexcurtail", "validacao"]

    def test_max_acu_limit(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        p = self._payload(monkeypatch, max_acu_limit=5)
        assert p["max_acu_limit"] == 5

    def test_prompt_vazio_nao_chama_rede(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        r = devin.criar_sessao(prompt="   ")

        assert r.criada is False
        assert fake.chamadas == 0


# ========================================================= 4. PARSING DA CRIACAO
class TestParsingCriacao:
    def test_200_com_session_id_e_sucesso(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(monkeypatch, ClienteFalso(corpo=RESPOSTA_OK))

        r = devin.criar_sessao(prompt="x")

        assert r.criada is True
        assert r.sessao_id == "devin-abc123"
        assert r.url == "https://app.devin.ai/sessions/devin-abc123"
        assert r.estado == "new", "v3 devolve status na criacao"
        assert r.http_status == 200

    def test_sem_session_id_nao_e_sucesso(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(monkeypatch, ClienteFalso(corpo={"url": "https://x"}))

        r = devin.criar_sessao(prompt="x")

        assert r.criada is False
        assert "session_id" in r.detalhe

    def test_session_id_vazio_nao_e_sucesso(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(monkeypatch, ClienteFalso(corpo={"session_id": "   "}))

        r = devin.criar_sessao(prompt="x")

        assert r.criada is False

    def test_json_invalido_nao_e_sucesso(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(monkeypatch, ClienteFalso(json_invalido=True))

        r = devin.criar_sessao(prompt="x")

        assert r.criada is False
        assert "JSON" in r.detalhe

    def test_resposta_nao_dict(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(monkeypatch, ClienteFalso(corpo=["lista"]))

        r = devin.criar_sessao(prompt="x")

        assert r.criada is False
        assert "formato" in r.detalhe

    def test_nova_e_none(self, com_chave: None, monkeypatch: pytest.MonkeyPatch) -> None:
        """v3 nao devolve is_new_session: nao inventamos o dado."""
        _instalar(monkeypatch, ClienteFalso(corpo=RESPOSTA_OK))

        r = devin.criar_sessao(prompt="x")

        assert r.nova is None


# ====================================================== 5. ERROS HTTP EXPLICITOS
class TestErrosHttp:
    @pytest.mark.parametrize(
        ("status", "esperado"),
        [
            (400, "malformada"),
            (401, "credencial invalida"),
            (403, "UseDevinSessions"),
            (404, "organizacao"),
            (409, "conflito"),
            (410, "removido"),
            (422, "validacao"),
            (429, "limite"),
            (500, "provedor"),
            (503, "provedor"),
        ],
    )
    def test_codigo_tem_explicacao(
        self,
        com_chave: None,
        monkeypatch: pytest.MonkeyPatch,
        status: int,
        esperado: str,
    ) -> None:
        _instalar(
            monkeypatch,
            ClienteFalso(
                status=status,
                corpo={"detail": "motivo do provedor", "error_code": "X"},
            ),
        )

        r = devin.criar_sessao(prompt="x")

        assert r.criada is False
        assert r.http_status == status
        assert esperado in r.detalhe

    def test_403_menciona_permissao_correta(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """403 deve apontar a permissao real, nao 'erro generico'."""
        _instalar(monkeypatch, ClienteFalso(status=403, corpo={"detail": "Forbidden"}))

        r = devin.criar_sessao(prompt="x")

        assert "UseDevinSessions" in r.detalhe
        assert "org.devins.use" in r.detalhe

    def test_problem_detail_preservado(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`detail` e `error_code` sao uteis para diagnostico e nao se perdem."""
        _instalar(
            monkeypatch,
            ClienteFalso(
                status=422,
                corpo={
                    "title": "Unprocessable",
                    "detail": "campo invalido",
                    "error_code": "invalid_field",
                },
            ),
        )

        r = devin.criar_sessao(prompt="x")

        assert "campo invalido" in r.detalhe
        assert "invalid_field" in r.detalhe

    def test_429_sem_retry(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(status=429, corpo={"detail": "slow down"})
        _instalar(monkeypatch, fake)

        devin.criar_sessao(prompt="x")

        assert fake.chamadas == 1, "429 nao pode retentar"

    def test_5xx_sem_retry(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(status=503, corpo={})
        _instalar(monkeypatch, fake)

        devin.criar_sessao(prompt="x")

        assert fake.chamadas == 1, "5xx nao pode retentar"


# ============================================================== 6. REDE/TIMEOUT
class TestRede:
    def test_timeout(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import httpx

        _instalar(monkeypatch, ClienteFalso(excecao=httpx.ReadTimeout("t")))

        r = devin.criar_sessao(prompt="x", timeout=1.0)

        assert r.criada is False
        assert "timeout" in r.detalhe.lower()
        assert "PODE ter sido criada" in r.detalhe

    def test_falha_de_rede(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import httpx

        _instalar(monkeypatch, ClienteFalso(excecao=httpx.ConnectError("dns")))

        r = devin.criar_sessao(prompt="x")

        assert r.criada is False
        assert "rede" in r.detalhe


# ============================================================ 7. CONSULTA
class TestConsulta:
    def test_encontrada(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(monkeypatch, ClienteFalso(corpo={**RESPOSTA_OK, "status": "running"}))

        e = devin.consultar_sessao("devin-abc123")

        assert e.encontrada is True
        assert e.estado == "running"

    def test_404_nao_encontrada(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(monkeypatch, ClienteFalso(status=404, corpo={"detail": "not found"}))

        e = devin.consultar_sessao("devin-x")

        assert e.encontrada is False
        assert "inexistente" in e.detalhe

    def test_updated_at_epoch_convertido(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """v3 devolve Unix segundos; converter errado daria data em 1970."""
        _instalar(monkeypatch, ClienteFalso(corpo=RESPOSTA_OK))

        e = devin.consultar_sessao("devin-abc123")

        assert e.atualizado_em is not None
        assert e.atualizado_em.year == 2025
        assert e.atualizado_em.tzinfo is not None

    def test_sem_status_nao_encontrada(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(monkeypatch, ClienteFalso(corpo={"session_id": "x"}))

        e = devin.consultar_sessao("x")

        assert e.encontrada is False
        assert "status" in e.detalhe

    def test_status_detail_capturado(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(
            monkeypatch,
            ClienteFalso(corpo={**RESPOSTA_OK, "status_detail": "finished"}),
        )

        e = devin.consultar_sessao("devin-abc123")

        assert e.estado_enum == "finished"

    def test_id_vazio_nao_chama(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        e = devin.consultar_sessao("   ")

        assert e.encontrada is False
        assert fake.chamadas == 0


# ========================================================== 8. SEGURANÇA
class TestSeguranca:
    def test_chave_nao_vaza_em_erro_http(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Se o provedor ecoar a chave no corpo, ela e removida."""
        _instalar(
            monkeypatch,
            ClienteFalso(status=400, corpo={"detail": f"token {CHAVE} invalido"}),
        )

        r = devin.criar_sessao(prompt="x")

        assert CHAVE not in r.detalhe
        assert "[REDACTED]" in r.detalhe

    def test_chave_nao_vaza_em_falha_de_rede(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import httpx

        _instalar(
            monkeypatch,
            ClienteFalso(excecao=httpx.ConnectError(f"falhou com {CHAVE}")),
        )

        r = devin.criar_sessao(prompt="x")

        assert CHAVE not in r.detalhe

    def test_chave_nao_vaza_em_texto_puro(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _instalar(
            monkeypatch,
            ClienteFalso(status=500, json_invalido=True, texto=f"erro {CHAVE}"),
        )

        r = devin.criar_sessao(prompt="x")

        assert CHAVE not in r.detalhe

    def test_permissao_declarada_e_a_documentada(self) -> None:
        """A permissao de criacao e UseDevinSessions, NAO ManageOrgSessions."""
        assert devin.PERMISSAO_CRIACAO == "UseDevinSessions"
        assert devin.PERMISSAO_CRIACAO != "ManageOrgSessions"

    def test_payload_nao_carrega_dados_do_banco(
        self, com_chave: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = ClienteFalso(corpo=RESPOSTA_OK)
        _instalar(monkeypatch, fake)

        devin.criar_sessao(prompt="analise conceitual")

        cru = json.dumps(fake.ultimo_json)
        for proibido in ("associacao", "reconciliation", "event_id", "senha"):
            assert proibido not in cru.lower()


# ========================================================= 9. ISOLAMENTO
class TestIsolamento:
    def test_modulo_nao_importa_orm(self) -> None:
        import inspect

        fonte = inspect.getsource(devin)
        for proibido in ("import sqlalchemy", "from sqlalchemy", "import repository"):
            assert proibido not in fonte

    def test_status_terminais_documentados(self) -> None:
        assert "exit" in devin.STATUS_TERMINAIS
        assert "error" in devin.STATUS_TERMINAIS
