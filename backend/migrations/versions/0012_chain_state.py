"""0012 — Estado transacional da hash chain.

## Problemas corrigidos

1. **0011 não podia rodar com histórico.** O backfill usava `UPDATE`, mas o trigger
   append-only da 0005 (`BEFORE UPDATE OR DELETE`) rejeita qualquer `UPDATE` em
   `audit_event`. Num banco com eventos, a migração abortava.

2. **0011 inferia a ordem histórica.** Usava `ROW_NUMBER() OVER (ORDER BY
   ocorrido_em, id)`. A ordem real está na relação criptográfica `hash_anterior` →
   `hash_atual`; timestamps empatam e `id` é arbitrário.

3. **0011 não reautenticava o histórico.** Os hashes antigos não incluíam
   `sequencia`; após adicionar a coluna, o payload novo difere do antigo e todos os
   eventos apareceriam como adulterados.

4. **SEQUENCE + UNIQUE não serializa commits.** `nextval()` é não transacional: T1
   pode reservar 10 e commitar depois de T2 (11), e duas transações podem ler a
   mesma cabeça — bifurcação.

## Estratégia desta revisão

**Formato antigo (legado, sem `sequencia`)** — payload canônico com as chaves:

    id, ocorrido_em, user_id, acao, entidade_tipo, entidade_id,
    antes, depois, execution_id, ip, user_agent, hash_anterior

**Formato novo** — as mesmas chaves mais `sequencia`.

Procedimento:

1. Suspende o trigger **dentro da transação da migração** (`DISABLE TRIGGER`).
   DDL em PostgreSQL é transacional: se algo falhar, o `ENABLE TRIGGER` também
   reverte junto com tudo mais. Não há janela com a tabela desprotegida fora da
   transação, e o estado final é sempre protegido.
2. Lê todos os eventos e **reconstrói a cadeia pela relação de hash**:
   - exige exatamente um evento ancorado em `GENESIS_HASH`;
   - segue `hash_atual` → próximo `hash_anterior`;
   - rejeita ausência de âncora, múltiplos sucessores (bifurcação), múltiplos
     predecessores, ciclos, órfãos e hashes que não conferem com o conteúdo.
3. **Valida o formato antigo** de cada evento antes de tocar em qualquer dado.
   Se a cadeia não for reconstruível de forma inequívoca, aborta sem escrever.
4. Atribui `sequencia` na ordem criptográfica.
5. **Recalcula `hash_anterior` e `hash_atual` no formato novo**, preservando todos
   os demais campos.
6. Verifica a cadeia nova antes de concluir.
7. Cria `audit_chain_state` com a cabeça final e `UNIQUE`/`CHECK` da sequência.
8. Reativa o trigger.

Nenhum evento é apagado. Nenhuma cadeia inválida é "consertada": se a cadeia antiga
não verificar, a migração falha.

Revision ID: 0012_chain_state
Revises: 0011_audit_sequence
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0012_chain_state"
down_revision = "0011_audit_sequence"
branch_labels = None
depends_on = None

GENESIS_HASH = "0" * 64
CHAIN_ID = "default"


# --------------------------------------------------------------------------
# Formato canônico do payload — idêntico ao domínio (`app.domain.audit`).
# Reimplementado aqui porque uma migração não pode depender de código de aplicação
# que pode evoluir depois: ela precisa do formato congelado no momento em que roda.
# --------------------------------------------------------------------------
def _json_default(valor: Any) -> Any:
    from collections.abc import Mapping

    if isinstance(valor, Mapping):
        return dict(valor)
    return str(valor)


def _serializar(payload: dict[str, Any]) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_json_default,
    )


def _instante(valor: datetime) -> str:
    if valor.tzinfo is None or valor.utcoffset() is None:
        raise ValueError("ocorrido_em deve ter fuso horario")
    return valor.astimezone(UTC).isoformat(timespec="microseconds")


def payload_legado(row: dict[str, Any]) -> dict[str, Any]:
    """Formato anterior à Fase 0.2 — SEM `sequencia`."""
    return {
        "id": row["id"],
        "ocorrido_em": _instante(row["ocorrido_em"]),
        "user_id": row["user_id"],
        "acao": row["acao"],
        "entidade_tipo": row["entidade_tipo"],
        "entidade_id": row["entidade_id"],
        "antes": row["antes"],
        "depois": row["depois"],
        "execution_id": row["execution_id"],
        "ip": row["ip"],
        "user_agent": row["user_agent"],
        "hash_anterior": row["hash_anterior"],
    }


def payload_novo(row: dict[str, Any], sequencia: int, hash_anterior: str) -> dict[str, Any]:
    """Formato da Fase 0.2 em diante — COM `sequencia`."""
    return {
        "id": row["id"],
        "sequencia": sequencia,
        "ocorrido_em": _instante(row["ocorrido_em"]),
        "user_id": row["user_id"],
        "acao": row["acao"],
        "entidade_tipo": row["entidade_tipo"],
        "entidade_id": row["entidade_id"],
        "antes": row["antes"],
        "depois": row["depois"],
        "execution_id": row["execution_id"],
        "ip": row["ip"],
        "user_agent": row["user_agent"],
        "hash_anterior": hash_anterior,
    }


def hash_de(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_serializar(payload).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Reconstrução da cadeia
# --------------------------------------------------------------------------
class CadeiaInconsistente(RuntimeError):
    """A cadeia histórica não pôde ser reconstruída de forma inequívoca."""


def reconstruir_ordem(linhas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ordena os eventos pela relação criptográfica, não por timestamp.

    Verifica, antes de qualquer escrita:
      - todo hash_atual confere com o conteúdo no formato legado;
      - existe exatamente um evento ancorado em GENESIS_HASH;
      - nenhum evento tem dois sucessores (bifurcação);
      - todos os eventos são alcançáveis a partir da âncora (sem órfãos/ciclos).
    """
    if not linhas:
        return []

    por_hash: dict[str, dict[str, Any]] = {}
    for linha in linhas:
        anterior = linha["hash_anterior"]
        if anterior is None:
            raise CadeiaInconsistente(
                f"evento {linha['id']} tem hash_anterior NULL; o elo inicial deve "
                f"ancorar em GENESIS_HASH"
            )
        if len(linha["hash_atual"]) != 64:
            raise CadeiaInconsistente(
                f"evento {linha['id']} tem hash_atual com formato invalido"
            )
        esperado = hash_de(payload_legado(linha))
        if esperado != linha["hash_atual"]:
            raise CadeiaInconsistente(
                f"evento {linha['id']} nao confere no formato legado: "
                f"gravado {linha['hash_atual'][:12]}... calculado {esperado[:12]}..."
            )
        if linha["hash_atual"] in por_hash:
            raise CadeiaInconsistente(
                f"hash_atual duplicado: {linha['hash_atual'][:12]}..."
            )
        por_hash[linha["hash_atual"]] = linha

    # Âncora única.
    ancorados = [linha for linha in linhas if linha["hash_anterior"] == GENESIS_HASH]
    if len(ancorados) != 1:
        raise CadeiaInconsistente(
            f"esperado exatamente 1 evento ancorado em GENESIS_HASH; "
            f"encontrados {len(ancorados)}"
        )

    # Sucessores: cada hash_anterior deve ter no máximo um filho.
    filhos: dict[str, list[dict[str, Any]]] = {}
    for linha in linhas:
        filhos.setdefault(linha["hash_anterior"], []).append(linha)
    for pai, lista in filhos.items():
        if len(lista) > 1:
            raise CadeiaInconsistente(
                f"bifurcacao: {len(lista)} eventos apontam para o predecessor "
                f"{pai[:12]}... ({[x['id'] for x in lista]})"
            )

    # Percorre a partir da âncora.
    ordenadas: list[dict[str, Any]] = []
    atual = ancorados[0]
    visitados: set[str] = set()
    while atual is not None:
        if atual["hash_atual"] in visitados:
            raise CadeiaInconsistente(
                f"ciclo detectado no evento {atual['id']}"
            )
        visitados.add(atual["hash_atual"])
        ordenadas.append(atual)
        proximos = filhos.get(atual["hash_atual"], [])
        atual = proximos[0] if proximos else None

    if len(ordenadas) != len(linhas):
        orfaos = [
            linha["id"] for linha in linhas if linha["hash_atual"] not in visitados
        ]
        raise CadeiaInconsistente(
            f"eventos orfaos ou fora da cadeia: {orfaos}"
        )

    return ordenadas


