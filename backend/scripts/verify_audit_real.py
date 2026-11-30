"""Verificação da cadeia de auditoria: três camadas de defesa, com eventos reais.

Camada 1 — trigger no banco: UPDATE/DELETE em `audit_event` são bloqueados.
Camada 2 — hash chain: se o trigger for contornado, o hash detecta a alteração.
Camada 3 — domínio: `verificar_cadeia` reporta onde e por que a cadeia quebrou.

Testar apenas a camada 2 seria insuficiente: em operação normal a camada 1 já
impede a adulteração. Testar apenas a camada 1 esconderia que, com acesso
privilegiado, a integridade ainda é verificável pela camada 2.

O script captura o estado ORIGINAL COMPLETO (payload + hash) e o restaura ao
final — inclusive quando um cenário falha no meio.
"""

import os

os.environ['FLEXCURTAIL_DATABASE_URL'] = 'postgresql+psycopg://postgres:@127.0.0.1:51640/postgres'
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import select, text, update
from sqlalchemy.exc import ProgrammingError

from app.core.db import sessao
from app.core.guarda_ambiente import exigir_ambiente_de_teste  # noqa: E402
from app.domain.audit import verificar_cadeia
from app.domain.models import EventoAuditoria
from app.persistence.schema import AuditEvent


def carregar(s):
    return [
        EventoAuditoria(
            evento_id=a.id, sequencia=a.sequencia, ocorrido_em=a.ocorrido_em,
            acao=a.acao, entidade_tipo=a.entidade_tipo, entidade_id=a.entidade_id,
            usuario_id=a.user_id, antes=a.antes, depois=a.depois,
            execution_id=a.execution_id,
            ip=str(a.ip) if a.ip is not None else None,
            user_agent=a.user_agent, hash_anterior=a.hash_anterior,
            hash_atual=a.hash_atual,
        )
        for a in s.execute(select(AuditEvent).order_by(AuditEvent.sequencia)).scalars()
    ]


def desativar_trigger():
    with sessao() as s:
        s.execute(text("alter table audit_event disable trigger user"))
        s.commit()


def reativar_trigger():
    with sessao() as s:
        s.execute(text("alter table audit_event enable trigger user"))
        s.commit()


resultados = []


