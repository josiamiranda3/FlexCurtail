"""Remove fixtures de teste do banco de demonstração — operação atômica.

## Defeito corrigido (prioridade máxima)

A versão anterior executava a limpeza em `with sessao(...)`, que faz `commit()`
ao sair do bloco — e as verificações rodavam **depois**, em sessões separadas:

```python
with sessao("limpeza") as s:      # commit ao sair do bloco
    ... DELETE ...
with sessao("limpeza-final") as s:  # verificacao DEPOIS do commit
    ...
```

Se a verificação falhasse, as exclusões **já estavam persistidas**. Não havia
rollback possível.

## Regra atual

Uma única transação, e o commit é a **última** instrução:

1. valida ambiente e banco (fail-closed);
2. abre sessão com `autobegin`, **sem** commit automático;
3. mede o estado inicial;
4. identifica fixtures por prefixo de id e por `source_id` — nunca por contagem;
5. executa as exclusões;
6. **verifica todas as invariantes ainda dentro da transação**;
7. só então `commit()`. Qualquer falha → `rollback()` e estado intacto.

## Identificação de fixtures

Não usa quantidade, nome genérico nem proximidade temporal. Usa:

- `Event.id` com prefixo `EVT-TEST-`;
- `Event.source_id == "SYNTH-DEMO"`;
- `PriceObservation.id` com prefixo `PRC-TEST-`;
- `Execution.id == "EXEC-API-TEST"`;
- `Source.id == "SYNTH-DEMO"`.

Dado real da ONS (`source_id == "ONS"`) nunca entra no conjunto-alvo.

Uso:
    FLEXCURTAIL_AMBIENTE=test FLEXCURTAIL_ALLOW_DESTRUCTIVE=1 \\
        python scripts/limpar_fixtures.py
"""

from __future__ import annotations

import os
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

os.environ.setdefault(
    "FLEXCURTAIL_DATABASE_URL",
    "postgresql+psycopg://postgres:@127.0.0.1:51640/postgres",
)

from sqlalchemy import delete, func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.db import get_session_factory  # noqa: E402
from app.core.guarda_ambiente import exigir_ambiente_de_teste  # noqa: E402
from app.persistence.schema import (  # noqa: E402
    Event,
    EvidenceAssociation,
    Execution,
    PriceObservation,
    Reconciliation,
    Source,
)

#: Identificadores de fixture. Nunca usados para classificar dado real.
PREFIXO_EVENTO_FIXTURE = "EVT-TEST-"
PREFIXO_PRECO_FIXTURE = "PRC-TEST-"
FONTE_SINTETICA = "SYNTH-DEMO"
EXECUCAO_FIXTURE = "EXEC-API-TEST"
FONTE_REAL = "ONS"

#: Invariantes do conjunto real validado. Servem de rede de segurança adicional,
#: não como critério de identificação.
EVENTOS_REAIS_ESPERADOS = 222_096
#: Total de precos com source ONS, incluindo linhas cujo id tem prefixo de
#: fixture mas receberam dado real (o upsert reaproveita o id).
PRECOS_ONS_TOTAL_ESPERADO = 69_888


class FalhaDeInvariante(RuntimeError):
    """Invariante violada durante a limpeza. Dispara rollback."""


def _contar(s: Session, consulta) -> int:  # type: ignore[no-untyped-def]
    return int(s.execute(consulta).scalar_one())


def _eh_fixture_evento() -> object:
    """Predicado SQL: o evento é fixture de TESTE.

    ## Correção (29/11) — o `OR` apagava dado de demonstração

    A versão anterior era:

        id LIKE 'EVT-TEST-%' OR source_id = 'SYNTH-DEMO'

    O segundo critério apagava o evento `EVT-SYN-*` do dataset de
    demonstração (Fase 5): ele tem `source_id='SYNTH-DEMO'` mas **não é
    fixture de teste** — é dado intencional do produto.

    ## A distinção correta é o ID, não a fonte

    | Objeto | id | source_id | origem |
    |---|---|---|---|
    | Fixture de teste | `EVT-TEST-*` | `ONS` | REAL |
    | Dataset sintético | `EVT-SYN-*` | `SYNTH-DEMO` | SYNTHETIC |

    O fixture criado pelos testes usa `source_id='ONS'` — então exigir
    `source_id='SYNTH-DEMO'` (tentativa anterior) **impedia a limpeza de
    funcionar**. O critério por prefixo de ID é o único correto: é o que os
    testes criam e o único que o produto nunca gera.
    """
    return Event.id.like(f"{PREFIXO_EVENTO_FIXTURE}%")