def _ler_eventos(conn: sa.Connection) -> list[dict[str, Any]]:
    resultado = conn.execute(
        sa.text(
            """
            SELECT id, sequencia, ocorrido_em, user_id, acao, entidade_tipo,
                   entidade_id, antes, depois, execution_id, host(ip) AS ip,
                   user_agent, hash_anterior, hash_atual
            FROM audit_event
            """
        )
    )
    return [dict(m) for m in resultado.mappings()]


# --------------------------------------------------------------------------
def upgrade() -> None:
    conn = op.get_bind()

    # --- 1. Suspende o trigger DENTRO da transação -------------------------
    # DDL é transacional no PostgreSQL: um rollback reativa o trigger junto.
    op.execute("ALTER TABLE audit_event DISABLE TRIGGER trg_audit_event_append_only")

    # --- 2. Lê e valida a cadeia no formato ANTIGO, antes de escrever ------
    linhas = _ler_eventos(conn)
    ordenadas = reconstruir_ordem(linhas)  # levanta CadeiaInconsistente se inválida

    # --- 3. Reatribui sequência e reautentica no formato NOVO --------------
    hash_anterior = GENESIS_HASH
    for posicao, linha in enumerate(ordenadas, start=1):
        novo = payload_novo(linha, posicao, hash_anterior)
        novo_hash = hash_de(novo)
        conn.execute(
            sa.text(
                """
                UPDATE audit_event
                SET sequencia = :seq, hash_anterior = :hanterior, hash_atual = :hatual
                WHERE id = :id
                """
            ),
            {
                "seq": posicao,
                "hanterior": hash_anterior,
                "hatual": novo_hash,
                "id": linha["id"],
            },
        )
        hash_anterior = novo_hash

    # --- 4. Verifica a cadeia NOVA antes de concluir -----------------------
    atualizadas = _ler_eventos(conn)
    if len(atualizadas) != len(ordenadas):
        raise CadeiaInconsistente("contagem de eventos mudou durante a migracao")
    por_seq = sorted(atualizadas, key=lambda r: r["sequencia"])
    anterior = GENESIS_HASH
    for linha in por_seq:
        if linha["hash_anterior"] != anterior:
            raise CadeiaInconsistente(
                f"cadeia nova quebrada em {linha['id']}"
            )
        esperado = hash_de(payload_novo(linha, linha["sequencia"], linha["hash_anterior"]))
        if esperado != linha["hash_atual"]:
            raise CadeiaInconsistente(
                f"hash novo nao confere em {linha['id']}"
            )
        anterior = linha["hash_atual"]

    # --- 5. Consolida a coluna criada em 0011 -----------------------------
    # `sequencia` nasceu anulável e sem unicidade. Só agora, com o histórico
    # reconstruído e validado, ela pode ser obrigatória e única.
    op.alter_column(
        "audit_event",
        "sequencia",
        existing_type=sa.BigInteger(),
        nullable=False,
        server_default=sa.text("nextval('audit_event_seq')"),
    )
    op.create_unique_constraint(
        "uq_audit_event_sequencia", "audit_event", ["sequencia"]
    )
    op.create_check_constraint(
        "ck_audit_event_sequencia_positiva", "audit_event", "sequencia >= 1"
    )
    # Realinha a SEQUENCE ao final do histórico, evitando colisão futura.
    conn.execute(
        sa.text("SELECT setval('audit_event_seq', :v, false)"),
        {"v": len(ordenadas) + 1},
    )

    # --- 6. Estado transacional da cadeia ---------------------------------
    op.create_table(
        "audit_chain_state",
        sa.Column("chain_id", sa.String(64), primary_key=True),
        sa.Column(
            "last_sequencia", sa.BigInteger(), nullable=False, server_default="0"
        ),
        sa.Column("last_hash", sa.String(64), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "last_sequencia >= 0", name="ck_chain_state_sequencia"
        ),
        sa.CheckConstraint(
            "(last_sequencia = 0) = (last_hash IS NULL)",
            name="ck_chain_state_coerente",
        ),
    )
    conn.execute(
        sa.text(
            """
            INSERT INTO audit_chain_state (chain_id, last_sequencia, last_hash,
                                           updated_at)
            VALUES (:chain_id, :seq, :hash, now())
            """
        ),
        {
            "chain_id": CHAIN_ID,
            "seq": len(ordenadas),
            "hash": hash_anterior if ordenadas else None,
        },
    )

    # --- 6. Reativa o trigger e encerra -----------------------------------
    op.execute("ALTER TABLE audit_event ENABLE TRIGGER trg_audit_event_append_only")


