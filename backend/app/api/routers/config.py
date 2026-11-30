"""Configuração e estado real das integrações.

Reporta apenas o que o servidor sabe de fato: presença das variáveis de ambiente
e disponibilidade das fontes. Nunca simula uma integração ausente como ativa.
"""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import Sessao, UsuarioAtual
from app.core.config import get_settings
from app.domain.enums import Role
from app.persistence.schema import Source

router = APIRouter(tags=["config"])


def _fonte_operacional(session: object, fonte_id: str) -> bool:
    """A fonte respondeu na ultima verificacao?

    Le o estado persistido. Sem verificacao registrada, responde False: ausencia
    de evidencia nao e evidencia de disponibilidade.
    """
    from app.infrastructure.fontes_contrato import ESTADOS_OPERACIONAIS

    estado = session.execute(  # type: ignore[attr-defined]
        select(Source.estado).where(Source.id == fonte_id)
    ).scalar_one_or_none()

    if estado is None:
        return False
    return any(estado == e.value for e in ESTADOS_OPERACIONAIS)


@router.get("/config/integrations", summary="Estado real das integracoes")
def integracoes(session: Sessao, _: UsuarioAtual) -> dict[str, object]:
    """Estado derivado do ambiente — sem valores secretos."""
    s = get_settings()

    fontes = session.execute(select(Source).order_by(Source.id)).scalars().all()

    return {
        "ambiente": s.ambiente,
        "fontes": [
            {
                "fonte": f.id,
                "nome": f.nome,
                "tipo": f.tipo,
                "disponivel": f.disponivel,
                "versao": f.versao,
                "ultimaColeta": (
                    f.ultima_coleta_em.isoformat() if f.ultima_coleta_em else None
                ),
            }
            for f in fontes
        ],
        "integracoes": [
            {
                "id": "ons",
                "nome": "ONS Dados Abertos",
                "tipo": "INGESTAO_ESTRUTURADA",
                "configurada": True,
                "finalidade": "Ingestao de restricao de geracao e CMO via S3/CKAN",
                "obrigatoria": True,
            },
            {
                "id": "resend",
                "nome": "Resend",
                "tipo": "NOTIFICACAO_EMAIL",
                "configurada": s.resend_configurado,
                "finalidade": "Alertas de falha de ingestao e processamento",
                "obrigatoria": False,
            },
            {
                "id": "firecrawl",
                "nome": "Firecrawl",
                "tipo": "COLETA_ASSISTIDA",
                "configurada": s.firecrawl_configurado,
                "finalidade": "Coleta de paginas publicas nao tabulares",
                "obrigatoria": False,
            },
            {
                "id": "ccee",
                "nome": "CCEE",
                "tipo": "INGESTAO_ESTRUTURADA",
                # Vem do estado medido, nao de constante. A CCEE e publica: o
                # que determina "configurada" e o resultado da ultima verificacao.
                "configurada": _fonte_operacional(session, "CCEE"),
                "finalidade": "PLD horario via CKAN publico (verificado)",
                "obrigatoria": False,
            },
        ],
        "limites": {
            "reconciliacaoDiasPorExecucao": 31,
            "pageSizeMaximo": 500,
        },
    }


@router.get("/config/limites", summary="Limites operacionais aplicados")
def limites(_: UsuarioAtual) -> dict[str, object]:
    return {
        "reconciliacaoDiasPorExecucao": 31,
        "pageSizeMaximo": 500,
        "rateLimitPorMinuto": get_settings().rate_limit_por_minuto,
        "sessionTtlMinutos": get_settings().session_ttl_minutos,
        "papeis": [r.value for r in Role],
    }

@router.get("/config/integrations/status", summary="Teste real de conectividade")
def testar_integracoes(_: UsuarioAtual) -> dict[str, object]:
    """Testa as integracoes configuradas, sem enviar mensagem a terceiros.

    Resend: valida a chave com uma chamada de leitura (lista de dominios),
    nunca enviando e-mail. Firecrawl: reporta apenas se a chave existe.
    """
    import httpx

    s = get_settings()
    resend: dict[str, object] = {
        "configurada": s.resend_configurado,
        "verificada": False,
        "detalhe": "chave ausente",
    }
    if s.resend_configurado and s.resend_api_key is not None:
        try:
            with httpx.Client(timeout=10) as cliente:
                r = cliente.get(
                    "https://api.resend.com/domains",
                    headers={
                        "Authorization": f"Bearer {s.resend_api_key.get_secret_value()}"
                    },
                )
            if r.status_code < 400:
                resend = {
                    "configurada": True,
                    "verificada": True,
                    "detalhe": "chave aceita pelo Resend (nenhum e-mail enviado)",
                }
            else:
                resend = {
                    "configurada": True,
                    "verificada": False,
                    "detalhe": f"Resend recusou a chave: HTTP {r.status_code}",
                }
        except httpx.RequestError as exc:
            resend = {
                "configurada": True,
                "verificada": False,
                "detalhe": f"falha de rede: {exc}",
            }

    return {
        "resend": resend,
        "firecrawl": {
            "configurada": s.firecrawl_configurado,
            "verificada": False,
            "detalhe": (
                "chave presente; validacao ocorre na primeira coleta"
                if s.firecrawl_configurado
                else "chave ausente"
            ),
        },
    }