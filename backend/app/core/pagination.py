"""Paginação padronizada.

Duas estratégias:

- `Page` — page/pageSize/total, para listas administrativas de volume moderado.
- keyset (cursor) — para séries temporais, onde `OFFSET` profundo é inviável.

Toda lista da API devolve `Page` para uniformidade; a implementação por trás pode
ser keyset.
"""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")

TAMANHO_PADRAO = 50
TAMANHO_MAXIMO = 500


class Page(BaseModel, Generic[T]):  # noqa: UP046 - Pydantic exige Generic[T]
    """Envelope de lista paginada.

    `UP046` sugere `class Page[T](BaseModel)` (PEP 695), mas o Pydantic v2 não
    resolve parâmetros de tipo declarados nessa sintaxe para modelos genéricos.
    Manter `Generic[T]` é o caminho suportado.
    """

    items: list[T]
    page: int = Field(ge=1)
    pageSize: int = Field(ge=1)
    total: int = Field(ge=0)
    totalPages: int = Field(ge=0)
    hasNext: bool

    @classmethod
    def criar(
        cls, items: list[T], *, page: int, page_size: int, total: int
    ) -> Page[T]:
        total_pages = (total + page_size - 1) // page_size if page_size else 0
        return cls(
            items=items,
            page=page,
            pageSize=page_size,
            total=total,
            totalPages=total_pages,
            hasNext=page < total_pages,
        )


class ParametrosPagina(BaseModel):
    """Parâmetros de consulta reutilizáveis."""

    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=TAMANHO_PADRAO, ge=1, le=TAMANHO_MAXIMO)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.pageSize
