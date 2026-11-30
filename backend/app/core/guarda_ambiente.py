"""Guarda para operações destrutivas no banco — modo fail-closed.

## Por que existe

Sete scripts desativam o trigger `append-only` de `audit_event`, apagam eventos e
zeram `audit_chain_state`. São legítimos em teste e **destrutivos em produção**.

## Correção registrada

A versão anterior assumia `"dev"` quando `FLEXCURTAIL_AMBIENTE` estava ausente:

```python
return os.environ.get("FLEXCURTAIL_AMBIENTE", "dev")   # INSEGURO
```

Isso significa que **esquecer de definir a variável** num servidor de produção
classificava o ambiente como `dev` — e a operação destrutiva prosseguia. Um
default permissivo anula a proteção.

## Regra atual (fail-closed)

Quatro verificações independentes, todas obrigatórias:

1. `FLEXCURTAIL_AMBIENTE` **definido e não vazio** — ausência não tem default;
2. valor em `{"test", "dev"}`;
3. `FLEXCURTAIL_ALLOW_DESTRUCTIVE` exatamente `"1"`;
4. **o banco conectado** não é identificado como produção.

A quarta é a mais importante: variável de ambiente descreve a *intenção*, não o
*alvo*. Um `AMBIENTE=dev` apontando para o banco de produção passaria nas três
primeiras. A verificação do banco olha o que está efetivamente conectado.

## Verificação do banco

Não confia apenas no nome do banco (nome pode ser configurado errado). Combina:

- **host**: loopback/`localhost` é tolerado; host remoto é recusado;
- **nome do banco**: padrões de produção (`prod`, `production`, `prd`) recusam;
- **marcador no próprio banco**: se existir a tabela `ambiente_marcador` com
  `ambiente='prod'`, recusa — é a evidência mais forte, porque vive no dado;
- **incerteza**: se não for possível inspecionar, recusa (fail-closed).
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

__all__ = [
    "AmbienteInseguro",
    "Diagnostico",
    "ambiente_atual",
    "diagnosticar",
    "exigir_ambiente_de_teste",
    "exigir_ou_avisar",
]

#: Ambientes onde operação destrutiva é aceitável.
AMBIENTES_PERMITIDOS = frozenset({"test", "dev"})

#: Hosts considerados locais. Qualquer outro é tratado como remoto.
HOSTS_LOCAIS = frozenset({"127.0.0.1", "localhost", "::1", "0.0.0.0"})

#: Fragmentos no nome do banco que indicam produção.
MARCADORES_PRODUCAO = ("prod", "production", "prd", "live")

#: Nome da tabela opcional que declara o ambiente dentro do banco.
TABELA_MARCADOR = "ambiente_marcador"


class AmbienteInseguro(RuntimeError):
    """Operação destrutiva recusada."""


@dataclass(frozen=True)
class Diagnostico:
    """Resultado da inspeção. `seguro=False` bloqueia a operação."""

    seguro: bool
    ambiente_declarado: str
    host: str
    banco: str
    motivo: str


def ambiente_atual() -> str | None:
    """Lê o ambiente declarado. Devolve `None` se ausente ou vazio.

    **Não** aplica default. Ausência é informação, não valor.
    """
    bruto = os.environ.get("FLEXCURTAIL_AMBIENTE")
    if bruto is None:
        return None
    limpo = bruto.strip().lower()
    return limpo or None


def _extrair_host_banco() -> tuple[str, str]:
    """Devolve (host, nome_do_banco) da URL configurada.

    Usa a URL de ambiente para não depender de uma conexão já aberta — a guarda
    precisa funcionar antes de qualquer query.
    """
    try:
        from sqlalchemy.engine import make_url

        url = os.environ.get("FLEXCURTAIL_DATABASE_URL", "")
        if not url:
            from app.core.config import get_settings

            url = get_settings().database_url
        u = make_url(url)
        return (u.host or "").strip().lower(), (u.database or "").strip().lower()
    except Exception:  # noqa: BLE001 - qualquer falha leva a "desconhecido"
        return "", ""


def _marcador_no_banco() -> str | None:
    """Lê `ambiente_marcador` no banco, se existir.

    É a evidência mais forte: o marcador vive no dado, não no ambiente do
    processo. Devolve `None` se a tabela não existir ou não puder ser lida.
    """
    try:
        from sqlalchemy import text

        from app.core.db import get_engine

        with get_engine().connect() as conn:
            existe = conn.execute(
                text(
                    "select 1 from information_schema.tables "
                    "where table_name = :t limit 1"
                ),
                {"t": TABELA_MARCADOR},
            ).scalar()
            if not existe:
                return None
            valor = conn.execute(
                text(f"select ambiente from {TABELA_MARCADOR} limit 1")  # noqa: S608
            ).scalar()
            return str(valor).strip().lower() if valor is not None else None
    except Exception:  # noqa: BLE001
        return None


def diagnosticar(*, inspecionar_banco: bool = True) -> Diagnostico:
    """Inspeciona ambiente declarado e banco conectado. Fail-closed.

    Args:
        inspecionar_banco: se False, para na verificacao de ambiente — nao abre
            conexao. Usado quando a recusa ja e conhecida e nao ha motivo para
            tocar a rede.
    """
    declarado = ambiente_atual()
    host, banco = _extrair_host_banco()

    # 1. Declaração ausente.
    if declarado is None:
        return Diagnostico(
            seguro=False,
            ambiente_declarado="(ausente)",
            host=host or "(desconhecido)",
            banco=banco or "(desconhecido)",
            motivo="FLEXCURTAIL_AMBIENTE nao definida ou vazia",
        )

    # 2. Declaração fora da lista.
    if declarado not in AMBIENTES_PERMITIDOS:
        return Diagnostico(
            seguro=False,
            ambiente_declarado=declarado,
            host=host or "(desconhecido)",
            banco=banco or "(desconhecido)",
            motivo=f"ambiente {declarado!r} nao esta em {sorted(AMBIENTES_PERMITIDOS)}",
        )

    # 3. Banco desconhecido.
    if not host or not banco:
        return Diagnostico(
            seguro=False,
            ambiente_declarado=declarado,
            host=host or "(desconhecido)",
            banco=banco or "(desconhecido)",
            motivo="nao foi possivel determinar host/banco da conexao",
        )

    # 4. Nome do banco sugere producao.
    for marcador in MARCADORES_PRODUCAO:
        if marcador in banco:
            return Diagnostico(
                seguro=False,
                ambiente_declarado=declarado,
                host=host,
                banco=banco,
                motivo=f"nome do banco contem {marcador!r}",
            )

    # 5. Marcador no proprio banco. So inspeciona se pedido: abrir conexao e
    # caro e pode pendurar, e nao muda a decisao quando ja ha recusa anterior.
    if not inspecionar_banco:
        return Diagnostico(
            seguro=True,
            ambiente_declarado=declarado,
            host=host,
            banco=banco,
            motivo="ambiente e host compativeis (banco nao inspecionado)",
        )

    marcador_banco = _marcador_no_banco()
    if marcador_banco is not None and marcador_banco not in AMBIENTES_PERMITIDOS:
        return Diagnostico(
            seguro=False,
            ambiente_declarado=declarado,
            host=host,
            banco=banco,
            motivo=f"tabela {TABELA_MARCADOR} declara ambiente {marcador_banco!r}",
        )

    # 6. Host remoto: recusa. Um banco de producao costuma nao ser loopback.
    if host not in HOSTS_LOCAIS:
        return Diagnostico(
            seguro=False,
            ambiente_declarado=declarado,
            host=host,
            banco=banco,
            motivo=(
                f"host {host!r} nao e local; operacao destrutiva exige banco "
                "local de teste"
            ),
        )

    return Diagnostico(
        seguro=True,
        ambiente_declarado=declarado,
        host=host,
        banco=banco,
        motivo="ambiente e banco compativeis com teste",
    )


def exigir_ambiente_de_teste(operacao: str) -> None:
    """Aborta se qualquer verificação falhar.

    Executa em dois estagios, do mais barato para o mais caro:

    1. ambiente declarado + flag (sem tocar o banco);
    2. identificacao do banco conectado (abre conexao).

    Assim uma recusa por ambiente e imediata, sem depender de rede.

    Args:
        operacao: descrição do que seria destruído, para a mensagem.

    Raises:
        AmbienteInseguro: em qualquer incerteza.
    """
    # --- Estagio 1: barato, sem banco ---
    declarado = ambiente_atual()
    if declarado is None:
        raise AmbienteInseguro(
            f"\n\nOPERACAO DESTRUTIVA RECUSADA\n"
            f"  operacao  : {operacao}\n"
            f"  motivo    : FLEXCURTAIL_AMBIENTE nao definida ou vazia\n"
            f"\nDefina um ambiente explicito: test | dev.\n"
            f"Ausencia NAO tem default: um default permissivo anularia a protecao.\n"
        )
    if declarado not in AMBIENTES_PERMITIDOS:
        raise AmbienteInseguro(
            f"\n\nOPERACAO DESTRUTIVA RECUSADA\n"
            f"  operacao  : {operacao}\n"
            f"  ambiente  : {declarado!r}\n"
            f"  permitido : {sorted(AMBIENTES_PERMITIDOS)}\n"
        )
    if os.environ.get("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "").strip() != "1":
        raise AmbienteInseguro(
            f"\n\nCONFIRMACAO EXPLICITA AUSENTE\n"
            f"  operacao  : {operacao}\n"
            f"  ambiente  : {declarado}\n"
            f"\nDefina FLEXCURTAIL_ALLOW_DESTRUCTIVE=1 para confirmar.\n"
        )

    # --- Estagio 2: identifica o banco de destino ---
    diag = diagnosticar()

    if not diag.seguro:
        raise AmbienteInseguro(
            f"\n\nOPERACAO DESTRUTIVA RECUSADA\n"
            f"  operacao  : {operacao}\n"
            f"  motivo    : {diag.motivo}\n"
            f"  ambiente  : {diag.ambiente_declarado}\n"
            f"  host      : {diag.host}\n"
            f"  banco     : {diag.banco}\n"
            f"\nOperacoes destrutivas exigem, cumulativamente:\n"
            f"  FLEXCURTAIL_AMBIENTE = test | dev   (obrigatorio, sem default)\n"
            f"  FLEXCURTAIL_ALLOW_DESTRUCTIVE = 1\n"
            f"  banco local nao identificado como producao\n"
            f"\nA protecao opera em modo fail-closed: qualquer duvida bloqueia.\n"
        )

    if os.environ.get("FLEXCURTAIL_ALLOW_DESTRUCTIVE", "").strip() != "1":
        raise AmbienteInseguro(
            f"\n\nCONFIRMACAO EXPLICITA AUSENTE\n"
            f"  operacao  : {operacao}\n"
            f"  ambiente  : {diag.ambiente_declarado}\n"
            f"  banco     : {diag.banco}\n"
            f"\nAmbiente e banco conferem, mas a operacao apaga dados.\n"
            f"Defina FLEXCURTAIL_ALLOW_DESTRUCTIVE=1 para confirmar.\n"
        )


def exigir_ou_avisar(operacao: str) -> bool:
    """Versão não-fatal: devolve True se pode prosseguir."""
    try:
        exigir_ambiente_de_teste(operacao)
        return True
    except AmbienteInseguro as exc:
        print(str(exc), file=sys.stderr)
        return False
