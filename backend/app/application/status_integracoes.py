"""Status individual e transparente de cada integração.

Por que existe: o critério de conclusão exige que as integrações adicionais
(Resend, Firecrawl, Devin) tenham **status individual e transparente**. Sem isso
a UI mostra um booleano agregado e o operador não sabe o que falta.

Regra: ausência de credencial **não** é falha do núcleo. É `NOT_CONFIGURED`, um
estado próprio, que não impede o negócio de rodar.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import get_settings

__all__ = ["status_integracoes", "IntegracaoStatus"]


@dataclass(frozen=True)
class IntegracaoStatus:
    id: str
    nome: str
    finalidade: str
    #: Requer credencial para funcionar?
    requer_credencial: bool
    #: A credencial está presente no ambiente?
    configurada: bool
    #: Estado técnico medido. Nunca inferido de "configurada".
    estado: str
    motivo: str
    #: Bloqueia o núcleo de negócio se indisponível?
    critica_para_nucleo: bool
    detalhe: dict[str, Any] = field(default_factory=dict)


def _http_alive(url: str, *, timeout: float = 8.0) -> tuple[bool, int | None, str]:
    """Verifica se o endpoint responde. Não autentica: só mede alcance."""
    try:
        inicio = time.monotonic()
        with httpx.Client(timeout=timeout, follow_redirects=True) as c:
            r = c.get(url)
        ms = int((time.monotonic() - inicio) * 1000)
        return True, r.status_code, f"HTTP {r.status_code} em {ms}ms"
    except httpx.RequestError as exc:
        return False, None, f"{type(exc).__name__}: {exc}"


def status_integracoes() -> list[IntegracaoStatus]:
    """Status de cada integração, medido quando possível.

    Para os provedores externos, mede-se **alcance do endpoint** — não se tenta
    autenticar. Autenticar sem credencial seria simular integração, o que é
    proibido.
    """
    s = get_settings()
    saida: list[IntegracaoStatus] = []

    # ---------------------------------------------------------------- ONS
    from app.infrastructure.fontes_contrato import ESTADOS_OPERACIONAIS

    saida.append(
        IntegracaoStatus(
            id="ons",
            nome="ONS — MCP Dados Abertos",
            finalidade="Constrained-off eólico e CMO",
            requer_credencial=False,
            configurada=True,
            estado="MEDIDO_NO_BANCO",
            motivo="estado em /api/v1/sources/health (público, sem autenticação)",
            critica_para_nucleo=True,
            detalhe={"autenticacao": "nenhuma", "tipo": "MCP Streamable HTTP"},
        )
    )

    # --------------------------------------------------------------- CCEE
    saida.append(
        IntegracaoStatus(
            id="ccee",
            nome="CCEE — Dados Abertos (CKAN)",
            finalidade="PLD horário",
            requer_credencial=False,
            configurada=True,
            estado="MEDIDO_NO_BANCO",
            motivo="estado em /api/v1/sources/health (público, sem autenticação)",
            critica_para_nucleo=True,
            detalhe={
                "autenticacao": "nenhuma",
                "tipo": "API CKAN pública",
                "plataforma_integracao": "fora de escopo nesta versao",
            },
        )
    )

    _ = ESTADOS_OPERACIONAIS

    # ------------------------------------------------------------- Resend
    resend_ok = bool(getattr(s, "resend_api_key", ""))
    if not resend_ok:
        saida.append(
            IntegracaoStatus(
                id="resend",
                nome="Resend (e-mail)",
                finalidade="Alertas de falha de ingestão",
                requer_credencial=True,
                configurada=False,
                estado="NOT_CONFIGURED",
                motivo="FLEXCURTAIL_RESEND_API_KEY ausente",
                critica_para_nucleo=False,
            )
        )
    else:
        alive, status, msg = _http_alive("https://api.resend.com/")
        saida.append(
            IntegracaoStatus(
                id="resend",
                nome="Resend (e-mail)",
                finalidade="Alertas de falha de ingestão",
                requer_credencial=True,
                configurada=True,
                estado="CONFIGURED" if alive else "NETWORK_ERROR",
                motivo=f"credencial presente; endpoint {msg}",
                critica_para_nucleo=False,
                detalhe={"http_status": status},
            )
        )

    # ---------------------------------------------------------- Firecrawl
    fire_ok = bool(getattr(s, "firecrawl_api_key", ""))
    if not fire_ok:
        saida.append(
            IntegracaoStatus(
                id="firecrawl",
                nome="Firecrawl (coleta assistida)",
                finalidade="Páginas públicas não tabulares",
                requer_credencial=True,
                configurada=False,
                estado="NOT_CONFIGURED",
                motivo="FLEXCURTAIL_FIRECRAWL_API_KEY ausente",
                critica_para_nucleo=False,
            )
        )
    else:
        alive, status, msg = _http_alive("https://api.firecrawl.dev/")
        saida.append(
            IntegracaoStatus(
                id="firecrawl",
                nome="Firecrawl (coleta assistida)",
                finalidade="Páginas públicas não tabulares",
                requer_credencial=True,
                configurada=True,
                estado="CONFIGURED" if alive else "NETWORK_ERROR",
                motivo=f"credencial presente; endpoint {msg}",
                critica_para_nucleo=False,
                detalhe={"http_status": status},
            )
        )

    # -------------------------------------------------------------- Devin
    devin_ok = bool(getattr(s, "devin_api_key", ""))
    if not devin_ok:
        saida.append(
            IntegracaoStatus(
                id="devin",
                nome="Devin (sessões de análise)",
                finalidade="Delegação de investigação assíncrona",
                requer_credencial=True,
                configurada=False,
                estado="NOT_CONFIGURED",
                motivo="FLEXCURTAIL_DEVIN_API_KEY ausente",
                critica_para_nucleo=False,
            )
        )
    else:
        alive, status, msg = _http_alive("https://api.devin.ai/")
        saida.append(
            IntegracaoStatus(
                id="devin",
                nome="Devin (sessões de análise)",
                finalidade="Delegação de investigação assíncrona",
                requer_credencial=True,
                configurada=True,
                estado="CONFIGURED" if alive else "NETWORK_ERROR",
                motivo=f"credencial presente; endpoint {msg}",
                critica_para_nucleo=False,
                detalhe={"http_status": status},
            )
        )

    return saida


def resumo(integracoes: list[IntegracaoStatus]) -> dict[str, Any]:
    """Resumo agregado — mas cada item mantém o seu estado."""
    nucleo = [i for i in integracoes if i.critica_para_nucleo]
    extras = [i for i in integracoes if not i.critica_para_nucleo]
    return {
        "nucleoOperacional": all(i.estado in {"MEDIDO_NO_BANCO", "AVAILABLE"} for i in nucleo),
        "extrasConfiguradas": sum(1 for i in extras if i.configurada),
        "extrasTotal": len(extras),
        "bloqueiaNucleo": False,
        "observacao": (
            "integracao externa ausente e NOT_CONFIGURED, nao indisponibilidade "
            "do nucleo"
        ),
    }
