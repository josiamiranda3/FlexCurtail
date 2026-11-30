"""Validação controlada da auditoria: uma execução, um identificador, uma conta.

Resolve a divergência 3 vs 5 eventos: cada número vinha de um momento diferente
do banco. Aqui a cadeia é zerada, um conjunto conhecido de operações é executado,
e cada estágio é contado — do estado inicial ao verificado.

Uso:
    python scripts/validar_auditoria.py

Escreve o resultado em docs/_auditoria_ultima.json para que a documentação
cite a MESMA execução.
"""

import json
import os
import pathlib
import sys
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

os.environ.setdefault(
    "FLEXCURTAIL_DATABASE_URL",
    "postgresql+psycopg://postgres:@127.0.0.1:51640/postgres",
)

from sqlalchemy import delete, func, select, text  # noqa: E402

from app.application.calculos import criar_cenario, executar_calculo  # noqa: E402
from app.application.reconciliacao import executar_reconciliacao  # noqa: E402
from app.core.db import sessao  # noqa: E402
from app.core.guarda_ambiente import exigir_ambiente_de_teste  # noqa: E402
from app.domain.audit import verificar_cadeia  # noqa: E402
from app.domain.models import EventoAuditoria  # noqa: E402
from app.persistence.schema import (  # noqa: E402
    AuditChainState,
    AuditEvent,
    Reconciliation,
    User,
)

EXECUCAO = f"AUD-VAL-{uuid4().hex[:10]}"


def contar_eventos() -> int:
    with sessao("validacao-contagem") as s:
        return int(s.execute(select(func.count()).select_from(AuditEvent)).scalar_one())


def carregar_eventos() -> list[EventoAuditoria]:
    with sessao("validacao-carregar") as s:
        return [
            EventoAuditoria(
                evento_id=a.id,
                sequencia=a.sequencia,
                ocorrido_em=a.ocorrido_em,
                acao=a.acao,
                entidade_tipo=a.entidade_tipo,
                entidade_id=a.entidade_id,
                usuario_id=a.user_id,
                antes=a.antes,
                depois=a.depois,
                execution_id=a.execution_id,
                ip=str(a.ip) if a.ip is not None else None,
                user_agent=a.user_agent,
                hash_anterior=a.hash_anterior,
                hash_atual=a.hash_atual,
            )
            for a in s.execute(
                select(AuditEvent).order_by(AuditEvent.sequencia)
            ).scalars()
        ]


