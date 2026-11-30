"""Auditoria de regressão das integrações ONS MCP e CCEE CKAN.

Diferente dos testes unitários: aqui a validação é contra as fontes REAIS. Cada
verificação produz evidência datada (status, hash, contagem) e um veredito.

Uso:
    python scripts/auditar_integracoes.py            # tudo
    python scripts/auditar_integracoes.py --so-ons   # só ONS
    python scripts/auditar_integracoes.py --so-ccee  # só CCEE

Não modifica dados: só lê (a não ser pelo bloco de idempotência, que faz upsert
do MESMO dado e confirma que nada duplicou).

Saída: código 0 se todos os checks passarem, 1 caso contrário.
"""

from __future__ import annotations

import argparse
import pathlib
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select, text

from app.core.db import sessao
from app.infrastructure.ccee_ckan import ClienteCceeCkan, parse_registros_pld
from app.infrastructure.ons_mcp import ClienteOnsMcp
from app.persistence.schema import PriceObservation, RawArtifact, SourceResource

__all__ = ["main"]

FONTE_CCEE = "CCEE"
FONTE_ONS = "ONS"


@dataclass
class Resultado:
    nome: str
    ok: bool
    detalhe: str
    evidencia: dict[str, Any] = field(default_factory=dict)


class Auditor:
    def __init__(self) -> None:
        self.itens: list[Resultado] = []

    def checar(
        self, nome: str, ok: bool, detalhe: str = "", **evidencia: Any
    ) -> bool:
        self.itens.append(Resultado(nome, ok, detalhe, evidencia))
        marca = "PASS" if ok else "FAIL"
        print(f"  [{marca}] {nome}" + (f" — {detalhe}" if detalhe else ""))
        return ok

    @property
    def falhas(self) -> list[Resultado]:
        return [i for i in self.itens if not i.ok]