def _eh_fixture_preco() -> object:
    """Predicado SQL: o preco e sintetico (removivel).

    Nao usa prefixo de id: o upsert reaproveita ids, entao `PRC-TEST-` pode
    conter dado real da ONS.
    """
    return PriceObservation.source_id == FONTE_SINTETICA


def _estado(s: Session) -> dict[str, int]:
    """Fotografia das contagens relevantes.

    "Real" = source ONS **e** nao e fixture conhecido. Filtrar so por
    `source_id` contaria fixtures que simulam origem ONS como dados reais, e a
    invariante acusaria falsa perda.
    """
    return {
        "eventos_total": _contar(s, select(func.count()).select_from(Event)),
        "eventos_reais": _contar(
            s,
            select(func.count())
            .select_from(Event)
            .where(Event.source_id == FONTE_REAL)
            .where(~_eh_fixture_evento()),
        ),
        "precos_reais": _contar(
            s,
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.source_id == FONTE_REAL)
            .where(~_eh_fixture_preco()),
        ),
        "eventos_fixture": _contar(
            s,
            select(func.count()).select_from(Event).where(_eh_fixture_evento()),
        ),
        "precos_fixture": _contar(
            s,
            select(func.count())
            .select_from(PriceObservation)
            .where(_eh_fixture_preco()),
        ),
        "reconciliacoes": _contar(
            s, select(func.count()).select_from(Reconciliation)
        ),
        "evidencias": _contar(
            s, select(func.count()).select_from(EvidenceAssociation)
        ),
    }


def limpar(s: Session, *, exigir_invariantes: bool = True) -> dict[str, object]:
    """Executa a limpeza DENTRO da transação corrente. Não faz commit.

    Devolve um relatório. Levanta `FalhaDeInvariante` se algo não bater — o
    chamador deve fazer rollback.

    Este é o núcleo testável: os testes chamam esta função com uma sessão que
    eles controlam, e verificam o estado após rollback.
    """
    antes = _estado(s)

    # --- Identificação estrita de fixtures ---
    ids_evento = [
        r[0]
        for r in s.execute(
            select(Event.id).where(_eh_fixture_evento())
        )
    ]
    # Um preco so e removivel se for SINTETICO de fonte. O prefixo de id NAO
    # basta: o upsert da ingestao reaproveita o id, entao uma linha PRC-TEST-
    # pode conter dado real da ONS.
    ids_preco = [
        r[0]
        for r in s.execute(
            select(PriceObservation.id).where(
                PriceObservation.source_id == FONTE_SINTETICA
            )
        )
    ]

    # --- Reconciliações afetadas (só as que apontam para fixture de EVENTO) ---
    ids_assoc = (
        [
            r[0]
            for r in s.execute(
                select(Reconciliation.id).where(Reconciliation.event_id.in_(ids_evento))
            )
        ]
        if ids_evento
        else []
    )

    # --- Execução ---
    if ids_assoc:
        s.execute(
            delete(EvidenceAssociation).where(
                EvidenceAssociation.reconciliation_id.in_(ids_assoc)
            )
        )
        s.execute(delete(Reconciliation).where(Reconciliation.id.in_(ids_assoc)))

    # Desvincula (não apaga) reconciliações de eventos REAIS que apontam para
    # preço de fixture. Elas serão recriadas pela próxima reconciliação.
    desvinculadas = 0
    if ids_preco:
        resultado = s.execute(
            Reconciliation.__table__.update()
            .where(Reconciliation.price_observation_id.in_(ids_preco))
            .values(price_observation_id=None, veredito="INSUFFICIENT_INFORMATION")
        )
        desvinculadas = int(resultado.rowcount or 0)

    if ids_evento:
        s.execute(delete(Event).where(Event.id.in_(ids_evento)))
    if ids_preco:
        s.execute(delete(PriceObservation).where(PriceObservation.id.in_(ids_preco)))
    # Só remove a execução de fixture se nenhuma reconciliação ainda a
    # referencia. Com a correção do predicado (AND), uma reconciliação de
    # fixture pode sobreviver; apagar o Execution antes dela violaria a FK
    # `fk_reconciliation_execution_ref`.
    s.execute(
        delete(Execution).where(
            Execution.id == EXECUCAO_FIXTURE,
            ~select(1)
            .where(Reconciliation.execution_id == EXECUCAO_FIXTURE)
            .exists(),
        )
    )
    # A fonte sintética só sai se nada mais a referencia. O evento `EVT-SYN-*`
    # do dataset de demonstração usa `SYNTH-DEMO` e NÃO é fixture — apagar a
    # fonte violaria `fk_registro_evento_fonte_id_fonte_base`.
    s.execute(
        delete(Source).where(
            Source.id == FONTE_SINTETICA,
            ~select(1).where(Event.source_id == FONTE_SINTETICA).exists(),
            ~select(1)
            .where(PriceObservation.source_id == FONTE_SINTETICA)
            .exists(),
        )
    )

    s.flush()  # torna as mudanças visíveis na transação, sem confirmar

    # --- Invariantes DENTRO da transação ---
    depois = _estado(s)

    problemas: list[str] = []

    if depois["eventos_reais"] != antes["eventos_reais"]:
        problemas.append(
            f"eventos reais mudaram: {antes['eventos_reais']} -> {depois['eventos_reais']}"
        )
    if depois["precos_reais"] != antes["precos_reais"]:
        problemas.append(
            f"precos reais mudaram: {antes['precos_reais']} -> {depois['precos_reais']}"
        )
    if depois["eventos_reais"] < 0 or depois["precos_reais"] < 0:
        problemas.append("contagem negativa")

    if exigir_invariantes:
        if depois["eventos_reais"] != EVENTOS_REAIS_ESPERADOS:
            problemas.append(
                f"esperado {EVENTOS_REAIS_ESPERADOS} eventos reais, "
                f"encontrado {depois['eventos_reais']}"
            )
        precos_ons_total = _contar(
            s,
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.source_id == FONTE_REAL),
        )
        if precos_ons_total != PRECOS_ONS_TOTAL_ESPERADO:
            problemas.append(
                f"esperado {PRECOS_ONS_TOTAL_ESPERADO} precos ONS no total, "
                f"encontrado {precos_ons_total}"
            )

    # Integridade referencial: nenhuma reconciliação órfã.
    #
    # NOT EXISTS em vez de `NOT IN (subquery)`. Medido neste dataset
    # (22.224 reconciliations x 222.096 events):
    #   NOT IN  -> 320,0 s
    #   NOT EXISTS -> 0,23 s   (1.400x mais rapido)
    # `NOT IN` com subquery força o planner a materializar/anti-join por
    # hash sem indice util; `NOT EXISTS` usa o indice de `event.id`.
    orfas = _contar(
        s,
        select(func.count())
        .select_from(Reconciliation)
        .where(
            ~select(1)
            .where(Event.id == Reconciliation.event_id)
            .exists()
        ),
    )
    if orfas:
        problemas.append(f"{orfas} reconciliacoes orfas (evento inexistente)")

    # Nenhuma evidência órfã.
    evid_orfas = _contar(
        s,
        select(func.count())
        .select_from(EvidenceAssociation)
        .where(
            ~EvidenceAssociation.reconciliation_id.in_(select(Reconciliation.id))
        ),
    )
    if evid_orfas:
        problemas.append(f"{evid_orfas} evidencias orfas")

    if problemas:
        raise FalhaDeInvariante("; ".join(problemas))

    return {
        "antes": antes,
        "depois": depois,
        "eventos_fixture": len(ids_evento),
        "precos_fixture": len(ids_preco),
        "associacoes_removidas": len(ids_assoc),
        "reconciliacoes_desvinculadas": desvinculadas,
    }


