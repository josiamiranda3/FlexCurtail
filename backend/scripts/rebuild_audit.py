"""Reconstroi a cadeia de auditoria a partir do zero.

Necessario porque o teste de adulteracao deixa o banco em estado inconsistente
quando interrompido. Recria a linha de estado e reemite eventos reais via casos
de uso — nao inserindo linhas a mao.
"""

import os

os.environ['FLEXCURTAIL_DATABASE_URL'] = 'postgresql+psycopg://postgres:@127.0.0.1:51640/postgres'
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, select, text

from app.application.calculos import criar_cenario, executar_calculo
from app.application.reconciliacao import executar_reconciliacao
from app.core.db import sessao
from app.core.guarda_ambiente import exigir_ambiente_de_teste  # noqa: E402
from app.persistence.schema import AuditChainState, AuditEvent, Reconciliation, User

with sessao() as s:
    s.execute(text("alter table audit_event disable trigger user"))
    s.commit()

with sessao() as s:
    s.execute(delete(AuditEvent))
    s.execute(delete(AuditChainState))
    s.commit()

with sessao() as s:
    s.execute(text("alter table audit_event enable trigger user"))
    s.commit()

print("cadeia limpa")

with sessao() as s:
    UID = s.execute(select(User).limit(1)).scalar_one().id

# 1 evento: reconciliacao
with sessao() as s:
    r = executar_reconciliacao(
        s,
        de=datetime(2025, 9, 1, tzinfo=UTC),
        ate=datetime(2025, 9, 2, tzinfo=UTC),
        executado_por=UID,
    )
print(f"reconciliacao: {r['eventosAvaliados']} eventos, novas={r['associacoesPersistidas']}")

# 2 eventos: cenario + calculo
with sessao() as s:
    assoc = s.execute(
        select(Reconciliation).where(Reconciliation.veredito == "ASSOCIATED").limit(1)
    ).scalar_one()
    cen = criar_cenario(
        s, nome="Cenario demonstracao", associacao_id=assoc.id,
        percentual=Decimal("25.00"), criado_por=UID,
    )
    calc = executar_calculo(s, cenario_id=cen.id, executado_por=UID)
print(f"calculo: {calc['status']} alocado={calc['valorAlocado']}")

with sessao() as s:
    n = s.execute(text("select count(*) from audit_event")).scalar()
    print(f"eventos na cadeia: {n}")
    for a in s.execute(select(AuditEvent).order_by(AuditEvent.sequencia)).scalars():
        print(f"  seq={a.sequencia} {a.acao:24} {a.hash_atual[:12]}")

# Guarda: operacao destrutiva exige ambiente de teste explicito.
exigir_ambiente_de_teste("reconstruir cadeia de auditoria")