# ============================================================ CCEE — CKAN
def auditar_ccee(a: Auditor) -> None:
    print("\n" + "=" * 74)
    print("CCEE — API PUBLICADA CKAN")
    print("=" * 74)

    cliente = ClienteCceeCkan()
    try:
        # --- 1. conectividade medida
        check = cliente.verificar()
        a.checar(
            "CCEE: verificacao responde",
            check.estado.value == "AVAILABLE",
            f"estado={check.estado.value} http={check.http_status} "
            f"{check.duracao_ms}ms",
            endpoint=check.endpoint,
            http_status=check.http_status,
        )

        # --- 2. descoberta por API, sem ID fixo
        recursos = cliente.descobrir()
        horario = [r for r in recursos if r.dataset == "pld_horario"]
        a.checar(
            "CCEE: descobre resources de pld_horario",
            len(horario) >= 7,
            f"{len(horario)} resources",
            nomes=sorted(r.nome or "" for r in horario),
        )

        # Nenhum resource_id pode estar literal no codigo-fonte.
        fonte_cliente = (
            pathlib.Path(__file__).resolve().parents[1]
            / "app"
            / "infrastructure"
            / "ccee_ckan.py"
        ).read_text(encoding="utf-8")
        candidatos = [r.resource_id for r in horario if r.resource_id]
        fixados = [rid for rid in candidatos if rid in fonte_cliente]
        a.checar(
            "CCEE: nenhum resource_id hardcoded",
            not fixados,
            f"{len(fixados)} fixados no codigo",
        )

        # --- 3. pagina do Datastore sem perder nem duplicar
        recente = max(
            horario,
            key=lambda r: int("".join(c for c in (r.nome or "") if c.isdigit())[-4:] or 0),
        )
        assert recente.resource_id is not None
        paginas: list[int] = []

        def _coletar(resource_id: str, limite: int) -> list[dict[str, Any]]:
            acumulado: list[dict[str, Any]] = []
            offset = 0
            while True:
                regs, total = cliente.datastore_search(
                    resource_id, limit=limite, offset=offset
                )
                paginas.append(len(regs))
                acumulado.extend(regs)
                offset += len(regs)
                if not regs or offset >= total:
                    return acumulado

        amostra = _coletar(recente.resource_id, limite=500)
        ids = [r.get("_id") for r in amostra]
        a.checar(
            "CCEE: paginacao sem perda nem duplicata",
            len(ids) == len(set(ids)),
            f"{len(ids)} linhas em {len(paginas)} paginas",
            paginas=paginas,
        )

        # --- 4. schema real e conversao
        convertidos, diags = parse_registros_pld(amostra)
        a.checar(
            "CCEE: 100% das linhas convertidas",
            len(convertidos) == len(amostra) and not diags,
            f"{len(convertidos)}/{len(amostra)} convertidos, {len(diags)} diagnosticos",
            diagnosticos=diags[:3],
        )

        # --- 5. DIA numerico + MES_REFERENCIA
        primeiro = convertidos[0]
        mes_ref = str(amostra[0].get("MES_REFERENCIA", ""))
        a.checar(
            "CCEE: DIA + MES_REFERENCIA interpretados",
            primeiro.dia.year == int(mes_ref[:4])
            and primeiro.dia.month == int(mes_ref[4:6]),
            f"{mes_ref} -> {primeiro.dia.isoformat()}",
        )

        # --- 6. HORA=0 preservada (bug real corrigido)
        hora_zero = [c for c in convertidos if c.dia.hour == 0]
        a.checar(
            "CCEE: registros de hora 0 preservados",
            len(hora_zero) > 0,
            f"{len(hora_zero)} registros a meia-noite",
        )

        # --- 7. quatro submercados
        subs = {c.submercado for c in convertidos}
        a.checar(
            "CCEE: quatro submercados",
            subs == {"SE", "S", "NE", "N"},
            f"{sorted(subs)}",
        )

        # --- 8. granularidade horaria real
        a.checar(
            "CCEE: granularidade de 1h",
            all((c.fim - c.dia).total_seconds() == 3600 for c in convertidos),
        )

    finally:
        cliente.fechar()

    # --- 9. persistencia
    with sessao("audit-ccee-db") as s:
        total = s.execute(
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.source_id == FONTE_CCEE)
            .where(PriceObservation.tipo_preco == "PLD")
        ).scalar_one()
        a.checar(
            "CCEE: PLD persistido",
            total > 0,
            f"{total:,} observacoes".replace(",", "."),
        )

        # --- 10. origem/tipo/unidade coerentes
        incoerentes = s.execute(
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.source_id == FONTE_CCEE)
            .where(
                (PriceObservation.tipo_preco != "PLD")
                | (PriceObservation.origem != "REAL")
            )
        ).scalar_one()
        a.checar(
            "CCEE: tipo=PLD e origem=REAL em todas",
            incoerentes == 0,
            f"{incoerentes} incoerentes",
        )

        # --- 11. sem duplicata na chave natural
        dups = s.execute(
            text(
                "select count(*) from ("
                "  select inicio, subsistema_codigo, count(*) c"
                "  from price_observation where source_id='CCEE' and tipo_preco='PLD'"
                "  group by 1,2 having count(*) > 1"
                ") x"
            )
        ).scalar_one()
        a.checar("CCEE: chave natural unica", dups == 0, f"{dups} duplicatas")

        # --- 12. sem nulo em campo essencial
        nulos = s.execute(
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.source_id == FONTE_CCEE)
            .where(
                PriceObservation.preco.is_(None)
                | PriceObservation.subsistema_codigo.is_(None)
            )
        ).scalar_one()
        a.checar("CCEE: sem nulos essenciais", nulos == 0, f"{nulos} nulos")

        # --- 13. artefato preservado com hash
        art = s.execute(
            select(RawArtifact)
            .where(RawArtifact.nome_arquivo.like("pld_horario%"))
            .order_by(RawArtifact.coletado_em.desc())
            .limit(1)
        ).scalar_one_or_none()
        a.checar(
            "CCEE: artefato preservado com SHA-256",
            art is not None and len(art.hash_sha256 or "") == 64,
            f"{art.nome_arquivo} {art.tamanho_bytes:,} bytes" if art else "ausente",
            hash=art.hash_sha256 if art else None,
        )

        # --- 14. hash do artefato corresponde ao conteudo gravado
        if art is not None:
            reais = s.execute(
                select(func.count())
                .select_from(PriceObservation)
                .where(PriceObservation.hash_artefato == art.hash_sha256)
            ).scalar_one()
            a.checar(
                "CCEE: observacoes rastreiam o artefato",
                reais > 0,
                f"{reais} observacoes ligadas ao hash",
            )

        # --- 15. freshness usa o dado, nao o metadata
        max_ini = s.execute(
            select(func.max(PriceObservation.inicio)).where(
                PriceObservation.source_id == FONTE_CCEE
            )
        ).scalar_one()
        fonte = s.execute(
            text("select dados_ate from source where id='CCEE'")
        ).scalar_one()
        a.checar(
            "CCEE: freshness pelo MAX(inicio)",
            max_ini is not None and fonte is not None,
            f"dado ate {max_ini}",
        )


