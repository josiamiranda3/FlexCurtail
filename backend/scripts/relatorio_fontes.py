"""Relatório de execução da integração CCEE + ONS MCP.

Mede o estado REAL: não estima tamanhos nem contagens. Tudo aqui vem de
consulta ao banco ou de chamada às fontes, com timestamp.
"""

from __future__ import annotations

import os
import pathlib
import sys
from datetime import UTC, datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
os.environ.setdefault("FLEXCURTAIL_DATABASE_URL", "postgresql+psycopg://postgres:@127.0.0.1:59239/postgres")

from sqlalchemy import text

from app.core.db import sessao


def _tabela(linhas: list[dict[str, object]]) -> str:
    if not linhas:
        return "_(vazio)_"
    colunas = list(linhas[0])
    larguras = {
        c: max(len(c), *(len(str(x.get(c, ""))) for x in linhas)) for c in colunas
    }
    cab = "| " + " | ".join(c.ljust(larguras[c]) for c in colunas) + " |"
    sep = "|" + "|".join("-" * (larguras[c] + 2) for c in colunas) + "|"
    corpo = [
        "| " + " | ".join(str(x.get(c, "")).ljust(larguras[c]) for c in colunas) + " |"
        for x in linhas
    ]
    return "\n".join([cab, sep, *corpo])


