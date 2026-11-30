"""Proteção contra mutação de conteúdo já publicado.

A memória de cálculo e o snapshot de auditoria são provas: se o conteúdo puder ser
alterado depois de o hash ser calculado, o hash deixa de provar qualquer coisa.

## Histórico das tentativas (cada uma fechou um buraco real)

1. **Herança de `dict` com `__setitem__` sobrescrito.** Falso: o objeto *era* um
   `dict`, então `dict.__setitem__(objeto, ...)` escrevia.

2. **`Mapping` com atributo privado `__dados`.** Falso: o atributo continuava sendo
   um `dict` mutável, alcançável por
   `objeto._FrozenMapping__dados["chave"] = valor`.

3. **`MappingProxyType` + `__slots__`, sem `__setattr__`.** Ainda falso, e este foi o
   mais sutil: `__slots__` impede a criação de atributos **novos**, mas **não impede
   reatribuir um slot existente**. Bastava

       f._proxy = {"evil": 2}      # dict(f) passava a devolver {'evil': 2}

   para trocar o armazenamento inteiro. `__slots__` é uma restrição de *forma*, não
   de *mutabilidade*.

## Implementação atual

Quatro mecanismos, todos necessários:

| Mecanismo | Impede |
|---|---|
| não herda de `dict` | `dict.__setitem__(obj, ...)` |
| `__slots__ = ("_proxy",)` | atributos arbitrários (`f.novo = 1`) |
| `__setattr__`/`__delattr__` que levantam | reatribuir `f._proxy`, `del f._proxy` |
| guarda de reinicialização em `__init__` | `f.__init__({"evil": 2})` |

O único estado é um `types.MappingProxyType` sobre um dicionário que ninguém mais
referencia. O proxy não implementa escrita alguma.

## O que esta classe NÃO promete

Código privilegiado que chame `object.__setattr__(f, "_proxy", ...)` deliberadamente
consegue trocar o slot — é o mecanismo usado pelo próprio `__init__`. Proteger contra
isso exigiria C ou `__class__` selada, o que está fora do escopo e não é o requisito:
o alvo é a **interface normal** do objeto (atribuição, `setattr`, itens, métodos de
`dict`) e a substituição acidental ou direta.

## Serialização

`json.dumps` não conhece `MappingProxyType`. Os serializadores do projeto convertem
via `descongelar()`, que emite `dict`/`list` comuns. O conteúdo é idêntico, portanto
o hash permanece reproduzível.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from types import MappingProxyType
from typing import Any

__all__ = [
    "FrozenMapping",
    "congelar",
    "descongelar",
    "para_estrutura_json",
]

_MENSAGEM_ESCRITA = "conteudo imutavel: copie antes de alterar"
_MENSAGEM_ATRIBUTO = (
    "FrozenMapping nao permite atribuicao de atributos: conteudo imutavel"
)
_MENSAGEM_REINIT = "FrozenMapping ja inicializado: conteudo imutavel"


class FrozenMapping(Mapping[str, Any]):
    """Mapeamento somente-leitura, sem armazenamento substituível.

    - Não herda de `dict`.
    - `__slots__` restringe a forma; `__setattr__`/`__delattr__` restringem a escrita.
    - `__init__` só executa uma vez por instância.
    """

    __slots__ = ("_proxy",)

    def __init__(self, dados: Mapping[str, Any] | None = None) -> None:
        # Guarda de reinicialização: `f.__init__({"evil": 2})` não pode trocar o
        # conteúdo depois de o hash ter sido calculado.
        try:
            object.__getattribute__(self, "_proxy")
        except AttributeError:
            pass
        else:
            raise TypeError(_MENSAGEM_REINIT)

        origem = dados if dados is not None else {}
        # Congela a entrada: passar estruturas mutáveis ao construtor não abre
        # caminho, porque cada valor é recriado antes de ser guardado.
        congelado = {chave: congelar(item) for chave, item in origem.items()}
        # `object.__setattr__` é o único caminho de escrita, e só existe aqui.
        object.__setattr__(self, "_proxy", MappingProxyType(congelado))

    # --------------------------------------------------- bloqueio de atributos
    def __setattr__(self, nome: str, valor: object) -> None:
        raise TypeError(_MENSAGEM_ATRIBUTO)

    def __delattr__(self, nome: str) -> None:
        raise TypeError(_MENSAGEM_ATRIBUTO)

    # --------------------------------------------------------------- leitura
    def __getitem__(self, chave: str) -> Any:
        return self._proxy[chave]  # type: ignore[attr-defined]

    def __iter__(self) -> Iterator[str]:
        return iter(self._proxy)  # type: ignore[attr-defined]

    def __len__(self) -> int:
        return len(self._proxy)  # type: ignore[attr-defined]

    # ------------------------------------------------------------ utilitários
    def __repr__(self) -> str:
        return f"FrozenMapping({dict(self)!r})"

    def __eq__(self, outro: object) -> bool:
        if isinstance(outro, Mapping):
            return dict(self) == dict(outro)
        return NotImplemented

    def __hash__(self) -> int:  # type: ignore[override]
        raise TypeError(
            "FrozenMapping nao e hashable; use o hash canonico do conteudo"
        )

    def __reduce__(self) -> tuple[object, ...]:
        # Pickle reconstrói como dict simples — nunca reintroduz mutabilidade.
        return (dict, (dict(self),))

    def __copy__(self) -> FrozenMapping:
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> FrozenMapping:
        return self


def congelar(valor: Any) -> Any:
    """Congela recursivamente mapeamentos e sequências.

    - `Mapping`/`dict`      -> `FrozenMapping` com valores congelados
    - `list`/`tuple`        -> `tuple` de itens congelados
    - `set`/`frozenset`     -> `frozenset` de itens congelados
    - demais tipos          -> devolvidos como estão (`Decimal`, `str`, `datetime`
      já são imutáveis)

    Cada contêiner é **recriado**, de modo que alterar o objeto de origem depois do
    congelamento não afeta o conteúdo congelado.
    """
    if isinstance(valor, FrozenMapping):
        return valor
    if isinstance(valor, Mapping):
        return FrozenMapping(valor)
    if isinstance(valor, (list, tuple)):
        return tuple(congelar(item) for item in valor)
    if isinstance(valor, (set, frozenset)):
        # `frozenset` é imutável. Como `dict` não é hashable, um conjunto nunca
        # pode conter mapeamentos — a conversão é direta.
        return frozenset(valor)
    return valor


def descongelar(valor: Any) -> Any:
    """Converte estruturas congeladas em `dict`/`list` mutáveis comuns.

    Usado pela camada de persistência antes de gravar em JSONB. Idempotente.
    """
    if isinstance(valor, Mapping):
        return {chave: descongelar(item) for chave, item in valor.items()}
    if isinstance(valor, (tuple, list)):
        return [descongelar(item) for item in valor]
    if isinstance(valor, (set, frozenset)):
        return [descongelar(item) for item in valor]
    return valor


def para_estrutura_json(valor: Any) -> Any:
    """Forma serializável por `json.dumps` (dict/list, sem Mapping customizado)."""
    return descongelar(valor)