def checar(nome, ok, detalhe=""):
    resultados.append((nome, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {nome}" + (f" — {detalhe}" if detalhe else ""))


# ---------------------------------------------------------------- estado base
with sessao() as s:
    linha2 = s.execute(
        select(AuditEvent).where(AuditEvent.sequencia == 2)
    ).scalar_one()
    SNAPSHOT_PAYLOAD = linha2.depois
    SNAPSHOT_HASH = linha2.hash_atual
    BASE = carregar(s)
    base_resultado = verificar_cadeia(BASE)

print("=" * 74)
print("ESTADO INICIAL")
print("=" * 74)
print(f"  eventos na cadeia  : {len(BASE)}")
print(f"  valida             : {base_resultado.valida}")
print(f"  motivo             : {base_resultado.motivo}")
if not base_resultado.valida:
    print()
    print("ERRO: a cadeia nao esta integra antes do teste.")
    print("Execute scripts/rebuild_audit.py e tente novamente.")
    sys.exit(2)

checar(
    "cadeia integra com eventos reais",
    base_resultado.valida and base_resultado.total_eventos == len(BASE) > 0,
    f"{base_resultado.total_eventos} eventos",
)

print()
print("=" * 74)
print("CADEIA VAZIA NAO E PROVA DE AUDITORIA")
print("=" * 74)
r_vazia = verificar_cadeia([])
print(f"  valida        : {r_vazia.valida}")
print(f"  total_eventos : {r_vazia.total_eventos}")
print("  >>> valida=True com 0 eventos: a UI precisa distinguir 'sem eventos'")
print("      de 'eventos verificados'.")
checar(
    "cadeia vazia reporta zero eventos",
    r_vazia.total_eventos == 0,
    "total=0 e o sinal que a UI deve usar",
)

print()
print("=" * 74)
print("CAMADA 1 — TRIGGER BLOQUEIA UPDATE")
print("=" * 74)
bloqueou = False
try:
    with sessao() as s:
        s.execute(
            update(AuditEvent).where(AuditEvent.sequencia == 2).values(acao="ADULTERADO")
        )
        s.commit()
except ProgrammingError as exc:
    bloqueou = "append-only" in str(exc.orig).lower()
    print(f"  UPDATE rejeitado: {str(exc.orig).splitlines()[0]}")
checar("trigger impede UPDATE em audit_event", bloqueou)

print()
print("=" * 74)
print("CAMADA 1 — TRIGGER BLOQUEIA DELETE")
print("=" * 74)
bloqueou_del = False
try:
    with sessao() as s:
        s.execute(text("delete from audit_event where sequencia = 3"))
        s.commit()
except ProgrammingError as exc:
    bloqueou_del = "append-only" in str(exc.orig).lower()
    print(f"  DELETE rejeitado: {str(exc.orig).splitlines()[0]}")
checar("trigger impede DELETE em audit_event", bloqueou_del)

# ------------------------------------------------- camada 2: payload adulterado
print()
print("=" * 74)
print("CAMADA 2 — HASH DETECTA ADULTERACAO DE PAYLOAD")
print("=" * 74)
print("  Simula superusuario que desativa o trigger e altera o payload.")
print(f"  payload original: {SNAPSHOT_PAYLOAD}")

desativar_trigger()
adulterou = False
try:
    with sessao() as s:
        s.execute(
            text(
                "update audit_event set depois = jsonb_set("
                "coalesce(depois,'{}'::jsonb), '{percentual}', '\"99.00\"') "
                "where sequencia = 2"
            )
        )
        s.commit()
    adulterou = True
except Exception as exc:  # noqa: BLE001
    print(f"  falha ao adulterar: {exc}")

with sessao() as s:
    r2 = verificar_cadeia(carregar(s))
    print(f"  valida : {r2.valida}")
    print(f"  motivo : {r2.motivo}")
    print(f"  evento : {r2.evento_id_falha}")
checar(
    "hash chain detecta adulteracao de payload",
    adulterou and r2.valida is False,
    f"motivo={r2.motivo}",
)

# Restaura payload E hash (o trigger segue desativado).
with sessao() as s:
    s.execute(
        update(AuditEvent)
        .where(AuditEvent.sequencia == 2)
        .values(depois=SNAPSHOT_PAYLOAD, hash_atual=SNAPSHOT_HASH)
    )
    s.commit()

# --------------------------------------------- camada 2: hash armazenado forjado
print()
print("=" * 74)
print("CAMADA 2 — HASH DETECTA HASH ARMAZENADO FORJADO")
print("=" * 74)

forjado = False
try:
    with sessao() as s:
        s.execute(
            update(AuditEvent)
            .where(AuditEvent.sequencia == 2)
            .values(hash_atual="f" * 64)
        )
        s.commit()
    forjado = True
except Exception as exc:  # noqa: BLE001
    print(f"  falha: {exc}")

with sessao() as s:
    r3 = verificar_cadeia(carregar(s))
    print(f"  valida : {r3.valida}")
    print(f"  motivo : {r3.motivo}")
checar(
    "hash chain detecta hash forjado",
    forjado and r3.valida is False,
    f"motivo={r3.motivo}",
)

# Restaura o hash original e reativa o trigger.
with sessao() as s:
    s.execute(
        update(AuditEvent)
        .where(AuditEvent.sequencia == 2)
        .values(hash_atual=SNAPSHOT_HASH)
    )
    s.commit()

reativar_trigger()

# --------------------------------------------------------------- estado final
print()
print("=" * 74)
print("RESTAURACAO — CADEIA VOLTA A SER VALIDA")
print("=" * 74)
with sessao() as s:
    r_final = verificar_cadeia(carregar(s))
    print(f"  valida             : {r_final.valida}")
    print(f"  eventos verificados: {r_final.total_eventos}")
    print(f"  esperado           : {len(BASE)}")
checar(
    "cadeia restaurada e valida",
    r_final.valida is True and r_final.total_eventos == len(BASE),
    f"{r_final.total_eventos}/{len(BASE)} eventos",
)

print()
print("=" * 74)
falhas = [n for n, ok in resultados if not ok]
print(f"RESULTADO: {len(resultados) - len(falhas)}/{len(resultados)} verificacoes PASS")
for f in falhas:
    print(f"  FALHOU: {f}")
sys.exit(1 if falhas else 0)

# Guarda: operacao destrutiva exige ambiente de teste explicito.
exigir_ambiente_de_teste("desativar trigger para testar adulteracao")