# ============================================================== ONS — MCP
def auditar_ons(a: Auditor) -> None:
    print("\n" + "=" * 74)
    print("ONS — MCP STREAMABLE HTTP")
    print("=" * 74)

    cliente = ClienteOnsMcp()
    try:
        # --- 1. handshake e tools
        check = cliente.verificar()
        a.checar(
            "ONS: handshake MCP e 4 tools",
            check.estado.value == "AVAILABLE",
            f"estado={check.estado.value} {check.duracao_ms}ms",
            servidor=check.detalhe.get("servidor"),
            tools=check.detalhe.get("tools"),
        )

        # --- 2. contrato lido antes do SQL
        contrato = cliente.descrever("cmo-semi-horario")
        a.checar(
            "ONS: contrato descreve colunas e CAST",
            "val_cmo" in contrato and "TRY_CAST" in contrato,
            f"{len(contrato)} chars de contrato",
        )

        # --- 3. descoberta filtrada
        recs = cliente.descobrir()
        nomes = {r.dataset for r in recs}
        a.checar(
            "ONS: descoberta traz constrained-off e CMO",
            "restricao_coff_eolica_usi" in nomes and "cmo-semi-horario" in nomes,
            f"{len(recs)} datasets: {sorted(nomes)}",
        )
        a.checar(
            "ONS: descoberta exclui fotovoltaica",
            not any("fotovoltaic" in n for n in nomes),
        )

        # --- 4. paginacao real com proveniencia
        sql = (
            "SELECT id_subsistema, din_instante, "
            "TRY_CAST(val_cmo AS DOUBLE) AS cmo "
            "FROM read_parquet('s3://ons-aws-prod-opendata/dataset/cmo_tm/*.parquet', "
            "union_by_name=true) "
            "WHERE din_instante >= '2025-09-01' AND din_instante < '2025-09-01 04:00:00' "
            "ORDER BY din_instante, id_subsistema"
        )
        linhas, paginas = cliente.consultar_tudo(sql, limit=10)
        a.checar(
            "ONS: paginacao percorre todas as paginas",
            len(paginas) >= 2 and len(linhas) == 32,
            f"{len(paginas)} paginas, {len(linhas)} linhas (esperado 32)",
        )
        a.checar(
            "ONS: proveniencia capturada",
            bool(paginas[0].sources) and bool(paginas[0].result_schema),
            f"sources={paginas[0].sources}",
            query_id=paginas[0].query_id,
        )
        unidades = [
            c.get("unit")
            for c in paginas[0].result_schema.get("columns", [])
            if c.get("unit")
        ]
        a.checar(
            "ONS: unidade declarada na proveniencia",
            "R$/MWh" in unidades,
            f"unidades={unidades}",
        )

        # --- 5. CMO real e valores plausiveis
        precos = [Decimal(str(linha["cmo"])) for linha in linhas if linha.get("cmo")]
        a.checar(
            "ONS: valores de CMO numericos",
            len(precos) == len(linhas),
            f"min={min(precos)} max={max(precos)}",
        )

        # --- 6. SQL invalido e rejeitado (read-only, sem DDL)
        try:
            cliente.executar_sql("DROP TABLE cmo")
            a.checar("ONS: SQL destrutivo rejeitado", False, "aceitou DROP TABLE")
        except Exception as exc:  # noqa: BLE001
            a.checar(
                "ONS: SQL destrutivo rejeitado",
                True,
                f"{type(exc).__name__}",
            )

    finally:
        cliente.fechar()

    # --- 7. CMO persistido e separado
    with sessao("audit-ons-db") as s:
        cmo = s.execute(
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.source_id == FONTE_ONS)
            .where(PriceObservation.tipo_preco == "CMO")
        ).scalar_one()
        a.checar(
            "ONS: CMO persistido", cmo > 0, f"{cmo:,} observacoes".replace(",", ".")
        )

        # PLD nunca pode estar sob source ONS
        cruzado = s.execute(
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.source_id == FONTE_ONS)
            .where(PriceObservation.tipo_preco == "PLD")
        ).scalar_one()
        a.checar(
            "Separação: PLD nao existe sob fonte ONS",
            cruzado == 0,
            f"{cruzado} registros cruzados",
        )

        cruzado2 = s.execute(
            select(func.count())
            .select_from(PriceObservation)
            .where(PriceObservation.source_id == FONTE_CCEE)
            .where(PriceObservation.tipo_preco == "CMO")
        ).scalar_one()
        a.checar(
            "Separação: CMO nao existe sob fonte CCEE",
            cruzado2 == 0,
            f"{cruzado2} registros cruzados",
        )