def downgrade() -> None:
    conn = op.get_bind()
    op.execute("ALTER TABLE audit_event DISABLE TRIGGER trg_audit_event_append_only")

    linhas = _ler_eventos(conn)
    ordenadas = sorted(linhas, key=lambda r: r["sequencia"])

    # Volta ao formato legado: remove `sequencia` do payload e rencadeia.
    hash_anterior = GENESIS_HASH
    for linha in ordenadas:
        legado = payload_legado(linha)
        legado["hash_anterior"] = hash_anterior
        legado_hash = hash_de(legado)
        conn.execute(
            sa.text(
                "UPDATE audit_event SET hash_anterior = :ha, hash_atual = :hh "
                "WHERE id = :id"
            ),
            {"ha": hash_anterior, "hh": legado_hash, "id": linha["id"]},
        )
        hash_anterior = legado_hash

    op.drop_table("audit_chain_state")
    op.execute("ALTER TABLE audit_event ENABLE TRIGGER trg_audit_event_append_only")

    # Devolve a coluna ao estado em que 0011 a deixou (anulável, sem unicidade),
    # para que o downgrade de 0011 possa removê-la.
    op.execute("ALTER TABLE audit_event DISABLE TRIGGER trg_audit_event_append_only")
    op.drop_constraint(
        "ck_audit_event_sequencia_positiva", "audit_event", type_="check"
    )
    op.drop_constraint("uq_audit_event_sequencia", "audit_event", type_="unique")
    op.alter_column(
        "audit_event",
        "sequencia",
        existing_type=sa.BigInteger(),
        nullable=True,
        server_default=None,
    )
    op.execute("ALTER TABLE audit_event ENABLE TRIGGER trg_audit_event_append_only")
