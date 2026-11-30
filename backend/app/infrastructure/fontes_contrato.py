"""Contrato comum das fontes de dados.

Por que existe: ONS e CCEE têm protocolos diferentes (MCP JSON-RPC e CKAN REST),
mas o produto precisa do **mesmo** conjunto de operações e do **mesmo**
vocabulário de estado. Sem um contrato, cada conector inventaria o seu e a UI não
conseguiria explicar o que está acontecendo.

Regra central: **um erro técnico não é ausência de dados**. Se o portal bloqueia,
a rede cai ou o schema muda, isso é um estado nomeado com motivo — nunca uma
lista vazia silenciosa.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

__all__ = [
    "EstadoFonte",
    "ResultadoCheck",
    "RecursoDescoberto",
    "ContratoFonte",
    "hash_schema",
    "agora",
]


def agora() -> datetime:
    """UTC com timezone. Nunca naive."""
    return datetime.now(UTC)


class EstadoFonte(StrEnum):
    """Estados operacionais de uma fonte.

    Deliberadamente granular. Colapsar tudo em `disponivel=False` impede
    distinguir "o portal nos bloqueia" de "a fonte está fora" de "o contrato
    mudou" — e cada um exige ação diferente do operador.
    """

    AVAILABLE = "AVAILABLE"
    """Responde e o schema confere."""

    DEGRADED = "DEGRADED"
    """Responde, mas com aviso: latência alta, freshness atrasada, página parcial."""

    BLOCKED_AUTH = "BLOCKED_AUTH"
    """Exige credencial/certificado que não temos, ou nega acesso (401/403)."""

    NETWORK_ERROR = "NETWORK_ERROR"
    """DNS, timeout, TLS, conexão recusada. Problema do nosso lado/rede."""

    SCHEMA_CHANGED = "SCHEMA_CHANGED"
    """Responde, mas as colunas/contrato não são os esperados."""

    STALE = "STALE"
    """Responde e o schema confere, mas os dados pararam de avançar."""

    NOT_CONFIGURED = "NOT_CONFIGURED"
    """Nunca verificada, ou verificável apenas com configuração ausente."""

    UNAVAILABLE = "UNAVAILABLE"
    """Declaradamente sem endpoint externo (ex.: gerador sintético)."""


#: Estados que indicam acesso público funcional (para a UI não dizer "inválida").
ESTADOS_OPERACIONAIS = frozenset(
    {EstadoFonte.AVAILABLE, EstadoFonte.DEGRADED, EstadoFonte.STALE}
)


@dataclass(frozen=True)
class RecursoDescoberto:
    """Um recurso do catálogo da fonte, descoberto por API.

    Para CKAN é um `resource` (arquivo anual). Para MCP é um dataset/contrato.
    Nenhum identificador é fixado em código: vem sempre da descoberta.
    """

    dataset: str
    resource_id: str | None = None
    nome: str | None = None
    formato: str | None = None
    url: str | None = None
    datastore_ativo: bool = False
    schema_hash: str | None = None
    licenca: str | None = None
    package_id: str | None = None
    metadados_modificados_em: datetime | None = None
    detalhe: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ResultadoCheck:
    """Resultado de uma verificação de fonte. Sempre com motivo."""

    fonte: str
    estado: EstadoFonte
    motivo: str
    endpoint: str | None = None
    http_status: int | None = None
    content_type: str | None = None
    bytes_recebidos: int | None = None
    schema_hash: str | None = None
    dados_ate: datetime | None = None
    duracao_ms: int | None = None
    detalhe: dict[str, Any] = field(default_factory=dict)

    @property
    def operacional(self) -> bool:
        return self.estado in ESTADOS_OPERACIONAIS


@runtime_checkable
class ContratoFonte(Protocol):
    """Interface mínima que todo conector de fonte implementa.

    Deliberadamente pequena. Cada conector resolve o seu protocolo por dentro;
    o pipeline comum só precisa destas operações.
    """

    fonte_id: str

    def descobrir(self) -> list[RecursoDescoberto]:
        """Lista recursos por API. Não usa identificador fixo."""
        ...

    def verificar(self) -> ResultadoCheck:
        """Health check leve: sem ingestão de volume."""
        ...

    def estado(self) -> ResultadoCheck:
        """Último estado conhecido, sem tocar a rede."""
        ...


def hash_schema(estrutura: object) -> str:
    """SHA-256 canônico de um schema/contrato.

    Usado para detectar `SCHEMA_CHANGED`: se o hash muda entre verificações, o
    contrato da fonte mudou e a ingestão precisa ser revalidada.
    """
    texto = json.dumps(
        estrutura, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()
