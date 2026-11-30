"""Testes adicionais do Devin: segurança de segredos e desacoplamento.

Complementa `test_devin.py` (contrato v3). Aqui o foco é:
  - a chave nunca aparece em mensagem de erro;
  - o módulo não acessa banco nem envia dados sensíveis;
  - a ausência de credencial não quebra nada.
"""

from __future__ import annotations

import inspect

from app.infrastructure import devin as mod

CHAVE_FALSA = "cog_teste_NAO_E_CHAVE_REAL_000000000000"


class TestSegurancaDeSegredo:
    def test_chave_nao_aparece_na_fonte(self) -> None:
        fonte = inspect.getsource(mod)
        assert CHAVE_FALSA not in fonte

    def test_mensagem_de_erro_nao_contem_chave(self, monkeypatch) -> None:
        """Se a API devolver a chave na resposta, ela não pode vazar."""

        class Resp:
            status_code = 400
            text = f"chave invalida: {CHAVE_FALSA}"

            def json(self) -> dict:
                return {"detail": f"chave invalida: {CHAVE_FALSA}"}

        class ClienteFalso:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return None

            def post(self, *a, **k):
                return Resp()

        class Settings:
            devin_configurado = True
            devin_org_id = "org-teste-nao-real"
            devin_api_key = type(
                "S", (), {"get_secret_value": staticmethod(lambda: CHAVE_FALSA)}
            )()

        monkeypatch.setattr(mod, "get_settings", lambda: Settings())
        monkeypatch.setattr(mod.httpx, "Client", lambda **k: ClienteFalso())

        r = mod.criar_sessao(prompt="investigar falha")
        assert CHAVE_FALSA not in r.detalhe, "a chave vazou na mensagem de erro"

    def test_falha_de_rede_nao_contem_chave(self, monkeypatch) -> None:
        import httpx

        class ClienteFalso:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return None

            def post(self, *a, **k):
                raise httpx.ConnectError(f"falhou com {CHAVE_FALSA}")

        class Settings:
            devin_configurado = True
            devin_org_id = "org-teste-nao-real"
            devin_api_key = type(
                "S", (), {"get_secret_value": staticmethod(lambda: CHAVE_FALSA)}
            )()

        monkeypatch.setattr(mod, "get_settings", lambda: Settings())
        monkeypatch.setattr(mod.httpx, "Client", lambda **k: ClienteFalso())

        r = mod.criar_sessao(prompt="investigar")
        assert CHAVE_FALSA not in r.detalhe


class TestDesacoplamento:
    def test_modulo_nao_acessa_banco(self) -> None:
        """Não importa sessão do SQLAlchemy nem escreve.

        Nota: `session_id` do Devin é campo da API, não ORM — por isso a
        verificação é por import/escrita, não pela palavra.
        """
        fonte = inspect.getsource(mod)
        for termo in (
            "from sqlalchemy",
            "session.add",
            "session.execute",
            "session.commit",
            "from app.core.db",
        ):
            assert termo not in fonte, f"devin.py nao deve acessar banco: {termo}"

    def test_modulo_nao_importa_orm(self) -> None:
        fonte = inspect.getsource(mod)
        assert "from app.persistence" not in fonte
        assert "from app.core.db" not in fonte

    def test_nao_envia_dados_do_banco_no_payload(self) -> None:
        """O payload só carrega campos documentados do contrato v3.

        `idempotent` saiu: era campo de v1 e não existe em v3. Manter o teste
        com ele esconderia a migração incompleta.
        """
        payload = mod._montar_payload(
            prompt="investigar falha de ingestao",
            titulo="Apoio",
            tags=["flexcurtail"],
            max_acu_limit=5,
        )
        assert set(payload) <= {"prompt", "title", "tags", "max_acu_limit"}
        assert "idempotent" not in payload, "campo de v1 nao existe em v3"
        assert "create_as_user_id" not in payload, "sem impersonacao"
        assert "repos" not in payload, "sem GitHub"
        assert "db" not in str(payload).lower()
        assert "password" not in str(payload).lower()
        assert "token" not in str(payload).lower()

    def test_sem_credencial_nao_chama_rede(self, monkeypatch) -> None:
        class Settings:
            devin_configurado = False
            devin_org_id = "org-teste-nao-real"

        monkeypatch.setattr(mod, "get_settings", lambda: Settings())
        r = mod.criar_sessao(prompt="x")
        assert r.configurada is False
        assert r.criada is False
        assert "ausente" in r.detalhe.lower()

    def test_prompt_vazio_nao_chama_api(self, monkeypatch) -> None:
        class Settings:
            devin_configurado = True
            devin_org_id = "org-teste-nao-real"
            devin_api_key = type(
                "S", (), {"get_secret_value": staticmethod(lambda: CHAVE_FALSA)}
            )()

        monkeypatch.setattr(mod, "get_settings", lambda: Settings())
        r = mod.criar_sessao(prompt="   ")
        assert r.criada is False
        assert "vazio" in r.detalhe.lower()


class TestVersaoDocumentada:
    def test_usa_v3(self) -> None:
        """v1 é a versão que responde (v3/organizations/sessions deu 404)."""
        assert mod.VERSAO_API == "v3"

    def test_base_url_oficial(self) -> None:
        assert mod.DEVIN_BASE == "https://api.devin.ai"

    def test_endpoint_de_sessao_documentado(self) -> None:
        fonte = inspect.getsource(mod)
        assert "/v1/sessions" in fonte
