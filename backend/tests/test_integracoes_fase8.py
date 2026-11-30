"""Testes do Firecrawl search e dos webhooks do Resend.

Cobrem as duas lacunas identificadas na inspeção: a Fase 7 entregou `scrape`
e envio de e-mail, mas não busca nem recebimento de eventos.

Nenhum teste faz chamada real.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from app.infrastructure.firecrawl import (
    MAX_CARACTERES_CONSULTA,
    MAX_RESULTADOS_BUSCA,
    CandidatoBusca,
    EstadoColeta,
    FirecrawlCliente,
)
from app.infrastructure.resend_webhooks import (
    EstadoWebhook,
    TipoEventoWebhook,
    interpretar_evento,
    validar_e_interpretar,
    verificar_assinatura,
)

CHAVE_FALSA = "fc-chave-ficticia-nao-real"
SEGREDO_WHSEC = "whsec_" + base64.b64encode(b"segredo-de-teste-32-bytes-aqui!!").decode()


# --------------------------------------------------------------------- dublês
class RespostaFalsa:
    def __init__(self, corpo: Any, status: int = 200):
        self.status_code = status
        self._corpo = corpo
        self.text = json.dumps(corpo) if not isinstance(corpo, str) else corpo

    def json(self) -> Any:
        if isinstance(self._corpo, str):
            raise ValueError("nao e json")
        return self._corpo


class TransporteFalso:
    def __init__(self, resposta: Any) -> None:
        self.resposta = resposta
        self.chamadas: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> Any:
        self.chamadas.append({"url": url, **kwargs})
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self.resposta


def _cliente(resposta: Any) -> tuple[FirecrawlCliente, TransporteFalso]:
    t = TransporteFalso(resposta)
    c = FirecrawlCliente(
        api_key=CHAVE_FALSA, timeout=5.0, max_tentativas=1, _transporte=t
    )
    return c, t


# ============================================== FIRECRAWL SEARCH
class TestFirecrawlBusca:
    def test_busca_retorna_candidatos(self) -> None:
        c, t = _cliente(
            RespostaFalsa(
                {
                    "success": True,
                    "data": {
                        "web": [
                            {
                                "url": "https://www.aneel.gov.br/noticia",
                                "title": "Restrição de operação",
                                "description": "Comunicado sobre restrição.",
                            }
                        ]
                    },
                }
            )
        )
        r = c.buscar("restricao de operacao")
        assert r.estado == EstadoColeta.COLETADO
        assert len(r.resultados) == 1
        assert r.resultados[0].url == "https://www.aneel.gov.br/noticia"
        assert r.resultados[0].titulo == "Restrição de operação"
        assert len(t.chamadas) == 1

    def test_candidato_nunca_e_confiavel(self) -> None:
        """Resultado de busca não é dado coletado."""
        cand = CandidatoBusca(url="https://x.com/a", titulo="t")
        assert cand.confiavel is False
        artefato = cand.para_artefato_externo()
        assert artefato["confiavel"] is False
        assert artefato["pode_ingerir"] is False

    def test_endpoint_de_busca_correto(self) -> None:
        c, t = _cliente(RespostaFalsa({"success": True, "data": {"web": []}}))
        c.buscar("teste")
        assert t.chamadas[0]["url"].endswith("/v2/search"), (
            "busca deve usar /v2/search, nao /v2/scrape"
        )

    def test_busca_vazia_rejeitada(self) -> None:
        c, t = _cliente(RespostaFalsa({"success": True, "data": {"web": []}}))
        r = c.buscar("   ")
        assert r.estado == EstadoColeta.URL_INVALIDA
        assert len(t.chamadas) == 0

    def test_consulta_longa_rejeitada(self) -> None:
        c, t = _cliente(RespostaFalsa({"success": True, "data": {"web": []}}))
        r = c.buscar("x" * (MAX_CARACTERES_CONSULTA + 1))
        assert r.estado == EstadoColeta.URL_INVALIDA
        assert len(t.chamadas) == 0

    def test_sem_chave_nao_chama(self) -> None:
        t = TransporteFalso(RespostaFalsa({"success": True}))
        c = FirecrawlCliente(api_key="", _transporte=t)
        r = c.buscar("teste")
        assert r.estado == EstadoColeta.NAO_CONFIGURADO
        assert len(t.chamadas) == 0

    def test_limite_de_resultados_respeitado(self) -> None:
        c, _t = _cliente(
            RespostaFalsa(
                {
                    "success": True,
                    "data": {
                        "web": [
                            {"url": f"https://x.com/{i}", "title": f"t{i}"}
                            for i in range(MAX_RESULTADOS_BUSCA + 5)
                        ]
                    },
                }
            )
        )
        r = c.buscar("teste", limite=100)
        assert len(r.resultados) <= MAX_RESULTADOS_BUSCA

    def test_busca_sem_resultados_e_vazio_nao_falha(self) -> None:
        """Ausência de resultado é resultado, não erro."""
        c, _t = _cliente(RespostaFalsa({"success": True, "data": {"web": []}}))
        r = c.buscar("termo raro")
        assert r.estado == EstadoColeta.VAZIO
        assert r.resultados == []
        assert r.encontrou is False

    def test_429_limite_excedido(self) -> None:
        c, _t = _cliente(RespostaFalsa({"error": "rate"}, status=429))
        r = c.buscar("teste")
        assert r.estado == EstadoColeta.LIMITE_EXCEDIDO

    def test_401_falha_provedor(self) -> None:
        c, _t = _cliente(RespostaFalsa({"error": "unauthorized"}, status=401))
        r = c.buscar("teste")
        assert r.estado == EstadoColeta.FALHA_PROVEDOR

    def test_erro_de_rede(self) -> None:
        import httpx

        c, _t = _cliente(httpx.ConnectError("dns"))
        r = c.buscar("teste")
        assert r.estado == EstadoColeta.FALHA_REDE

    def test_resposta_nao_json(self) -> None:
        c, _t = _cliente(RespostaFalsa("<html>erro</html>"))
        r = c.buscar("teste")
        assert r.estado == EstadoColeta.RESPOSTA_INVALIDA

    def test_success_false(self) -> None:
        c, _t = _cliente(RespostaFalsa({"success": False, "error": "quota"}))
        r = c.buscar("teste")
        assert r.estado == EstadoColeta.FALHA_PROVEDOR
        assert "quota" in r.detalhe

    def test_aceita_data_como_lista(self) -> None:
        """Compatibilidade: v1 devolvia `data` como lista."""
        c, _t = _cliente(
            RespostaFalsa(
                {"success": True, "data": [{"url": "https://x.com/a", "title": "t"}]}
            )
        )
        r = c.buscar("teste")
        assert len(r.resultados) == 1

    def test_url_invalida_marcada(self) -> None:
        c, _t = _cliente(
            RespostaFalsa(
                {
                    "success": True,
                    "data": {
                        "web": [
                            {"url": "http://127.0.0.1/admin", "title": "ssrf"},
                            {"url": "https://ok.com/a", "title": "ok"},
                        ]
                    },
                }
            )
        )
        r = c.buscar("teste")
        por_url = {x.url: x for x in r.resultados}
        assert por_url["http://127.0.0.1/admin"].url_valida is False
        assert por_url["https://ok.com/a"].url_valida is True

    def test_item_sem_url_ignorado(self) -> None:
        c, _t = _cliente(
            RespostaFalsa(
                {"success": True, "data": {"web": [{"title": "sem url"}, "lixo"]}}
            )
        )
        r = c.buscar("teste")
        assert r.resultados == []
        assert r.estado == EstadoColeta.VAZIO


# ============================================== RESEND WEBHOOKS — assinatura
def _assinar(
    corpo: bytes, *, svix_id: str = "msg_1", timestamp: int | None = None,
    segredo: str = SEGREDO_WHSEC,
) -> tuple[str, str, str]:
    ts = timestamp if timestamp is not None else int(time.time())
    chave = base64.b64decode(segredo.replace("whsec_", "") + "=" * (-len(segredo.replace("whsec_", "")) % 4))
    mensagem = f"{svix_id}.{ts}.".encode() + corpo
    assinatura = base64.b64encode(hmac.new(chave, mensagem, hashlib.sha256).digest()).decode()
    return svix_id, str(ts), f"v1,{assinatura}"


class TestAssinatura:
    def test_assinatura_valida(self) -> None:
        corpo = b'{"type":"email.delivered","data":{"email_id":"e1"}}'
        sid, ts, sig = _assinar(corpo)
        r = verificar_assinatura(
            corpo=corpo, svix_id=sid, svix_timestamp=ts,
            svix_signature=sig, segredo=SEGREDO_WHSEC,
        )
        assert r.estado == EstadoWebhook.VALIDO

    def test_assinatura_errada_rejeitada(self) -> None:
        corpo = b'{"type":"email.delivered"}'
        _sid, ts, _sig = _assinar(corpo)
        falsa = base64.b64encode(b"x" * 32).decode()
        r = verificar_assinatura(
            corpo=corpo, svix_id="msg_1", svix_timestamp=ts,
            svix_signature=f"v1,{falsa}", segredo=SEGREDO_WHSEC,
        )
        assert r.estado == EstadoWebhook.ASSINATURA_INVALIDA

    def test_corpo_adulterado_rejeitado(self) -> None:
        """Assinatura cobre os bytes; mudar 1 byte invalida."""
        corpo = b'{"type":"email.delivered","data":{"x":1}}'
        sid, ts, sig = _assinar(corpo)
        adulterado = corpo.replace(b"1", b"2")
        r = verificar_assinatura(
            corpo=adulterado, svix_id=sid, svix_timestamp=ts,
            svix_signature=sig, segredo=SEGREDO_WHSEC,
        )
        assert r.estado == EstadoWebhook.ASSINATURA_INVALIDA

    def test_sem_segredo_nao_aceita(self) -> None:
        corpo = b"{}"
        sid, ts, sig = _assinar(corpo)
        r = verificar_assinatura(
            corpo=corpo, svix_id=sid, svix_timestamp=ts,
            svix_signature=sig, segredo="",
        )
        assert r.estado == EstadoWebhook.SEM_SEGREDO
        assert not r.valido

    def test_sem_cabecalhos(self) -> None:
        r = verificar_assinatura(
            corpo=b"{}", svix_id=None, svix_timestamp=None,
            svix_signature=None, segredo=SEGREDO_WHSEC,
        )
        assert r.estado == EstadoWebhook.SEM_CABECALHOS

    def test_timestamp_antigo_rejeitado(self) -> None:
        """Anti-replay: payload capturado não vale para sempre."""
        corpo = b'{"type":"email.delivered"}'
        antigo = int(time.time()) - 3600
        sid, ts, sig = _assinar(corpo, timestamp=antigo)
        r = verificar_assinatura(
            corpo=corpo, svix_id=sid, svix_timestamp=ts,
            svix_signature=sig, segredo=SEGREDO_WHSEC,
            tolerancia_segundos=300,
        )
        assert r.estado == EstadoWebhook.TIMESTAMP_FORA_DA_JANELA

    def test_timestamp_futuro_rejeitado(self) -> None:
        corpo = b'{"type":"email.delivered"}'
        futuro = int(time.time()) + 3600
        sid, ts, sig = _assinar(corpo, timestamp=futuro)
        r = verificar_assinatura(
            corpo=corpo, svix_id=sid, svix_timestamp=ts,
            svix_signature=sig, segredo=SEGREDO_WHSEC,
            tolerancia_segundos=300,
        )
        assert r.estado == EstadoWebhook.TIMESTAMP_FORA_DA_JANELA

    def test_multiplas_assinaturas_uma_confere(self) -> None:
        """`svix-signature` pode trazer várias; basta uma correta."""
        corpo = b'{"type":"email.delivered"}'
        sid, ts, sig = _assinar(corpo)
        combinado = f"v1,{base64.b64encode(b'lixo'*8).decode()} {sig}"
        r = verificar_assinatura(
            corpo=corpo, svix_id=sid, svix_timestamp=ts,
            svix_signature=combinado, segredo=SEGREDO_WHSEC,
        )
        assert r.estado == EstadoWebhook.VALIDO

    def test_corpo_como_str_rejeitado(self) -> None:
        """JSON re-serializado quebra a assinatura; exigimos bytes."""
        r = verificar_assinatura(
            corpo='{"type":"x"}',  # type: ignore[arg-type]
            svix_id="a", svix_timestamp=str(int(time.time())),
            svix_signature="v1,abc", segredo=SEGREDO_WHSEC,
        )
        assert r.estado == EstadoWebhook.CORPO_INVALIDO


# ============================================== RESEND WEBHOOKS — interpretação
class TestInterpretacao:
    def _payload(self, tipo: str, **dados: Any) -> bytes:
        return json.dumps(
            {"type": tipo, "created_at": "2026-01-01T00:00:00Z", "data": dados}
        ).encode()

    def test_extrai_campos(self) -> None:
        corpo = self._payload(
            "email.delivered", email_id="e1", to=["a@x.com"],
            **{"from": "alertas@flexcurtail.local"},
        )
        ev = interpretar_evento(corpo)
        assert ev.tipo == "email.delivered"
        assert ev.id_mensagem == "e1"
        assert ev.destinatarios == ["a@x.com"]
        assert ev.remetente == "alertas@flexcurtail.local"

    def test_evento_de_falha_reconhecido(self) -> None:
        ev = interpretar_evento(self._payload("email.bounced", email_id="e2"))
        assert ev.eh_falha is True

    def test_evento_de_sucesso_nao_e_falha(self) -> None:
        ev = interpretar_evento(self._payload("email.delivered", email_id="e"))
        assert ev.eh_falha is False

    def test_evento_desconhecido_nao_e_falha(self) -> None:
        """Desconhecido é aceito mas não dispara ação."""
        ev = interpretar_evento(self._payload("email.tipo_novo", email_id="e"))
        assert ev.conhecido is False
        assert ev.eh_falha is False

    def test_payload_invalido_nao_quebra(self) -> None:
        ev = interpretar_evento(b"nao e json")
        assert ev.tipo == ""

    def test_to_como_string(self) -> None:
        ev = interpretar_evento(self._payload("email.sent", to="unico@x.com"))
        assert ev.destinatarios == ["unico@x.com"]

    def test_todos_os_tipos_de_falha(self) -> None:
        for tipo in (
            TipoEventoWebhook.EMAIL_BOUNCED,
            TipoEventoWebhook.EMAIL_FAILED,
            TipoEventoWebhook.EMAIL_COMPLAINED,
        ):
            ev = interpretar_evento(self._payload(tipo.value, email_id="e"))
            assert ev.eh_falha is True, f"{tipo} deveria ser falha"


class TestValidarEInterpretar:
    def test_valido_interpreta(self) -> None:
        corpo = json.dumps(
            {"type": "email.delivered", "data": {"email_id": "e1"}}
        ).encode()
        sid, ts, sig = _assinar(corpo)
        r = validar_e_interpretar(
            corpo=corpo, svix_id=sid, svix_timestamp=ts,
            svix_signature=sig, segredo=SEGREDO_WHSEC,
        )
        assert r.valido is True
        assert r.evento is not None
        assert r.evento.id_mensagem == "e1"

    def test_invalido_nao_interpreta(self) -> None:
        """Verificação antes do parse: payload forjado nunca é processado."""
        corpo = json.dumps({"type": "email.bounced"}).encode()
        r = validar_e_interpretar(
            corpo=corpo, svix_id="a", svix_timestamp=str(int(time.time())),
            svix_signature="v1,xxx", segredo=SEGREDO_WHSEC,
        )
        assert r.valido is False
        assert r.evento is None

    def test_sem_type_vira_corpo_invalido(self) -> None:
        corpo = b'{"data":{}}'
        sid, ts, sig = _assinar(corpo)
        r = validar_e_interpretar(
            corpo=corpo, svix_id=sid, svix_timestamp=ts,
            svix_signature=sig, segredo=SEGREDO_WHSEC,
        )
        assert r.estado == EstadoWebhook.CORPO_INVALIDO
