"""Testes de produção do Resend: logging, variáveis e resiliência.

## Defeitos corrigidos em 29/11

### 1. `render.yaml` usava a variável errada

O `render.yaml` declarava `FLEXCURTAIL_RESEND_REMETENTE`, mas o campo em
`Settings` é `resend_from` — o pydantic-settings deriva
`FLEXCURTAIL_RESEND_FROM`. Com o nome antigo, o valor cadastrado no Render era
**ignorado** e o código caía no default `alertas@flexcurtail.local`.

### 2. O envio não deixava rastro

`resend.py` não tinha logging. Uma falha em produção era silenciosa.

## O que estes testes travam

- Todo desfecho passa por `_registrar`.
- O log **nunca** contém a API key, o e-mail completo ou o corpo.
- O nome da variável no `render.yaml` é o que o código realmente lê.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import pytest

from app.infrastructure.resend import (
    EstadoEnvio,
    ResendCliente,
    _dominio_de,
    _registrar,
    limpar_registro_de_envios,
)

CHAVE = "re-chave-de-teste-NAO-E-REAL-00000000"
RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _limpar_idempotencia():
    """Limpa o registro global de idempotencia entre testes.

    O registro vive em memoria do processo. Sem limpar, um teste que envia com
    a mesma chave herda `JA_ENVIADO` do anterior — e o estado observado nao e o
    do envio, o que produz assert enganoso.
    """
    limpar_registro_de_envios()
    yield
    limpar_registro_de_envios()


# ===================================================== logging do desfecho
class TestLoggingDeEnvio:
    """Todo envio precisa deixar rastro, sem dado sensível."""

    def test_sucesso_registra_info(self, caplog: pytest.LogCaptureFixture) -> None:
        t = TransporteFalso(200, {"id": "msg-abc"})
        c = ResendCliente(api_key=CHAVE, _transporte=t)

        with caplog.at_level(logging.INFO, logger="app.infrastructure.resend"):
            r = c.enviar(
                destinatario="operador@exemplo.com",
                assunto="Alerta",
                corpo_texto="corpo confidencial",
            )

        assert r.estado is EstadoEnvio.ENVIADO
        assert any("resend envio" in m for m in caplog.messages)
        assert any("estado=ENVIADO" in m for m in caplog.messages)

    def test_nao_configurado_registra_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        c = ResendCliente(api_key="", _transporte=TransporteFalso(200, {}))

        with caplog.at_level(logging.WARNING, logger="app.infrastructure.resend"):
            r = c.enviar(
                destinatario="a@b.com", assunto="x", corpo_texto="y"
            )

        assert r.estado is EstadoEnvio.NAO_CONFIGURADO
        recs = [x for x in caplog.records if "resend envio" in x.getMessage()]
        assert recs and recs[0].levelno == logging.WARNING

    def test_falha_de_provedor_registra_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        t = TransporteFalso(400, {"message": "dominio nao verificado"})
        c = ResendCliente(api_key=CHAVE, _transporte=t)

        with caplog.at_level(logging.ERROR, logger="app.infrastructure.resend"):
            r = c.enviar(destinatario="a@b.com", assunto="x", corpo_texto="y")

        assert r.estado is EstadoEnvio.FALHA_PROVEDOR
        recs = [x for x in caplog.records if "resend envio" in x.getMessage()]
        assert recs and recs[0].levelno == logging.ERROR

    def test_log_nunca_contem_api_key(self, caplog: pytest.LogCaptureFixture) -> None:
        """A chave não pode aparecer nem em falha, nem em sucesso."""
        for status in (200, 400, 500):
            for _ in range(3):  # 5xx retenta; o log só sai no fim
                pass
            t = TransporteFalso(status, {"erro": f"falha {status}"})
            c = ResendCliente(api_key=CHAVE, _transporte=t, max_tentativas=1)
            with caplog.at_level(logging.DEBUG, logger="app.infrastructure.resend"):
                c.enviar(destinatario="a@b.com", assunto="x", corpo_texto="y")

        tudo = "\n".join(caplog.messages)
        assert CHAVE not in tudo, "API key vazou no log"

    def test_log_nunca_contem_email_completo(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Só o domínio é registrado — o endereço é dado pessoal."""
        t = TransporteFalso(200, {"id": "m"})
        c = ResendCliente(api_key=CHAVE, _transporte=t)

        with caplog.at_level(logging.INFO, logger="app.infrastructure.resend"):
            c.enviar(
                destinatario="pessoa.real@exemplo.com",
                assunto="x",
                corpo_texto="y",
            )

        tudo = "\n".join(caplog.messages)
        assert "pessoa.real@" not in tudo, "e-mail completo vazou"
        assert "@exemplo.com" in tudo, "o domínio deveria aparecer"

    def test_log_nunca_contem_corpo(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        t = TransporteFalso(200, {"id": "m"})
        c = ResendCliente(api_key=CHAVE, _transporte=t)
        segredo_operacional = "conteudo-sensivel-do-alerta-12345"

        with caplog.at_level(logging.INFO, logger="app.infrastructure.resend"):
            c.enviar(
                destinatario="a@b.com",
                assunto="x",
                corpo_texto=segredo_operacional,
            )

        tudo = "\n".join(caplog.messages)
        assert segredo_operacional not in tudo, "corpo do e-mail vazou"

    def test_registrar_e_obrigatorio_para_todo_estado(self) -> None:
        """Chamar `_registrar` com qualquer estado não deve levantar."""
        from app.infrastructure.resend import ResultadoEnvio

        for estado in EstadoEnvio:
            _registrar(
                ResultadoEnvio(estado=estado, detalhe="x"),
                tipo="TESTE",
                destinatario="a@b.com",
            )

    def test_dominio_de_extrai_so_o_dominio(self) -> None:
        assert _dominio_de("fulano@exemplo.com") == "@exemplo.com"
        assert _dominio_de("FULANO@EXEMPLO.COM") == "@exemplo.com"
        assert _dominio_de("sem-arroba") == "(invalido)"
        assert _dominio_de("") == "(invalido)"


# ===================================================== variáveis no render
class TestVariaveisDeProducao:
    """O `render.yaml` precisa declarar o que o código lê, com o nome exato."""

    def test_render_declara_resend_from(self) -> None:
        """Era `..._REMETENTE` — nome que o pydantic-settings nunca lê."""
        bruto = (RAIZ / "render.yaml").read_text(encoding="utf-8")

        assert "FLEXCURTAIL_RESEND_FROM" in bruto, (
            "render.yaml precisa declarar FLEXCURTAIL_RESEND_FROM"
        )

    def test_render_nao_usa_nome_invalido(self) -> None:
        bruto = (RAIZ / "render.yaml").read_text(encoding="utf-8")
        assert "FLEXCURTAIL_RESEND_REMETENTE" not in bruto, (
            "nome antigo ainda presente: o valor seria ignorado"
        )

    @pytest.mark.parametrize(
        "campo",
        ["resend_api_key", "resend_from", "resend_webhook_secret"],
    )
    def test_render_declara_cada_campo(self, campo: str) -> None:

        esperado = f"FLEXCURTAIL_{campo.upper()}"
        bruto = (RAIZ / "render.yaml").read_text(encoding="utf-8")
        assert esperado in bruto, f"render.yaml nao declara {esperado}"

    def test_env_example_tem_os_mesmos_nomes(self) -> None:
        exemplo = (RAIZ / "backend" / ".env.example").read_text(encoding="utf-8")
        assert "FLEXCURTAIL_RESEND_API_KEY" in exemplo
        assert "FLEXCURTAIL_RESEND_FROM" in exemplo

    def test_settings_le_o_nome_correto(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Prova comportamental: a variável chega ao campo."""
        monkeypatch.setenv("FLEXCURTAIL_RESEND_FROM", "alertas@dominio-verificado.com")
        from app.core.config import Settings

        s = Settings(_env_file=None)  # type: ignore[call-arg]
        assert s.resend_from == "alertas@dominio-verificado.com"

    def test_default_e_local_e_documentado(self) -> None:
        """O default `.local` não entrega. Registrado como limitação."""
        from app.core.config import Settings

        s = Settings(_env_file=None)  # type: ignore[call-arg]
        assert s.resend_from == "alertas@flexcurtail.local"
        assert s.resend_from.endswith(".local")


# ===================================================== resiliência
class TestResiliencia:
    """O envio é operação secundária: falhar não pode derrubar nada."""

    @pytest.mark.parametrize("status", [400, 401, 403, 422, 429, 500, 502, 503])
    def test_nenhum_status_levanta(self, status: int) -> None:
        t = TransporteFalso(status, {"erro": "x"})
        c = ResendCliente(api_key=CHAVE, _transporte=t, max_tentativas=1)
        r = c.enviar(destinatario="a@b.com", assunto="x", corpo_texto="y")
        assert r.estado in {EstadoEnvio.FALHA_PROVEDOR, EstadoEnvio.LIMITE_EXCEDIDO}
        assert r.http_status == status

    def test_timeout_nao_levanta(self) -> None:
        class Estoura:
            def post(self, *_: Any, **__: Any) -> Any:
                raise TimeoutError("estourou")

        c = ResendCliente(api_key=CHAVE, _transporte=Estoura(), max_tentativas=1)
        r = c.enviar(destinatario="a@b.com", assunto="x", corpo_texto="y")
        assert r.estado is EstadoEnvio.FALHA_REDE

    def test_falha_de_conexao_nao_levanta(self) -> None:
        class SemRede:
            def post(self, *_: Any, **__: Any) -> Any:
                raise ConnectionError("sem rede")

        c = ResendCliente(api_key=CHAVE, _transporte=SemRede(), max_tentativas=1)
        r = c.enviar(destinatario="a@b.com", assunto="x", corpo_texto="y")
        assert r.estado is EstadoEnvio.FALHA_REDE

    def test_tentativas_limitadas(self) -> None:
        t = TransporteFalso(500, {})
        c = ResendCliente(api_key=CHAVE, _transporte=t, max_tentativas=3)
        r = c.enviar(destinatario="a@b.com", assunto="x", corpo_texto="y")
        assert r.tentativas == 3
        assert t.chamadas == 3, "nao pode retentar alem do limite"

    def test_4xx_nao_retenta(self) -> None:
        """400 é erro de payload — repetir não adianta e gasta cota."""
        t = TransporteFalso(400, {})
        c = ResendCliente(api_key=CHAVE, _transporte=t, max_tentativas=3)
        c.enviar(destinatario="a@b.com", assunto="x", corpo_texto="y")
        assert t.chamadas == 1

    def test_sem_chave_nao_toca_a_rede(self) -> None:
        t = TransporteFalso(200, {})
        c = ResendCliente(api_key="", _transporte=t)
        c.enviar(destinatario="a@b.com", assunto="x", corpo_texto="y")
        assert t.chamadas == 0


# ===================================================== apoio
class RespostaFalsa:
    """Imita `httpx.Response` para o que o cliente le."""

    def __init__(self, status: int, corpo: dict[str, Any]) -> None:
        self.status_code = status
        self._corpo = corpo
        self.text = str(corpo)
        self.headers: dict[str, str] = {}

    def json(self) -> dict[str, Any]:
        return self._corpo


class TransporteFalso:
    """Transporte que não sai da máquina."""

    def __init__(self, status: int, corpo: dict[str, Any]) -> None:
        self.status = status
        self.corpo = corpo
        self.chamadas = 0

    def post(self, *_: Any, **__: Any) -> Any:
        self.chamadas += 1
        return RespostaFalsa(self.status, self.corpo)


class TestSemSegredoNoCodigo:
    """Nenhuma credencial real pode estar no repositório."""

    def test_nenhuma_chave_resend_em_arquivos(self) -> None:
        padrao = re.compile(r"re_[A-Za-z0-9]{20,}")
        suspeitos: list[str] = []
        for caminho in RAIZ.rglob("*.py"):
            if any(p in caminho.parts for p in (".venv", "node_modules", "__pycache__")):
                continue
            texto = caminho.read_text(encoding="utf-8", errors="ignore")
            if padrao.search(texto):
                suspeitos.append(caminho.name)
        assert not suspeitos, f"possivel chave no codigo: {suspeitos}"
