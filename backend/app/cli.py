"""Comandos operacionais: seed de demonstração e criação de usuário.

Uso:
    python -m app.cli seed-demo
    python -m app.cli criar-usuario --email a@b.com --senha ... --papel ADMIN

Os dados sintéticos são marcados com `origem=SYNTHETIC` e `source_id=SYNTH-DEMO`.
Nunca são apresentados como reais.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import sessao
from app.core.security import gerar_hash_senha
from app.domain.enums import Role
from app.persistence.schema import (
    Event,
    PriceObservation,
    Reconciliation,
    Source,
    User,
)

FONTE_SINTETICA = "SYNTH-DEMO"
GENESIS = "0" * 64


def _garantir_fonte_sintetica(session: Session) -> Source:
    fonte = session.get(Source, FONTE_SINTETICA)
    if fonte is None:
        fonte = Source(
            id=FONTE_SINTETICA,
            nome="Gerador sintetico de demonstracao",
            tipo="GENERATOR",
            url="internal://synthetic",
            versao="1.0",
            data_coleta=datetime.now(UTC),
            origem="SYNTHETIC",
            disponivel=False,
        )
        session.add(fonte)
        session.flush()
    return fonte


def criar_usuario(email: str, senha: str, papel: str = "ANALYST", nome: str = "") -> str:
    """Cria usuário. Idempotente por e-mail."""
    with sessao() as s:
        existente = s.execute(
            select(User).where(User.email == email.lower().strip())
        ).scalar_one_or_none()
        if existente is not None:
            return f"usuario ja existe: {existente.id}"
        usuario = User(
            id=f"USR-{uuid4().hex[:16]}",
            email=email.lower().strip(),
            nome=nome or email.split("@")[0],
            senha_hash=gerar_hash_senha(senha),
            papel=Role(papel).value,
            ativo=True,
            criado_em=datetime.now(UTC),
        )
        s.add(usuario)
        s.flush()
        return f"usuario criado: {usuario.id} ({usuario.papel})"


def seed_demo(dias: int = 3, subsistemas: tuple[str, ...] = ("NE", "S")) -> dict[str, int]:
    """Popula eventos e preços sintéticos coerentes.

    Os preços incluem valores negativos (válidos) para exercitar o domínio.
    """
    agora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    inicio = agora - timedelta(days=dias)

    eventos = 0
    precos = 0
    associacoes = 0

    with sessao() as s:
        _garantir_fonte_sintetica(s)

        for dia in range(dias):
            base_dia = inicio + timedelta(days=dia)
            for sub in subsistemas:
                for meia_hora in range(0, 48, 2):
                    instante = base_dia + timedelta(minutes=30 * meia_hora)

                    # Preço sintético, alternando negativo e positivo.
                    valor = (
                        Decimal("-12.40")
                        if meia_hora in (10, 11, 12)
                        else Decimal("180.00") + Decimal(meia_hora) * Decimal("2.5")
                    )
                    existente = s.execute(
                        select(PriceObservation).where(
                            PriceObservation.source_id == FONTE_SINTETICA,
                            PriceObservation.subsistema_codigo == sub,
                            PriceObservation.inicio == instante,
                        )
                    ).scalar_one_or_none()
                    if existente is None:
                        s.add(
                            PriceObservation(
                                id=f"PRC-SYN-{uuid4().hex[:16]}",
                                source_id=FONTE_SINTETICA,
                                submercado=sub,
                                subsistema_codigo=sub,
                                tipo_preco="CMO",
                                inicio=instante,
                                fim=instante + timedelta(minutes=30),
                                duracao_horas=Decimal("0.5"),
                                preco=valor,
                                valor_bruto=str(valor),
                                unidade_preco="BRL/MWh",
                                origem="SYNTHETIC",
                                versao_registro=1,
                                criado_em=datetime.now(UTC),
                            )
                        )
                        precos += 1

                    # Evento sintético em ~40% dos intervalos.
                    if meia_hora % 5 == 0:
                        energia = Decimal("12.5") + Decimal(meia_hora) * Decimal("0.8")
                        s.add(
                            Event(
                                id=f"EVT-SYN-{uuid4().hex[:16]}",
                                source_id=FONTE_SINTETICA,
                                ons_id=f"CJU_SYN_{sub}",
                                ceg=None,
                                usina_nome=f"Conj. Sintetico {sub}",
                                subsistema_codigo=sub,
                                subsistema_nome=sub,
                                estado_sigla=None,
                                inicio=instante,
                                fim=instante + timedelta(minutes=30),
                                duracao_horas=Decimal("0.5"),
                                potencia_geracao_mwmed=Decimal("80.0"),
                                potencia_referencia_mwmed=Decimal("80.0")
                                + energia * 2,
                                energia_restringida_mwh=energia,
                                gnra_fonte_mwh=energia,
                                gnra_calculada_mwh=energia,
                                motivo="CNF",
                                origem_restricao="SIS",
                                descricao_restricao="Dado sintetico de demonstracao",
                                origem="SYNTHETIC",
                                versao_registro=1,
                                criado_em=datetime.now(UTC),
                                atualizado_em=datetime.now(UTC),
                            )
                        )
                        eventos += 1

        s.flush()

        # Reconcilia os sintéticos entre si (isolamento: SYNTHETIC com SYNTHETIC).
        from app.domain.models import EventoAuditoria  # noqa: F401
        from app.domain.reconciliation import reconciliar_evento
        from app.persistence.repositories import PrecoRepository, event_para_dominio
        from app.persistence.schema import Execution

        # A FK `fk_reconciliation_execution_ref` exige a execução existente.
        execucao_id = "SEED-DEMO"
        if s.get(Execution, execucao_id) is None:
            s.add(
                Execution(
                    id=execucao_id,
                    tipo="RECONCILIATION",
                    estado="COMPLETED",
                    iniciado_em=datetime.now(UTC),
                    concluido_em=datetime.now(UTC),
                    parametros={"origem": "seed-demo"},
                    resultado={},
                    reprocessavel=True,
                )
            )
            s.flush()

        linhas = s.execute(
            select(Event).where(Event.source_id == FONTE_SINTETICA).limit(400)
        ).scalars().all()
        repo_preco = PrecoRepository(s)

        for linha in linhas:
            existente_assoc = s.execute(
                select(Reconciliation).where(Reconciliation.event_id == linha.id)
            ).scalar_one_or_none()
            if existente_assoc is not None:
                continue
            evento = event_para_dominio(linha)
            candidatos = repo_preco.candidatos(
                subsistema=linha.subsistema_codigo or "",
                inicio=linha.inicio,
                fim=linha.fim,
            )
            resultado = reconciliar_evento(evento, candidatos)
            s.add(
                Reconciliation(
                    id=f"AS-SYN-{uuid4().hex[:16]}",
                    event_id=linha.id,
                    price_observation_id=(
                        resultado.observacao.observacao_id
                        if resultado.observacao is not None
                        else None
                    ),
                    veredito=resultado.veredito.value,
                    confianca=resultado.confianca.value,
                    regra="R1-R5",
                    regra_versao="2026.1",
                    justificativa=resultado.justificativa,
                    ambiguidade=resultado.ambiguidade,
                    origem="SYNTHETIC",
                    execution_id=execucao_id,
                )
            )
            associacoes += 1

    return {"eventos": eventos, "precos": precos, "associacoes": associacoes}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_seed = sub.add_parser("seed-demo", help="popula dados sinteticos")
    p_seed.add_argument("--dias", type=int, default=3)

    p_user = sub.add_parser("criar-usuario", help="cria usuario")
    p_user.add_argument("--email", required=True)
    p_user.add_argument("--senha", required=True)
    p_user.add_argument("--papel", default="ANALYST", choices=[r.value for r in Role])
    p_user.add_argument("--nome", default="")

    args = parser.parse_args(argv)

    if args.comando == "seed-demo":
        r = seed_demo(dias=args.dias)
        print(f"seed-demo: {r}")
        return 0
    if args.comando == "criar-usuario":
        print(criar_usuario(args.email, args.senha, args.papel, args.nome))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