def main() -> int:
    relatorio: dict[str, object] = {
        "execucao": EXECUCAO,
        "quando": datetime.now(UTC).isoformat(),
    }

    print("=" * 74)
    print(f"VALIDACAO CONTROLADA DA AUDITORIA — execucao {EXECUCAO}")
    print("=" * 74)

    # ---- 1. Estado inicial -------------------------------------------------
    inicial = contar_eventos()
    relatorio["estado_inicial"] = inicial
    print(f"\n[1] estado inicial: {inicial} evento(s)")

    # Zera a cadeia para que o numero final seja atribuivel a ESTA execucao.
    if inicial > 0:
        with sessao("reset-trigger-off") as s:
            s.execute(text("alter table audit_event disable trigger user"))
        with sessao("reset") as s:
            s.execute(delete(AuditEvent))
            s.execute(delete(AuditChainState))
        with sessao("reset-trigger-on") as s:
            s.execute(text("alter table audit_event enable trigger user"))
        print("    cadeia zerada para medicao limpa")

    zerado = contar_eventos()
    relatorio["apos_reset"] = zerado
    print(f"    apos reset: {zerado} evento(s)")

    # ---- 2. Operacoes reais ------------------------------------------------
    with sessao("usuario") as s:
        uid = s.execute(select(User).limit(1)).scalar_one().id

    operacoes: list[str] = []

    with sessao("op-reconciliacao") as s:
        r = executar_reconciliacao(
            s,
            de=datetime(2025, 9, 1, tzinfo=UTC),
            ate=datetime(2025, 9, 2, tzinfo=UTC),
            executado_por=uid,
        )
    operacoes.append(f"reconciliacao ({r['eventosAvaliados']} eventos avaliados)")
    apos_rec = contar_eventos()

    with sessao("op-cenario") as s:
        assoc = s.execute(
            select(Reconciliation)
            .where(Reconciliation.veredito == "ASSOCIATED")
            .limit(1)
        ).scalar_one()
        cen = criar_cenario(
            s,
            nome=f"Cenario validacao {EXECUCAO}",
            associacao_id=assoc.id,
            percentual=Decimal("25.00"),
            criado_por=uid,
        )
    operacoes.append("criacao de cenario")
    apos_cen = contar_eventos()

    with sessao("op-calculo") as s:
        calc = executar_calculo(s, cenario_id=cen.id, executado_por=uid)
    operacoes.append(f"calculo ({calc['status']})")
    apos_calc = contar_eventos()

    print(f"\n[2] operacoes executadas: {len(operacoes)}")
    for op in operacoes:
        print(f"    - {op}")
    print(f"    apos reconciliacao: {apos_rec}")
    print(f"    apos cenario      : {apos_cen}")
    print(f"    apos calculo      : {apos_calc}")

    relatorio["operacoes"] = operacoes
    relatorio["apos_operacoes"] = apos_calc

    # ---- 3. Recuperacao e verificacao -------------------------------------
    eventos = carregar_eventos()
    recuperados = len(eventos)
    resultado = verificar_cadeia(eventos)

    print("\n[3] recuperacao e verificacao")
    print(f"    eventos persistidos : {apos_calc}")
    print(f"    eventos recuperados : {recuperados}")
    print(f"    eventos verificados : {resultado.total_eventos}")
    print(f"    integridade         : {'VALIDA' if resultado.valida else 'INVALIDA'}")
    print(f"    motivo              : {resultado.motivo}")

    relatorio["recuperados"] = recuperados
    relatorio["verificados"] = resultado.total_eventos
    relatorio["valida"] = resultado.valida
    relatorio["motivo"] = resultado.motivo

    # Invariante: o que foi verificado tem de ser exatamente o que foi recuperado.
    consistente = resultado.total_eventos == recuperados == apos_calc
    relatorio["consistente"] = consistente
    print(f"    consistencia        : {'OK' if consistente else 'DIVERGENTE'}")

    # ---- 4. Detalhe dos eventos -------------------------------------------
    print("\n[4] eventos da cadeia")
    for e in eventos:
        print(
            f"    seq={e.sequencia:>2} {e.acao:26} {e.entidade_tipo:12} "
            f"{e.hash_atual[:12]} <- {(e.hash_anterior or '')[:12]}"
        )

    # ---- 5. Cadeia vazia nao e prova --------------------------------------
    vazia = verificar_cadeia([])
    print(f"\n[5] cadeia vazia: valida={vazia.valida}, total={vazia.total_eventos}")
    print("    (valida=True com 0 eventos NAO comprova auditoria operacional)")
    relatorio["cadeia_vazia"] = {
        "valida": vazia.valida,
        "total": vazia.total_eventos,
    }

    # ---- 6. Gravacao do relatorio ----------------------------------------
    saida = RAIZ / "docs" / "_auditoria_ultima.json"
    saida.parent.mkdir(exist_ok=True)
    saida.write_text(json.dumps(relatorio, indent=2, default=str), encoding="utf-8")
    print(f"\nrelatorio salvo em {saida}")

    print()
    print("=" * 74)
    ok = consistente and resultado.valida and recuperados > 0
    print("RESULTADO:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


# Guarda: operacao destrutiva exige ambiente de teste explicito.
exigir_ambiente_de_teste("zerar cadeia de auditoria")

if __name__ == "__main__":
    sys.exit(main())
