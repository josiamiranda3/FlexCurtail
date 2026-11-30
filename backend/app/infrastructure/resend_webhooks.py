"""Webhooks do Resend — recebimento e validação de autenticidade.

## Por que módulo separado de `resend.py`

`resend.py` **envia**. Este módulo **recebe**. São direções opostas com
requisitos opostos:

- Envio: chave de API, retry, idempotência.
- Recebimento: verificação de assinatura HMAC, janela de tolerância, corpo bruto.

Juntar os dois faria o módulo de envio carregar lógica criptográfica que ele
nunca usa.

## Assinatura Svix

O Resend usa Svix. O cabeçalho `svix-signature` é uma lista de assinaturas
separadas por espaço, cada uma no formato `v1,<base64>`. A mensagem assinada é:

```
{svix-id}.{svix-timestamp}.{corpo_bruto}
```

O segredo é base64 com prefixo `whsec_`.

## Corpo bruto é obrigatório

A assinatura é sobre os **bytes exatos** recebidos. Se o framework desserializar
o JSON e re-serializar, a assinatura quebra — chaves reordenadas, espaços
removidos, floats reformatados. Por isso `validar_e_interpretar` recebe
`bytes`, não `dict`.

## Janela de tolerância

Sem limite de tempo, um payload capturado vale para sempre. Com 5 minutos,
replay fora da janela é rejeitado. Esse é o padrão do Svix e não é negociável:
um webhook sem janela é uma porta aberta.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.core.config import get_settings

__all__ = [
    "EstadoWebhook",
    "TipoEventoWebhook",
    "EventoWebhook",
    "ResultadoWebhook",
    "AssinaturaInvalida",
    "verificar_assinatura",
    "interpretar_evento",
    "validar_e_interpretar",
    "TOLERANCIA_SEGUNDOS_PADRAO",
]

#: Janela de tolerância da assinatura, em segundos (padrão Svix: 5 min).
TOLERANCIA_SEGUNDOS_PADRAO = 300

#: Prefixo do segredo do Svix.
PREFIXO_SEGREDO = "whsec_"


class EstadoWebhook(StrEnum):
    """Resultado da verificação. Falha nunca vira 'evento aceito' silencioso."""

    VALIDO = "VALIDO"
    SEM_SEGREDO = "SEM_SEGREDO"
    SEM_CABECALHOS = "SEM_CABECALHOS"
    ASSINATURA_INVALIDA = "ASSINATURA_INVALIDA"
    TIMESTAMP_FORA_DA_JANELA = "TIMESTAMP_FORA_DA_JANELA"
    CORPO_INVALIDO = "CORPO_INVALIDO"


class TipoEventoWebhook(StrEnum):
    """Eventos do Resend que o FlexCurtail consome.

    A lista é fechada: evento desconhecido é aceito (assinatura válida) mas não
    dispara ação. Aceitar sem entender seria pior que ignorar.
    """

    EMAIL_SENT = "email.sent"
    EMAIL_DELIVERED = "email.delivered"
    EMAIL_DELIVERY_DELAYED = "email.delivery_delayed"
    EMAIL_BOUNCED = "email.bounced"
    EMAIL_COMPLAINED = "email.complained"
    EMAIL_OPENED = "email.opened"
    EMAIL_CLICKED = "email.clicked"
    EMAIL_FAILED = "email.failed"


#: Eventos que exigem atenção operacional: a entrega falhou.
EVENTOS_DE_FALHA = frozenset(
    {
        TipoEventoWebhook.EMAIL_BOUNCED,
        TipoEventoWebhook.EMAIL_FAILED,
        TipoEventoWebhook.EMAIL_COMPLAINED,
    }
)


class AssinaturaInvalida(Exception):
    """Assinatura não confere. Levantada em `validar_e_interpretar`."""


@dataclass
class EventoWebhook:
    """Evento interpretado."""

    tipo: str
    id_mensagem: str
    destinatarios: list[str] = field(default_factory=list)
    remetente: str = ""
    assunto: str = ""
    criado_em: str = ""
    dado_bruto: dict[str, Any] = field(default_factory=dict)

    @property
    def eh_falha(self) -> bool:
        """O evento indica que a entrega não aconteceu."""
        try:
            return TipoEventoWebhook(self.tipo) in EVENTOS_DE_FALHA
        except ValueError:
            return False

    @property
    def conhecido(self) -> bool:
        try:
            TipoEventoWebhook(self.tipo)
        except ValueError:
            return False
        return True


@dataclass
class ResultadoWebhook:
    """Resultado da validação."""

    estado: EstadoWebhook
    detalhe: str = ""
    evento: EventoWebhook | None = None

    @property
    def valido(self) -> bool:
        return self.estado == EstadoWebhook.VALIDO


def _segredo_bruto(segredo: str) -> bytes:
    """Decodifica o segredo do Svix (base64, com prefixo `whsec_`)."""
    limpo = segredo.strip()
    if limpo.startswith(PREFIXO_SEGREDO):
        limpo = limpo[len(PREFIXO_SEGREDO) :]
    # O Svix entrega a chave em base64 padrão; adicionamos o padding que
    # ferramentas costumam remover.
    padding = "=" * (-len(limpo) % 4)
    return base64.b64decode(limpo + padding)


def verificar_assinatura(
    *,
    corpo: bytes,
    svix_id: str | None,
    svix_timestamp: str | None,
    svix_signature: str | None,
    segredo: str,
    tolerancia_segundos: int = TOLERANCIA_SEGUNDOS_PADRAO,
    agora: int | None = None,
) -> ResultadoWebhook:
    """Valida a assinatura HMAC-SHA256 do Svix.

    Não levanta exceção: devolve estado. O chamador decide se rejeita.
    """
    if not segredo or not segredo.strip():
        return ResultadoWebhook(
            estado=EstadoWebhook.SEM_SEGREDO,
            detalhe=(
                "FLEXCURTAIL_RESEND_WEBHOOK_SECRET ausente: impossivel validar "
                "autenticidade. Nenhum evento e aceito."
            ),
        )

    if not svix_id or not svix_timestamp or not svix_signature:
        return ResultadoWebhook(
            estado=EstadoWebhook.SEM_CABECALHOS,
            detalhe="cabecalhos svix-id, svix-timestamp e svix-signature sao obrigatorios",
        )

    try:
        timestamp = int(svix_timestamp)
    except ValueError:
        return ResultadoWebhook(
            estado=EstadoWebhook.SEM_CABECALHOS,
            detalhe="svix-timestamp nao e inteiro",
        )

    # --- Janela de tolerância (anti-replay)
    referencia = agora if agora is not None else int(time.time())
    if tolerancia_segundos > 0 and abs(referencia - timestamp) > tolerancia_segundos:
        return ResultadoWebhook(
            estado=EstadoWebhook.TIMESTAMP_FORA_DA_JANELA,
            detalhe=(
                f"timestamp {timestamp} fora da janela de "
                f"{tolerancia_segundos}s (agora {referencia})"
            ),
        )

    # --- Mensagem assinada: {id}.{timestamp}.{corpo}
    if not isinstance(corpo, (bytes, bytearray)):
        return ResultadoWebhook(
            estado=EstadoWebhook.CORPO_INVALIDO,
            detalhe="corpo deve ser bytes; JSON re-serializado quebra a assinatura",
        )

    mensagem = b".".join(
        [svix_id.encode("utf-8"), svix_timestamp.encode("utf-8"), bytes(corpo)]
    )

    try:
        chave = _segredo_bruto(segredo)
    except Exception:  # noqa: BLE001
        return ResultadoWebhook(
            estado=EstadoWebhook.SEM_SEGREDO,
            detalhe="segredo nao esta em base64 valido",
        )

    esperado = base64.b64encode(
        hmac.new(chave, mensagem, hashlib.sha256).digest()
    ).decode("ascii")

    # `svix-signature` pode trazer várias assinaturas separadas por espaço:
    # "v1,abc v1,def". Basta uma conferir.
    for parte in svix_signature.split():
        if "," not in parte:
            continue
        versao, _, valor = parte.partition(",")
        if versao.strip() != "v1":
            continue
        # `compare_digest` evita timing attack.
        if hmac.compare_digest(valor.strip(), esperado):
            return ResultadoWebhook(estado=EstadoWebhook.VALIDO, detalhe="")

    return ResultadoWebhook(
        estado=EstadoWebhook.ASSINATURA_INVALIDA,
        detalhe="nenhuma assinatura v1 confere",
    )


def interpretar_evento(corpo: bytes) -> EventoWebhook:
    """Extrai os campos relevantes do payload. Assume corpo já validado."""
    try:
        carga = json.loads(corpo)
    except (ValueError, UnicodeDecodeError):
        return EventoWebhook(tipo="", id_mensagem="")

    if not isinstance(carga, dict):
        return EventoWebhook(tipo="", id_mensagem="")

    tipo = carga.get("type")
    dados = carga.get("data")
    if not isinstance(dados, dict):
        dados = {}

    destinatarios = dados.get("to")
    if isinstance(destinatarios, str):
        destinatarios = [destinatarios]
    if not isinstance(destinatarios, list):
        destinatarios = []

    return EventoWebhook(
        tipo=tipo if isinstance(tipo, str) else "",
        id_mensagem=str(dados.get("email_id") or dados.get("id") or ""),
        destinatarios=[str(d) for d in destinatarios if isinstance(d, (str, int))],
        remetente=str(dados.get("from") or ""),
        assunto=str(dados.get("subject") or ""),
        criado_em=str(carga.get("created_at") or ""),
        dado_bruto=dados,
    )


def validar_e_interpretar(
    *,
    corpo: bytes,
    svix_id: str | None,
    svix_timestamp: str | None,
    svix_signature: str | None,
    segredo: str | None = None,
    tolerancia_segundos: int = TOLERANCIA_SEGUNDOS_PADRAO,
    agora: int | None = None,
) -> ResultadoWebhook:
    """Verifica e interpreta em um passo.

    Importante: **verificação primeiro, parse depois**. Interpretar antes de
    validar processaria payload forjado.
    """
    if segredo is None:
        cfg = get_settings()
        segredo = (
            cfg.resend_webhook_secret.get_secret_value()
            if cfg.resend_webhook_secret is not None
            else ""
        )

    resultado = verificar_assinatura(
        corpo=corpo,
        svix_id=svix_id,
        svix_timestamp=svix_timestamp,
        svix_signature=svix_signature,
        segredo=segredo,
        tolerancia_segundos=tolerancia_segundos,
        agora=agora,
    )
    if not resultado.valido:
        return resultado

    evento = interpretar_evento(corpo)
    if not evento.tipo:
        return ResultadoWebhook(
            estado=EstadoWebhook.CORPO_INVALIDO,
            detalhe="payload sem campo 'type'",
        )

    return ResultadoWebhook(
        estado=EstadoWebhook.VALIDO, detalhe="", evento=evento
    )