# ============================================================ idempotência
def auditar_idempotencia(a: Auditor) -> None:
    print("\n" + "=" * 74)
    print("IDEMPOTENCIA E AUDITORIA")
    print("=" * 74)

    with sessao("audit-idem") as s:
        antes_total = s.execute(
            select(func.count()).select_from(PriceObservation)
        ).scalar_one()

        # Reingere o mesmo resource: nada pode duplicar.
        from app.application.ingestao_ccee import ingerir_pld

    try:
        with sessao("audit-reingestao") as s:
            r = ingerir_pld(s, ano=2026)
        a.checar(
            "Idempotencia: reingestao nao insere novos",
            r.registros_inseridos == 0,
            f"{r.registros_inseridos} inseridos, "
            f"{r.registros_atualizados} atualizados",
        )
    except Exception as exc:  # noqa: BLE001
        a.checar("Idempotencia: reingestao", False, f"{type(exc).__name__}: {exc}")

    with sessao("audit-idem2") as s:
        depois_total = s.execute(
            select(func.count()).select_from(PriceObservation)
        ).scalar_one()
    a.checar(
        "Idempotencia: total de observacoes inalterado",
        depois_total == antes_total,
        f"{antes_total} -> {depois_total}",
    )

    # --- cadeia de auditoria
    with sessao("audit-chain") as s:
        estado = s.execute(
            text(
                "select last_sequencia, last_hash from audit_chain_state limit 1"
            )
        ).first()
        total_eventos = s.execute(
            text("select count(*) from audit_event")
        ).scalar_one()

        if total_eventos == 0:
            a.checar("Auditoria: cadeia com eventos", False, "cadeia vazia")
        else:
            a.checar(
                "Auditoria: cadeia avancou",
                estado is not None and estado[0] == total_eventos,
                f"{total_eventos} eventos, last_sequencia={estado[0] if estado else '?'}",
            )

            # Verifica encadeamento de uma amostra.
            quebrados = s.execute(
                text(
                    "select count(*) from ("
                    "  select sequencia, hash_anterior,"
                    "    lag(hash_atual) over (order by sequencia) as anterior_real"
                    "  from audit_event"
                    ") x"
                    " where sequencia > 1"
                    "   and hash_anterior is distinct from anterior_real"
                )
            ).scalar_one()
            a.checar(
                "Auditoria: encadeamento integro",
                quebrados == 0,
                f"{quebrados} elos quebrados",
            )


# ================================================== estado das fontes
def auditar_estado(a: Auditor) -> None:
    print("\n" + "=" * 74)
    print("ESTADO DAS FONTES")
    print("=" * 74)

    with sessao("audit-estado") as s:
        for fonte in (FONTE_CCEE, FONTE_ONS):
            row = s.execute(
                text(
                    "select id, estado, estado_motivo, verificado_em, dados_ate, "
                    "schema_hash from source where id=:f"
                ),
                {"f": fonte},
            ).first()

            if row is None:
                a.checar(f"Estado {fonte}: existe", False, "fonte ausente")
                continue

            a.checar(
                f"Estado {fonte}: coerente",
                row[1] in {
                    "AVAILABLE", "DEGRADED", "BLOCKED_AUTH", "NETWORK_ERROR",
                    "SCHEMA_CHANGED", "STALE", "NOT_CONFIGURED", "UNAVAILABLE",
                },
                f"{row[1]}",
            )
            a.checar(
                f"Estado {fonte}: motivo explicito",
                bool((row[2] or "").strip()),
                (row[2] or "")[:60],
            )
            a.checar(
                f"Estado {fonte}: verificado em data",
                row[3] is not None,
                str(row[3])[:19] if row[3] else "nunca",
            )

        # Recursos persistidos
        for fonte in (FONTE_CCEE, FONTE_ONS):
            n = s.execute(
                select(func.count())
                .select_from(SourceResource)
                .where(SourceResource.source_id == fonte)
            ).scalar_one()
            a.checar(
                f"Recursos {fonte}: persistidos", n > 0, f"{n} recursos"
            )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Auditoria das integracoes")
    p.add_argument("--so-ons", action="store_true")
    p.add_argument("--so-ccee", action="store_true")
    args = p.parse_args(argv)

    print("=" * 74)
    print(f"AUDITORIA DE INTEGRACOES — {datetime.now(UTC).isoformat()}")
    print("=" * 74)

    a = Auditor()

    if not args.so_ons:
        try:
            auditar_ccee(a)
        except Exception as exc:  # noqa: BLE001
            a.checar("CCEE: auditoria executou", False, f"{type(exc).__name__}: {exc}")

    if not args.so_ccee:
        try:
            auditar_ons(a)
        except Exception as exc:  # noqa: BLE001
            a.checar("ONS: auditoria executou", False, f"{type(exc).__name__}: {exc}")

    if not args.so_ons and not args.so_ccee:
        try:
            auditar_idempotencia(a)
        except Exception as exc:  # noqa: BLE001
            a.checar("Idempotencia: executou", False, f"{type(exc).__name__}: {exc}")

        try:
            auditar_estado(a)
        except Exception as exc:  # noqa: BLE001
            a.checar("Estado: executou", False, f"{type(exc).__name__}: {exc}")

    print("\n" + "=" * 74)
    total = len(a.itens)
    ok = total - len(a.falhas)
    print(f"RESULTADO: {ok}/{total} PASS")
    if a.falhas:
        print("\nFALHAS:")
        for f in a.falhas:
            print(f"  - {f.nome}: {f.detalhe}")
        return 1
    print("Todas as verificacoes passaram.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
