"""Inventário de contagens: cada categoria medida separadamente.

O relatório anterior misturava 222.096 e 222.097 como se fossem o mesmo número.
Não são: um é o volume da fonte ONS, o outro inclui um evento do fixture de
teste. Este script mede cada categoria e explica a diferença por ORIGEM — nunca
ajustando números para coincidir.

Uso:
    python scripts/contagens.py
"""

import os

os.environ.setdefault(
    'FLEXCURTAIL_DATABASE_URL',
    'postgresql+psycopg://postgres:@127.0.0.1:51640/postgres',
)
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from datetime import UTC, datetime

from sqlalchemy import func, select

from app.core.db import sessao
from app.persistence.schema import (
    Event,
    Ingestion,
    PriceObservation,
    RawArtifact,
    Reconciliation,
    ValidationDiagnostic,
)

FONTE_SINTETICA = "SYNTH-DEMO"
FIXTURE_PREFIXO = "EVT-TEST-"


def secao(n: int, titulo: str) -> None:
    print()
    print("=" * 78)
    print(f"[{n}] {titulo}")
    print("=" * 78)


with sessao() as s:
    secao(1, "INGESTAO — o que cada execucao leu")
    for i in s.execute(select(Ingestion).order_by(Ingestion.iniciado_em)).scalars():
        print(
            f"  {i.dataset:30} estado={i.estado:10} "
            f"lidos={i.registros_lidos:>7} validos={i.registros_validos:>7} "
            f"rejeitados={i.registros_rejeitados:>4} duplicados={i.registros_duplicados:>3}"
        )

    secao(2, "ARTEFATOS — originais preservados com hash")
    for a in s.execute(select(RawArtifact)).scalars():
        print(
            f"  {a.nome_arquivo:42} {a.hash_sha256[:16]}... "
            f"{a.tamanho_bytes:>13,} bytes"
        )

    secao(3, "PERSISTIDO — linhas efetivamente gravadas")
    n_eventos = s.execute(select(func.count()).select_from(Event)).scalar_one()
    n_precos = s.execute(
        select(func.count()).select_from(PriceObservation)
    ).scalar_one()
    print(f"  event              : {n_eventos:>9,}")
    print(f"  price_observation  : {n_precos:>9,}")

    secao(4, "POR ORIGEM — separacao real / sintetico / fixture")
    # Tres categorias MUTUAMENTE EXCLUSIVAS. O fixture de teste tambem tem
    # origem REAL e source ONS, entao precisa ser SUBTRAIDO — senao seria
    # contado duas vezes e o total nao fecharia.
    n_ons_total = s.execute(
        select(func.count())
        .select_from(Event)
        .where(Event.origem == "REAL")
        .where(Event.source_id == "ONS")
    ).scalar_one()
    n_fixture = s.execute(
        select(func.count())
        .select_from(Event)
        .where(Event.id.like(f"{FIXTURE_PREFIXO}%"))
    ).scalar_one()
    n_sint = s.execute(
        select(func.count())
        .select_from(Event)
        .where(Event.origem == "SYNTHETIC")
    ).scalar_one()

    n_ons = n_ons_total - n_fixture
    print(f"  event ONS (dados reais)      : {n_ons:>9,}")
    print(f"  event fixture de teste       : {n_fixture:>9,}  (prefixo {FIXTURE_PREFIXO})")
    print(f"  event sintetico              : {n_sint:>9,}  (fonte {FONTE_SINTETICA})")
    print(f"  ------------------------------ {'-' * 9}")
    total_categorias = n_ons + n_fixture + n_sint
    print(f"  total                        : {total_categorias:>9,}")
    assert total_categorias == n_eventos, (
        f"categorias nao somam o total: {n_ons}+{n_fixture}+{n_sint} != {n_eventos}"
    )

    secao(5, "RECONCILIACAO — associacoes por veredito")
    for veredito, qtd in s.execute(
        select(Reconciliation.veredito, func.count())
        .group_by(Reconciliation.veredito)
        .order_by(func.count().desc())
    ).all():
        print(f"  {veredito:26} : {qtd:>9,}")

    secao(6, "DIAGNOSTICOS — linhas rejeitadas, com motivo")
    n_diag = s.execute(
        select(func.count()).select_from(ValidationDiagnostic)
    ).scalar_one()
    print(f"  validation_diagnostic : {n_diag:>9,}")

    secao(7, "ESCOPO DA RECONCILIACAO — nao e o total da base")
    min_i, max_f = s.execute(select(func.min(Event.inicio), func.max(Event.fim))).one()
    print(f"  base inteira (min..max)  : {min_i} .. {max_f}")

    inicio_dia = datetime(2025, 9, 1, tzinfo=UTC)
    fim_dia = datetime(2025, 9, 2, tzinfo=UTC)
    n_dia = s.execute(
        select(func.count())
        .select_from(Event)
        .where(Event.inicio >= inicio_dia)
        .where(Event.inicio < fim_dia)
    ).scalar_one()
    print(f"  eventos em 2025-09-01    : {n_dia:>9,}  <- escopo reconciliado")

    n_assoc = s.execute(
        select(func.count()).select_from(Reconciliation)
    ).scalar_one()
    print(f"  associacoes gravadas     : {n_assoc:>9,}  (acumulado, varias execucoes)")

    secao(8, "DIVERGENCIAS EXPLICADAS")
    print(f"""
  O volume da fonte ONS e {n_ons:,} eventos; o total de linhas em `event` e
  {n_eventos:,} porque a base inclui {n_fixture:,} linha(s) do fixture de teste de API e
  {n_sint:,} linha(s) sintetica(s). Somar tudo e chamar de "dados ONS" seria erro.

  A reconciliacao cobre UM DIA (2025-09-01): {n_dia:,} eventos no escopo.
  A API limita a 31 dias por execucao, entao reconciliar os 222 mil exigiria
  multiplas execucoes — o que e comportamento esperado, nao falha.

  `associacoes gravadas` ({n_assoc:,}) acumula execucoes e inclui as atualizadas,
  por isso pode diferir do total de eventos do escopo.
""")