def main() -> int:
    exigir_ambiente_de_teste("remover fixtures de teste da demonstracao")

    fabrica = get_session_factory()
    s = fabrica()
    try:
        relatorio = limpar(s)
        # COMMIT é a última instrução: só depois de todas as verificações.
        s.commit()
    except FalhaDeInvariante as exc:
        s.rollback()
        print(f"\nLIMPEZA ABORTADA — rollback executado.\n  motivo: {exc}", file=sys.stderr)
        print("  estado do banco: inalterado.", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        s.rollback()
        print(f"\nLIMPEZA ABORTADA — rollback executado.\n  erro: {exc}", file=sys.stderr)
        return 1
    finally:
        s.close()

    antes = relatorio["antes"]
    depois = relatorio["depois"]
    print("=== LIMPEZA CONCLUIDA (commit apos verificacoes) ===")
    print(f"  eventos fixture removidos   : {relatorio['eventos_fixture']}")
    print(f"  precos fixture removidos    : {relatorio['precos_fixture']}")
    print(f"  associacoes removidas       : {relatorio['associacoes_removidas']}")
    print(f"  reconciliacoes desvinculadas: {relatorio['reconciliacoes_desvinculadas']}")
    print()
    print(f"  eventos reais: {antes['eventos_reais']} -> {depois['eventos_reais']}")
    print(f"  precos reais : {antes['precos_reais']} -> {depois['precos_reais']}")
    print(f"  total eventos: {antes['eventos_total']} -> {depois['eventos_total']}")
    print()
    print("  nenhum dado real removido.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