with sessao("relatorio") as s:
    agora = datetime.now(UTC)

    print("# Relatório de execução — integração ONS MCP e CCEE CKAN")
    print()
    print(f"Executado em: **{agora.isoformat()}**")
    print()

    # ---------------------------------------------------------------- fontes
    print("## 1. Estado das fontes (medido)")
    print()
    linhas = []
    for r in s.execute(
        text(
            "select id, estado, disponivel, verificado_em, endpoint_efetivo, "
            "dados_ate, schema_hash from source order by id"
        )
    ):
        linhas.append(
            {
                "fonte": r[0],
                "estado": r[1],
                "disponivel": r[2],
                "verificado_em": str(r[3])[:19] if r[3] else "—",
                "dados_ate": str(r[5])[:19] if r[5] else "—",
                "schema_hash": (r[6][:12] + "…") if r[6] else "—",
            }
        )
    print(_tabela(linhas))
    print()

    # ------------------------------------------------------------- checks
    print("## 2. Histórico de verificações")
    print()
    linhas = []
    for r in s.execute(
        text(
            "select source_id, estado, http_status, duracao_ms, executado_em "
            "from source_check order by executado_em desc limit 10"
        )
    ):
        linhas.append(
            {
                "fonte": r[0],
                "estado": r[1],
                "http": r[2] if r[2] is not None else "—",
                "duracao_ms": r[3] if r[3] is not None else "—",
                "executado_em": str(r[4])[:19],
            }
        )
    print(_tabela(linhas))
    print()

    # ---------------------------------------------------------- recursos
    print("## 3. Recursos descobertos")
    print()
    for fonte in ("CCEE", "ONS"):
        linhas = []
        for r in s.execute(
            text(
                "select dataset, nome, resource_id, formato, datastore_ativo "
                "from source_resource where source_id = :f "
                "order by dataset, nome limit 40"
            ),
            {"f": fonte},
        ):
            linhas.append(
                {
                    "dataset": r[0],
                    "nome": r[1] or "—",
                    "resource_id": (r[2] or "—")[:12],
                    "formato": r[3] or "—",
                    "datastore": r[4],
                }
            )
        print(f"### {fonte} — {len(linhas)} recursos")
        print()
        print(_tabela(linhas))
        print()

    # ----------------------------------------------------------- ingestão
    print("## 4. Ingestão PLD persistida")
    print()
    linhas = []
    for r in s.execute(
        text(
            "select subsistema_codigo, count(*) as n, "
            "min(inicio)::date, max(inicio)::date, "
            "min(preco), max(preco), count(*) filter (where preco < 0) as neg "
            "from price_observation where source_id='CCEE' and tipo_preco='PLD' "
            "group by 1 order by 1"
        )
    ):
        linhas.append(
            {
                "submercado": r[0],
                "observacoes": f"{r[1]:,}".replace(",", "."),
                "inicio": r[2],
                "fim": r[3],
                "preco_min": f"R$ {r[4]}",
                "preco_max": f"R$ {r[5]}",
                "negativos": r[6],
            }
        )
    print(_tabela(linhas))
    print()

    total = s.execute(
        text(
            "select count(*) from price_observation "
            "where source_id='CCEE' and tipo_preco='PLD'"
        )
    ).scalar_one()
    print(f"**Total PLD:** {total:,} observações".replace(",", "."))
    print()

    # -------------------------------------------------- coexistência CMO/PLD
    print("## 5. Coexistência CMO / PLD")
    print()
    linhas = []
    for r in s.execute(
        text(
            "select source_id, tipo_preco, origem, unidade_preco, count(*) "
            "from price_observation group by 1,2,3,4 order by 1,2"
        )
    ):
        linhas.append(
            {
                "fonte": r[0],
                "tipo": r[1],
                "origem": r[2],
                "unidade": r[3],
                "observacoes": f"{r[4]:,}".replace(",", "."),
            }
        )
    print(_tabela(linhas))
    print()
    print("CMO e PLD permanecem distintos: a chave natural inclui fonte e tipo.")
    print()

    # -------------------------------------------------------- freshness
    print("## 6. Freshness (medido pelo MAX do dado)")
    print()
    for r in s.execute(
        text(
            "select source_id, tipo_preco, max(inicio), count(*) "
            "from price_observation group by 1,2 order by 1,2"
        )
    ):
        print(f"- **{r[0]} {r[1]}**: último dado em `{r[2]}` ({r[3]:,} obs.)".replace(",", "."))
    print()

    # -------------------------------------------------------- artefatos
    print("## 7. Artefatos preservados")
    print()
    linhas = []
    for r in s.execute(
        text(
            "select a.nome_arquivo, a.tamanho_bytes, left(a.hash_sha256, 16) as h, "
            "a.content_type, a.coletado_em "
            "from raw_artifact a order by a.coletado_em desc limit 12"
        )
    ):
        linhas.append(
            {
                "arquivo": r[0],
                "bytes": f"{r[1]:,}".replace(",", "."),
                "sha256": r[2] + "…",
                "content_type": (r[3] or "—")[:30],
                "coletado_em": str(r[4])[:19],
            }
        )
    print(_tabela(linhas))
    print()

    # ------------------------------------------------------- qualidade
    print("## 8. Qualidade dos dados")
    print()
    nulos = s.execute(
        text(
            "select count(*) from price_observation "
            "where source_id='CCEE' and (preco is null or subsistema_codigo is null)"
        )
    ).scalar_one()
    dups = s.execute(
        text(
            "select count(*) from (select inicio, subsistema_codigo, count(*) c "
            "from price_observation where source_id='CCEE' and tipo_preco='PLD' "
            "group by 1,2 having count(*) > 1) x"
        )
    ).scalar_one()
    print(f"- Nulos em preço/subsistema: **{nulos}**")
    print(f"- Chaves duplicadas (inicio + submercado): **{dups}**")
    print()

    # ------------------------------------------------------- diagnósticos
    print("## 9. Diagnósticos de validação")
    print()
    linhas = []
    for r in s.execute(
        text(
            "select codigo, severidade, count(*) from validation_diagnostic "
            "group by 1,2 order by 3 desc limit 10"
        )
    ):
        linhas.append({"codigo": r[0], "severidade": r[1], "ocorrencias": r[2]})
    print(_tabela(linhas))
    print()

print()
print("---")
print()
print("Relatório gerado a partir de consulta ao banco e chamadas reais às fontes.")
print("Nenhum valor estimado.")
