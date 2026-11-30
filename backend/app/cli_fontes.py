"""Comandos de linha de comando para fontes CCEE e ONS MCP.

Uso:
    python -m app.cli fontes-discover [--fonte CCEE|ONS]
    python -m app.cli fontes-check [--fonte CCEE|ONS]
    python -m app.cli fontes-status
    python -m app.cli ingerir-ccee-pld --desde 2026 --ate 2026 [--limite N]
    python -m app.cli ingerir-ons-mcp --desde 2025-09-01 --ate 2025-09-02

Nenhuma ingestão roda no startup do FastAPI. Tudo é comando explícito.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, text

from app.application.fontes import (
    descobrir_recursos,
    estado_das_fontes,
    verificar_fonte,
)
from app.application.ingestao_ccee import frescor, ingerir_pld
from app.core.db import sessao
from app.infrastructure.ons_mcp import (
    ClienteOnsMcp,
    data_de_referencia,
)

__all__ = ["main"]

#: Dataset MCP do constrained-off eolico, conforme contrato descoberto.
MCP_DATASET_COFF = "restricao_coff_eolica_usi"
MCP_DATASET_CMO = "cmo-semi-horario"


def _cmd_fontes_discover(args: argparse.Namespace) -> int:
    fontes = [args.fonte] if args.fonte else ["CCEE", "ONS"]
    codigo = 0
    for fonte in fontes:
        with sessao(f"discover-{fonte}") as s:
            try:
                recs = descobrir_recursos(s, fonte)
                print(f"=== {fonte}: {len(recs)} recursos descobertos ===")
                for r in recs:
                    print(
                        f"  {r.dataset:28} {(r.nome or '-'):32} "
                        f"formato={r.formato or '?':6} datastore={r.datastore_ativo}"
                    )
            except Exception as exc:  # noqa: BLE001
                print(f"=== {fonte}: FALHA — {type(exc).__name__}: {exc}", file=sys.stderr)
                codigo = 1
    return codigo


def _cmd_fontes_check(args: argparse.Namespace) -> int:
    fontes = [args.fonte] if args.fonte else ["CCEE", "ONS"]
    for fonte in fontes:
        with sessao(f"check-{fonte}") as s:
            r = verificar_fonte(s, fonte)
            print(f"=== {fonte} ===")
            print(f"  estado     : {r.estado.value}")
            print(f"  motivo     : {r.motivo}")
            print(f"  endpoint   : {r.endpoint}")
            print(f"  http       : {r.http_status}")
            print(f"  duracao    : {r.duracao_ms} ms")
            print(f"  operacional: {r.operacional}")
            for chave, valor in (r.detalhe or {}).items():
                print(f"  {chave:18}: {valor}")
    return 0


def _cmd_fontes_status(_: argparse.Namespace) -> int:
    with sessao("status") as s:
        for f in estado_das_fontes(s):
            print(f"=== {f['fonte']} ({f['nome']}) ===")
            print(f"  estado          : {f['estado']}")
            print(f"  motivo          : {f['motivo']}")
            print(f"  disponivel      : {f['disponivel']}")
            print(f"  verificado em   : {f['verificadoEm']}")
            print(f"  dados ate       : {f['dadosAte']}")
            print(f"  endpoint        : {f['endpoint']}")
            print(f"  recursos        : {f['recursosDescobertos']}")
            if f["ultimoCheck"]:
                uc = f["ultimoCheck"]
                print(f"  ultimo check    : {uc['estado']} ({uc['httpStatus']}) "
                      f"em {uc['executadoEm']}")
            print()
    return 0


def _cmd_ingerir_ccee(args: argparse.Namespace) -> int:
    desde = int(args.desde)
    ate = int(args.ate) if args.ate else desde
    if ate < desde:
        print("--ate deve ser >= --desde", file=sys.stderr)
        return 2

    total_inseridos = 0
    total_atualizados = 0
    for ano in range(desde, ate + 1):
        print(f"=== PLD {ano} ===")
        with sessao(f"ccee-{ano}") as s:
            try:
                r = ingerir_pld(
                    s, ano=ano, preferir_datastore=not args.csv, limite=args.limite
                )
            except Exception as exc:  # noqa: BLE001
                print(f"  FALHA: {type(exc).__name__}: {exc}", file=sys.stderr)
                return 1

        print(f"  resource      : {r.resource_nome} ({r.caminho})")
        print(f"  estado        : {r.estado}")
        print(f"  lidos/validos : {r.registros_lidos}/{r.registros_validos}")
        print(f"  rejeitados    : {r.registros_rejeitados}")
        print(f"  inseridos     : {r.registros_inseridos}")
        print(f"  atualizados   : {r.registros_atualizados}")
        print(f"  periodo       : {r.periodo_inicio} .. {r.periodo_fim}")
        print(f"  preco         : R$ {r.preco_min} .. {r.preco_max}")
        print(f"  submercados   : {r.submercados}")
        print(f"  hash artefato : {r.hash_artefato[:32]}...")
        total_inseridos += r.registros_inseridos
        total_atualizados += r.registros_atualizados

    print()
    print(f"TOTAL: {total_inseridos} inseridos, {total_atualizados} atualizados")
    return 0


def _cmd_ingerir_ons(args: argparse.Namespace) -> int:
    """Consulta o MCP e persiste o artefato derivado.

    Nao substitui o conector S3 existente (que continua primario para o volume
    historico). Aqui o objetivo e provar o caminho MCP: descoberta → contrato →
    SQL validado → paginacao → proveniencia.
    """
    inicio = date.fromisoformat(args.desde)
    fim = date.fromisoformat(args.ate) if args.ate else inicio + timedelta(days=1)

    cliente = ClienteOnsMcp()
    try:
        check = cliente.verificar()
        print(f"=== MCP ONS: {check.estado.value} ===")
        print(f"  {check.motivo}")
        if not check.operacional:
            return 1

        sql = (
            "SELECT id_subsistema, din_instante, "
            "TRY_CAST(val_cmo AS DOUBLE) AS cmo "
            "FROM read_parquet('s3://ons-aws-prod-opendata/dataset/cmo_tm/*.parquet', "
            "union_by_name=true) "
            f"WHERE din_instante >= '{inicio.isoformat()}' "
            f"AND din_instante < '{fim.isoformat()}' "
            "ORDER BY din_instante, id_subsistema"
        )
        print(f"  janela: {inicio} .. {fim}")

        linhas, paginas = cliente.consultar_tudo(sql, limit=args.limite_pagina)
        print(f"  paginas: {len(paginas)}")
        print(f"  linhas : {len(linhas)}")
        if linhas:
            print(f"  amostra: {linhas[0]}")
            print(f"  sources: {paginas[0].sources}")
            print(f"  dados ate: {data_de_referencia(paginas[-1])}")

        # Persiste o artefato derivado com proveniencia (sem tocar em event/preco).
        conteudo = json.dumps(
            {
                "consulta": {"sql": sql, "dataset": MCP_DATASET_CMO,
                             "inicio": inicio.isoformat(), "fim": fim.isoformat()},
                "proveniencia": {
                    "sources": paginas[0].sources if paginas else [],
                    "result_schema": paginas[0].result_schema if paginas else {},
                    "query_id": paginas[0].query_id if paginas else None,
                },
                "linhas": linhas,
            },
            ensure_ascii=False,
            default=str,
        ).encode("utf-8")

        import hashlib
        from uuid import uuid4

        from app.persistence.schema import Ingestion, RawArtifact

        with sessao("mcp-ons") as s:
            ing = Ingestion(
                id=f"ING-{uuid4().hex[:16]}",
                source_id="ONS",
                dataset=MCP_DATASET_CMO,
                modo="IDEMPOTENT",
                estado="COMPLETED",
                iniciado_em=datetime.now(UTC),
                concluido_em=datetime.now(UTC),
                registros_lidos=len(linhas),
                registros_validos=len(linhas),
            )
            s.add(ing)
            s.flush()
            digest = hashlib.sha256(conteudo).hexdigest()
            s.add(
                RawArtifact(
                    id=f"ART-{uuid4().hex[:16]}",
                    ingestion_id=ing.id,
                    nome_arquivo=f"mcp-{MCP_DATASET_CMO}-{inicio}-{fim}.json",
                    url_origem=cliente.endpoint,
                    tamanho_bytes=len(conteudo),
                    hash_sha256=digest,
                    content_type="application/json",
                    storage_key=f"ons-mcp/{digest}/result.json",
                    coletado_em=datetime.now(UTC),
                )
            )
            print(f"  artefato MCP preservado: {digest[:32]}...")

        return 0
    finally:
        cliente.fechar()


def _cmd_frescor(_: argparse.Namespace) -> int:
    with sessao("frescor") as s:
        for fonte in ("CCEE", "ONS"):
            print(f"=== freshness {fonte} ===")
            if fonte == "CCEE":
                f = frescor(s)
                print(f"  dados ate    : {f['dados_ate']}")
                print(f"  observacoes  : {f['total_observacoes']}")
                if f["horas_desde_ultimo_dado"] is not None:
                    print(f"  horas desde  : {f['horas_desde_ultimo_dado']:.1f}")
                    print(f"  atraso dias  : {f['atraso_dias']:.2f}")
            else:
                max_ini = s.execute(
                    select(func.max(text("event.inicio")))
                ).scalar_one_or_none()
                total = s.execute(
                    select(func.count()).select_from(text("event"))
                ).scalar_one()
                print(f"  dados ate    : {max_ini}")
                print(f"  eventos      : {total}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="FlexCurtail CLI")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("fontes-discover", help="descobre catalogos por API")
    p.add_argument("--fonte", choices=["CCEE", "ONS"])
    p.set_defaults(func=_cmd_fontes_discover)

    p = sub.add_parser("fontes-check", help="verifica conectividade das fontes")
    p.add_argument("--fonte", choices=["CCEE", "ONS"])
    p.set_defaults(func=_cmd_fontes_check)

    p = sub.add_parser("fontes-status", help="estado persistido das fontes")
    p.set_defaults(func=_cmd_fontes_status)

    p = sub.add_parser("ingerir-ccee-pld", help="ingere PLD horario da CCEE")
    p.add_argument("--desde", required=True, help="ano inicial (AAAA)")
    p.add_argument("--ate", help="ano final (AAAA), default = --desde")
    p.add_argument("--limite", type=int, default=None, help="corta registros (amostra)")
    p.add_argument("--csv", action="store_true", help="forca caminho CSV")
    p.set_defaults(func=_cmd_ingerir_ccee)

    p = sub.add_parser("ingerir-ons-mcp", help="consulta CMO via MCP do ONS")
    p.add_argument("--desde", required=True, help="AAAA-MM-DD")
    p.add_argument("--ate", help="AAAA-MM-DD")
    p.add_argument("--limite-pagina", type=int, default=1000)
    p.set_defaults(func=_cmd_ingerir_ons)

    p = sub.add_parser("frescor", help="freshness das fontes")
    p.set_defaults(func=_cmd_frescor)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001
        print(f"ERRO: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
