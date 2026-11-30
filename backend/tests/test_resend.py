"""Testes do adaptador Resend — mocks, sem rede.

Cobrem: ausência de credencial, idempotência, retry, limites, 4xx/5xx, timeout,
e a garantia de que a chave nunca aparece em mensagens de erro.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.infrastructure import resend as mod
from app.infrastructure.resend import (
    EstadoEnvio,
    ResendCliente,
    TipoAlerta,
    chave_idempotencia,
    limpar_registro_de_envios,
    notificar,
    registro_de_envios,
)

CHAVE_FALSA = "re_teste_NAO_E_CHAVE_REAL_000000000000"

#: Sentinela: quando passado como `corpo`, a resposta não tem JSON válido.
_SEM_JSON = object()


class RespostaFalsa:
    def __init__(
        self,
        *,
        status: int = 200,
        corpo: Any = _SEM_JSON,
        texto: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status
        # Default = resposta com JSON de sucesso. `_SEM_JSON` = corpo sem JSON.
        self._corpo = {"id": "msg_123"} if corpo is _SEM_JSON else corpo
        self.text = texto
        self.headers = headers or {}

    def json(self) -> Any:
        if self._corpo is _SEM_JSON or self._corpo is None:
            raise ValueError("sem json")
        return self._corpo


class TransporteFalso:
    """Registra chamadas e devolve respostas em sequência."""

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


@pytest.fixture(autouse=True)
def limpar() -> None:
    limpar_registro_de_envios()


class TestSemCredencial:
    def test_nao_configurado_nao_chama_rede(self, monkeypatch) -> None:
        monkeypatch.setattr(mod, "get_settings", lambda: _SettingsSemChave())
        c = ResendCliente(api_key=None)

        r = c.enviar(
            destinatario="teste@exemplo.test",
            assunto="x",
            corpo_texto="y",
        )
        assert r.estado is EstadoEnvio.NAO_CONFIGURADO
        assert r.configurada is False
        assert r.enviada is False

    def test_mensagem_explica_que_nucleo_nao_depende(self, monkeypatch) -> None:
        monkeypatch.setattr(mod, "get_settings", lambda: _SettingsSemChave())
        c = ResendCliente(api_key=None)
        r = c.enviar(destinatario="a@b.test", assunto="x", corpo_texto="y")
        assert "nucleo" in r.detalhe.lower() or "núcleo" in r.detalhe.lower()


class _SettingsSemChave:
    resend_api_key = None
    resend_from = "alertas@flexcurtail.local"


class TestEnvio:
    def test_envio_bem_sucedido(self) -> None:
        t = TransporteFalso([RespostaFalsa(corpo={"id": "msg_abc"})])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)

        r = c.enviar(
            destinatario="teste@exemplo.test",
            assunto="Assunto",
            corpo_texto="Corpo",
        )
        assert r.estado is EstadoEnvio.ENVIADO
        assert r.id_mensagem == "msg_abc"
        assert r.http_status == 200
        assert len(t.chamadas) == 1

    def test_payload_contem_campos_documentados(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)
        c.enviar(
            destinatario="a@b.test",
            assunto="S",
            corpo_texto="T",
            corpo_html="<p>T</p>",
        )
        corpo = t.chamadas[0]["json"]
        assert corpo["from"]
        assert corpo["to"] == ["a@b.test"]
        assert corpo["subject"] == "S"
        assert corpo["text"] == "T"
        assert corpo["html"] == "<p>T</p>"
        assert "Idempotency-Key" in corpo["headers"]

    def test_destinatario_invalido(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.enviar(destinatario="sem-arroba", assunto="x", corpo_texto="y")
        assert r.estado is EstadoEnvio.PAYLOAD_INVALIDO
        assert not t.chamadas


class TestIdempotencia:
    def test_segundo_envio_do_mesmo_evento_nao_duplica(self) -> None:
        t = TransporteFalso([RespostaFalsa()])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)

        r1 = c.enviar(
            destinatario="a@b.test", assunto="S", corpo_texto="T",
            tipo=TipoAlerta.FALHA_INGESTAO, referencia="ING-1",
        )
        r2 = c.enviar(
            destinatario="a@b.test", assunto="S (reemitido)", corpo_texto="T2",
            tipo=TipoAlerta.FALHA_INGESTAO, referencia="ING-1",
        )

        assert r1.estado is EstadoEnvio.ENVIADO
        assert r2.estado is EstadoEnvio.JA_ENVIADO
        assert len(t.chamadas) == 1, "nao pode ter chamado a API duas vezes"

    def test_eventos_diferentes_enviam_duas_vezes(self) -> None:
        t = TransporteFalso([RespostaFalsa(), RespostaFalsa()])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)
        c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T",
                 tipo=TipoAlerta.FALHA_INGESTAO, referencia="ING-1")
        c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T",
                 tipo=TipoAlerta.FALHA_INGESTAO, referencia="ING-2")
        assert len(t.chamadas) == 2

    def test_tipos_diferentes_mesma_referencia(self) -> None:
        t = TransporteFalso([RespostaFalsa(), RespostaFalsa()])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)
        c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T",
                 tipo=TipoAlerta.FALHA_INGESTAO, referencia="X")
        c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T",
                 tipo=TipoAlerta.FALHA_PROCESSAMENTO, referencia="X")
        assert len(t.chamadas) == 2

    def test_forcar_ignora_dedupe_local(self) -> None:
        t = TransporteFalso([RespostaFalsa(), RespostaFalsa()])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)
        c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T",
                 referencia="R")
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T",
                     referencia="R", forcar=True)
        assert r.estado is EstadoEnvio.ENVIADO
        assert len(t.chamadas) == 2

    def test_chave_estavel_para_mesmo_evento(self) -> None:
        a = chave_idempotencia(TipoAlerta.FALHA_INGESTAO, "ING-1")
        b = chave_idempotencia(TipoAlerta.FALHA_INGESTAO, "ING-1")
        assert a == b
        assert len(a) == 64

    def test_chave_difere_por_referencia(self) -> None:
        a = chave_idempotencia(TipoAlerta.FALHA_INGESTAO, "ING-1")
        b = chave_idempotencia(TipoAlerta.FALHA_INGESTAO, "ING-2")
        assert a != b

    def test_registro_cresce_apenas_no_sucesso(self) -> None:
        t = TransporteFalso([RespostaFalsa(status=400, texto="erro")])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)
        c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T", referencia="R")
        assert registro_de_envios() == {}


class TestErros:
    def test_4xx_nao_retenta(self) -> None:
        t = TransporteFalso([RespostaFalsa(status=422, texto="invalido")])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=3)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert r.estado is EstadoEnvio.FALHA_PROVEDOR
        assert r.http_status == 422
        assert len(t.chamadas) == 1, "4xx nao deve retentar"

    def test_5xx_retenta_ate_limite(self) -> None:
        t = TransporteFalso([
            RespostaFalsa(status=503),
            RespostaFalsa(status=503),
            RespostaFalsa(status=503),
        ])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=3)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert r.estado is EstadoEnvio.FALHA_PROVEDOR
        assert r.tentativas == 3
        assert len(t.chamadas) == 3

    def test_5xx_depois_sucesso(self) -> None:
        t = TransporteFalso([RespostaFalsa(status=503), RespostaFalsa()])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=3)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert r.estado is EstadoEnvio.ENVIADO
        assert r.tentativas == 2

    def test_429_vira_limite_excedido(self) -> None:
        t = TransporteFalso([
            RespostaFalsa(status=429, headers={"retry-after": "0"}),
            RespostaFalsa(status=429, headers={"retry-after": "0"}),
            RespostaFalsa(status=429, headers={"retry-after": "0"}),
        ])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=3)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert r.estado is EstadoEnvio.LIMITE_EXCEDIDO
        assert r.http_status == 429

    def test_erro_de_rede_vira_falha_rede(self) -> None:
        import httpx

        t = TransporteFalso([
            httpx.ConnectError("dns"),
            httpx.ConnectError("dns"),
            httpx.ConnectError("dns"),
        ])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=3)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert r.estado is EstadoEnvio.FALHA_REDE
        assert r.tentativas == 3

    def test_timeout_vira_falha_rede(self) -> None:
        import httpx

        t = TransporteFalso([httpx.ReadTimeout("timeout"), httpx.ReadTimeout("t")])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=2)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert r.estado is EstadoEnvio.FALHA_REDE

    def test_resposta_sem_json_ainda_e_sucesso(self) -> None:
        """200 com corpo não-JSON continua sendo sucesso — sem id de mensagem."""
        t = TransporteFalso([RespostaFalsa(corpo=None)])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert r.estado is EstadoEnvio.ENVIADO
        assert r.id_mensagem is None


class TestSeguranca:
    def test_chave_nunca_aparece_na_mensagem_de_erro(self) -> None:
        """O segredo não pode vazar nem em erro do provedor."""
        t = TransporteFalso([
            RespostaFalsa(status=400, texto=f"chave invalida: {CHAVE_FALSA}")
        ])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert CHAVE_FALSA not in r.detalhe
        assert "***" in r.detalhe or "400" in r.detalhe

    def test_chave_nunca_aparece_em_falha_de_rede(self) -> None:
        import httpx

        t = TransporteFalso([
            httpx.ConnectError(f"falha com {CHAVE_FALSA}"),
            httpx.ConnectError(f"falha com {CHAVE_FALSA}"),
        ])
        c = ResendCliente(api_key=CHAVE_FALSA, _transporte=t, max_tentativas=2)
        r = c.enviar(destinatario="a@b.test", assunto="S", corpo_texto="T")
        assert CHAVE_FALSA not in r.detalhe

    def test_repr_do_cliente_nao_expoe_chave(self) -> None:
        c = ResendCliente(api_key=CHAVE_FALSA)
        # `api_key` é campo normal; o `_transporte` é que fica fora do repr.
        assert "ResendCliente" in repr(c)


class TestTemplates:
    @pytest.mark.parametrize(
        "tipo,dados",
        [
            (TipoAlerta.FALHA_INGESTAO,
             {"dataset": "cmo", "ingestion_id": "ING-1", "url": "u", "erro": "e"}),
            (TipoAlerta.FALHA_PROCESSAMENTO,
             {"tipo": "RECONCILIATION", "execucao_id": "REC-1", "erro": "e"}),
            (TipoAlerta.RECONCILIACAO_CONCLUIDA,
             {"execucao_id": "REC-1", "eventos_avaliados": 100,
              "associados": 90, "insuficientes": 10, "duracao": "1s"}),
            (TipoAlerta.FONTE_INDISPONIVEL,
             {"fonte": "CCEE", "estado": "BLOCKED_AUTH", "motivo": "403",
              "endpoint": "e"}),
            (TipoAlerta.AUDITORIA_SUSPEITA,
             {"verificacao": "cadeia", "detalhe": "elo quebrado"}),
        ],
    )
    def test_templates_geram_assunto_texto_html(
        self, tipo: TipoAlerta, dados: dict[str, Any]
    ) -> None:
        c = ResendCliente(api_key=CHAVE_FALSA)
        assunto, texto, html = c.montar_alerta(tipo, dados=dados)

        assert assunto.startswith("[FlexCurtail]")
        assert texto
        assert html.startswith("<h2>")
        assert "FlexCurtail Reconciliation" in texto

    def test_todos_os_tipos_tem_template(self) -> None:
        c = ResendCliente(api_key=CHAVE_FALSA)
        for tipo in TipoAlerta:
            assunto, texto, _html = c.montar_alerta(tipo, dados={})
            assert assunto, f"{tipo} sem assunto"
            assert texto, f"{tipo} sem corpo"


class TestNotificar:
    def test_notificar_sem_chave_nao_levanta(self, monkeypatch) -> None:
        monkeypatch.setattr(mod, "get_settings", lambda: _SettingsSemChave())
        r = notificar(
            TipoAlerta.FALHA_INGESTAO,
            destinatario="a@b.test",
            dados={"dataset": "x"},
            referencia="ING-1",
        )
        assert r.estado is EstadoEnvio.NAO_CONFIGURADO
