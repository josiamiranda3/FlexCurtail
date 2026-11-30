"""Integrações externas opcionais: Resend (e-mail) e Firecrawl (coleta).

Princípio: **nenhuma integração é simulada**. Se a credencial não estiver
configurada, a função devolve `configurada=False` e não faz nenhuma chamada de
rede. O chamador decide o que fazer — nunca fingimos um envio bem-sucedido.

Resend: alertas operacionais (falha de ingestão, falha de processamento).
Firecrawl: coleta de páginas públicas não tabulares, preservando URL e hash.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import get_settings

__all__ = [
    "ResultadoNotificacao",
    "ResultadoColeta",
    "enviar_alerta",
    "coletar_pagina",
]

RESEND_URL = "https://api.resend.com/emails"
FIRECRAWL_URL = "https://api.firecrawl.dev/v1/scrape"


@dataclass(frozen=True)
class ResultadoNotificacao:
    """Resultado honesto de uma tentativa de notificação."""

    configurada: bool
    enviada: bool
    detalhe: str
    id_mensagem: str | None = None


@dataclass(frozen=True)
class ResultadoColeta:
    """Resultado de uma coleta assistida."""

    configurada: bool
    coletada: bool
    url: str
    conteudo: str
    hash_sha256: str
    coletado_em: datetime
    detalhe: str


def enviar_alerta(
    *,
    destinatario: str,
    assunto: str,
    corpo_texto: str,
    timeout: int = 15,
) -> ResultadoNotificacao:
    """Envia alerta por e-mail via Resend.

    Sem `RESEND_API_KEY`, devolve `configurada=False` — o chamador exibe esse
    estado em vez de assumir sucesso.
    """
    s = get_settings()
    if not s.resend_configurado:
        return ResultadoNotificacao(
            configurada=False,
            enviada=False,
            detalhe="RESEND_API_KEY ausente: nenhuma mensagem foi enviada.",
        )

    chave = s.resend_api_key
    assert chave is not None  # garantido por resend_configurado

    try:
        with httpx.Client(timeout=timeout) as cliente:
            resposta = cliente.post(
                RESEND_URL,
                headers={
                    "Authorization": f"Bearer {chave.get_secret_value()}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": s.resend_from,
                    "to": [destinatario],
                    "subject": assunto,
                    "text": corpo_texto,
                },
            )
    except httpx.RequestError as exc:
        return ResultadoNotificacao(
            configurada=True,
            enviada=False,
            detalhe=f"falha de rede: {exc}",
        )

    if resposta.status_code >= 400:
        return ResultadoNotificacao(
            configurada=True,
            enviada=False,
            detalhe=f"Resend respondeu {resposta.status_code}: {resposta.text[:200]}",
        )

    try:
        corpo = resposta.json()
        id_mensagem = corpo.get("id") if isinstance(corpo, dict) else None
    except ValueError:
        id_mensagem = None

    return ResultadoNotificacao(
        configurada=True,
        enviada=True,
        detalhe="mensagem aceita pelo Resend.",
        id_mensagem=str(id_mensagem) if id_mensagem else None,
    )


def montar_alerta_falha_ingestao(
    *,
    dataset: str,
    url: str,
    erro: str,
    ingestion_id: str,
) -> tuple[str, str]:
    """Assunto e corpo do alerta de falha de ingestão.

    Texto simples, sem HTML: evita injeção e funciona em qualquer cliente.
    """
    assunto = f"[FlexCurtail] Falha de ingestao: {dataset}"
    corpo = (
        "Uma ingestao falhou.\n\n"
        f"Dataset: {dataset}\n"
        f"Execucao: {ingestion_id}\n"
        f"URL: {url}\n"
        f"Erro: {erro}\n"
        f"Quando: {datetime.now(UTC).isoformat()}\n\n"
        "O artefato pode nao ter sido preservado. Verifique o historico de "
        "ingestoes na plataforma.\n\n"
        "---\n"
        "FlexCurtail Reconciliation\n"
        "Mensagem automatica de alerta operacional."
    )
    return assunto, corpo


def montar_alerta_falha_processamento(
    *, execucao_id: str, tipo: str, erro: str
) -> tuple[str, str]:
    assunto = f"[FlexCurtail] Falha de processamento: {tipo}"
    corpo = (
        "Um processamento falhou.\n\n"
        f"Tipo: {tipo}\n"
        f"Execucao: {execucao_id}\n"
        f"Erro: {erro}\n"
        f"Quando: {datetime.now(UTC).isoformat()}\n\n"
        "---\n"
        "FlexCurtail Reconciliation"
    )
    return assunto, corpo


def coletar_pagina(url: str, *, timeout: int = 45) -> ResultadoColeta:
    """Coleta uma página pública via Firecrawl.

    Usado apenas para conteúdo **não tabular** (documentação, notas técnicas).
    A ingestão estruturada da ONS continua sendo CSV/S3 — scraping nunca a
    substitui.
    """
    s = get_settings()
    agora = datetime.now(UTC)

    if not s.firecrawl_configurado:
        return ResultadoColeta(
            configurada=False,
            coletada=False,
            url=url,
            conteudo="",
            hash_sha256="",
            coletado_em=agora,
            detalhe="FIRECRAWL_API_KEY ausente: nenhuma coleta foi realizada.",
        )

    chave = s.firecrawl_api_key
    assert chave is not None

    try:
        with httpx.Client(timeout=timeout) as cliente:
            resposta = cliente.post(
                FIRECRAWL_URL,
                headers={
                    "Authorization": f"Bearer {chave.get_secret_value()}",
                    "Content-Type": "application/json",
                },
                json={"url": url, "formats": ["markdown"]},
            )
    except httpx.RequestError as exc:
        return ResultadoColeta(
            configurada=True,
            coletada=False,
            url=url,
            conteudo="",
            hash_sha256="",
            coletado_em=agora,
            detalhe=f"falha de rede: {exc}",
        )

    if resposta.status_code >= 400:
        return ResultadoColeta(
            configurada=True,
            coletada=False,
            url=url,
            conteudo="",
            hash_sha256="",
            coletado_em=agora,
            detalhe=f"Firecrawl respondeu {resposta.status_code}",
        )

    corpo: dict[str, Any] = resposta.json()
    dados = corpo.get("data") or {}
    conteudo = dados.get("markdown") or ""

    return ResultadoColeta(
        configurada=True,
        coletada=bool(conteudo),
        url=url,
        conteudo=conteudo,
        hash_sha256=hashlib.sha256(conteudo.encode("utf-8")).hexdigest(),
        coletado_em=agora,
        detalhe="conteudo coletado e hash calculado." if conteudo else "sem conteudo.",
    )
