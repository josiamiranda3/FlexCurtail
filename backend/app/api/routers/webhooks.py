"""Router de webhooks do Resend.

## Por que endpoint separado

Webhook não é operação de usuário: não tem sessão, não tem `usuario_id`, e a
autenticação é a **assinatura**, não um cookie. Misturar no router de operação
confundiria dois modelos de segurança diferentes.

## Rota sem prefixo de versão

O Resend envia para a URL exata configurada no painel. Colocar sob `/api/v1`
obrigaria a URL configurada a conhecer nossa versão de API — e mudar de versão
quebraria entregas já configuradas. Por isso o router é montado na raiz.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request, Response

from app.core.config import get_settings
from app.infrastructure.resend_webhooks import (
    EstadoWebhook,
    validar_e_interpretar,
)

router = APIRouter()
log = logging.getLogger(__name__)


#: Códigos HTTP por estado. A escolha importa:
#: - 2xx faz o Resend considerar entregue e **não** retentar.
#: - 4xx faz o Resend retentar (para assinatura inválida, queremos que desista:
#:   retentar não vai consertar uma assinatura forjada).
#: - 5xx faz retentar; usamos para falha nossa que pode ser transitória.
_STATUS_POR_ESTADO = {
    EstadoWebhook.VALIDO: 200,
    EstadoWebhook.SEM_SEGREDO: 503,  # configuração faltando: retentar faz sentido
    EstadoWebhook.SEM_CABECALHOS: 400,
    EstadoWebhook.ASSINATURA_INVALIDA: 401,
    EstadoWebhook.TIMESTAMP_FORA_DA_JANELA: 401,
    EstadoWebhook.CORPO_INVALIDO: 400,
}


@router.post(
    "/webhooks/resend",
    summary="Recebe eventos de entrega do Resend",
    include_in_schema=True,
)
async def receber_webhook_resend(request: Request) -> Response:
    """Valida a assinatura Svix e registra o evento.

    Nunca confia no corpo: a assinatura é verificada sobre os **bytes brutos**,
    antes de qualquer parsing.

    Eventos de falha (bounce, failed, complained) são registrados em log de
    nível `warning` para que possam ser tratados por quem opera. Este endpoint
    não envia e-mail nem altera dado de domínio.
    """
    corpo = await request.body()

    resultado = validar_e_interpretar(
        corpo=corpo,
        svix_id=request.headers.get("svix-id"),
        svix_timestamp=request.headers.get("svix-timestamp"),
        svix_signature=request.headers.get("svix-signature"),
    )

    status = _STATUS_POR_ESTADO.get(resultado.estado, 400)

    if not resultado.valido:
        # Log sem PII: nem destinatário, nem assunto.
        log.warning(
            "webhook resend rejeitado: estado=%s detalhe=%s",
            resultado.estado.value,
            resultado.detalhe,
        )
        return Response(
            status_code=status,
            content=f'{{"ok":false,"estado":"{resultado.estado.value}"}}',
            media_type="application/json",
        )

    evento = resultado.evento
    assert evento is not None  # garantido por `valido`

    if evento.eh_falha:
        log.warning(
            "webhook resend: falha de entrega tipo=%s mensagem=%s",
            evento.tipo,
            evento.id_mensagem,
        )
    else:
        log.info(
            "webhook resend: tipo=%s mensagem=%s conhecido=%s",
            evento.tipo,
            evento.id_mensagem,
            evento.conhecido,
        )

    return Response(
        status_code=200,
        content='{"ok":true}',
        media_type="application/json",
    )


@router.get(
    "/webhooks/resend/status",
    summary="Estado da configuração de webhooks do Resend",
)
def status_webhook_resend() -> dict[str, object]:
    """Informa se o segredo está configurado — nunca o valor."""
    cfg = get_settings()
    return {
        "configurado": cfg.resend_webhooks_configurados,
        "tolerancia_segundos": 300,
        "algoritmo": "HMAC-SHA256 (Svix)",
        "observacao": (
            "Sem segredo, nenhum evento e aceito. A rota responde 503 para que "
            "o provedor retente apos a configuracao."
            if not cfg.resend_webhooks_configurados
            else ""
        ),
    }
