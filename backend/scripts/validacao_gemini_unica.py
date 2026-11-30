"""Executa EXATAMENTE UMA chamada real ao Gemini Analyst V1.

Garantias:
  - Uma unica requisicao ao provedor (max_tentativas=1 no .env).
  - Sem retry, sem fallback, sem chamada de conectividade previa.
  - Nao altera nada no banco alem da gravacao normal em gemini_analysis.
  - Nao revela a chave.

Este script NAO e idempotente por design: se rodar duas vezes, sao duas
chamadas. Executar UMA vez.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

# Limpa qualquer var FLEXCURTAIL_* do shell para que o .env seja a unica fonte.
for k in list(os.environ):
    if k.startswith("FLEXCURTAIL_") and k not in {
        "FLEXCURTAIL_DATABASE_URL",
        "FLEXCURTAIL_AMBIENTE",
    }:
        del os.environ[k]

from app.core.config import get_settings  # noqa: E402
from app.core.db import sessao  # noqa: E402

ASSOCIACAO = "AS-000978bd8a864718"

s = get_settings()
print("=" * 74)
print("CHAMADA REAL AO GEMINI ANALYST V1 — EXECUCAO UNICA")
print("=" * 74)
print(f"  associacao          : {ASSOCIACAO}")
print(f"  gemini_configurado  : {s.gemini_configurado}")
print(f"  modelo              : {s.gemini_modelo}")
print(f"  max_tentativas      : {s.gemini_max_tentativas}")
print(f"  banco               : {s.database_url.split('/')[-1]}")
print()

if not s.gemini_configurado:
    print("ABORTADO: sem credencial configurada.")
    raise SystemExit(1)

if s.gemini_max_tentativas != 1:
    print(f"ABORTADO: max_tentativas={s.gemini_max_tentativas}, esperado 1.")
    raise SystemExit(1)

# --- Confirma que o banco e o isolado antes de chamar
with sessao("gemini-validacao") as ses:
    from sqlalchemy import text

    db = ses.execute(text("select current_database()")).scalar_one()
    print(f"  current_database()  : {db}")
    if db != "flexcurtail_fase2":
        print(f"ABORTADO: banco {db!r} nao e o isolado.")
        raise SystemExit(1)

    # --- Estado ANTES, lido do proprio banco
    from sqlalchemy import select

    from app.persistence.schema import EvidenceAssociation, Reconciliation

    antes_rec = ses.execute(
        select(Reconciliation.veredito).where(Reconciliation.id == ASSOCIACAO)
    ).scalar_one_or_none()
    antes_evd = ses.execute(
        select(EvidenceAssociation)
        .where(EvidenceAssociation.reconciliation_id == ASSOCIACAO)
        .order_by(EvidenceAssociation.ordem)
    ).scalars().all()
    antes_aud = ses.execute(
        text("select count(*) from audit_event")
    ).scalar_one()

    print(f"  veredito antes      : {antes_rec}")
    print(f"  evidencias antes    : {len(antes_evd)}")
    print(f"  audit_event antes   : {antes_aud}")

    import datetime as _dt

    from app.application.analise_gemini import AnalisadorGemini

    analisador = AnalisadorGemini(ses)

    print()
    print("  >>> EXECUTANDO A CHAMADA (1 requisicao, sem retry) <<<")
    print()

    inicio = time.monotonic()
    try:
        resposta = analisador.analisar(
            ASSOCIACAO,
            solicitante_id="validacao-v1",
            forcar=False,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"  EXCECAO: {type(exc).__name__}: {exc}")
        raise
    duracao_total = time.monotonic() - inicio

    print(f"  duracao total (s)   : {duracao_total:.2f}")
    print(f"  estado              : {resposta.estado.estado}")
    print(f"  detalhe             : {resposta.estado.detalhe or '(vazio)'}")
    print()
    print("  --- METRICAS DO PROVEDOR ---")
    print(f"  modelo              : {resposta.uso.modelo}")
    print(f"  tokens entrada      : {resposta.uso.entrada}")
    print(f"  tokens saida        : {resposta.uso.saida}")
    print(f"  tokens total        : {resposta.uso.total}")
    print(f"  latencia_ms         : {resposta.uso.latencia_ms}")
    print(f"  cache_hit           : {resposta.uso.cache_hit}")
    print()
    print("  --- BLOCO DETERMINISTICO (do banco) ---")
    print(f"  status_oficial      : {resposta.status_oficial}")
    print(f"  confianca_oficial   : {resposta.confianca_oficial}")
    print(f"  fatos               : {len(resposta.fatos)}")
    print(f"  evidencias          : {len(resposta.evidencias)}")
    print(f"  referencia.regra    : {resposta.referencia.regra_versao}")
    print()
    print("  --- BLOCO INTERPRETATIVO (da IA) ---")
    print(f"  resumo (len)        : {len(resposta.resumo)}")
    print(f"  interpretacao (len) : {len(resposta.interpretacao)}")
    print(f"  inconsistencias     : {len(resposta.inconsistencias)}")
    print(f"  hipoteses           : {len(resposta.hipoteses)}")
    print(f"  nao_verificado      : {len(resposta.nao_verificado)}")
    print(f"  recomendacoes       : {len(resposta.recomendacoes)}")
    print(f"  info_adicionais     : {len(resposta.informacoes_adicionais)}")

    # --- Estado DEPOIS, lido do banco na mesma sessao
    depois_rec = ses.execute(
        select(Reconciliation.veredito).where(Reconciliation.id == ASSOCIACAO)
    ).scalar_one_or_none()
    depois_evd = ses.execute(
        select(EvidenceAssociation)
        .where(EvidenceAssociation.reconciliation_id == ASSOCIACAO)
        .order_by(EvidenceAssociation.ordem)
    ).scalars().all()
    depois_aud = ses.execute(
        text("select count(*) from audit_event")
    ).scalar_one()
    analises = ses.execute(
        text("select count(*) from gemini_analysis")
    ).scalar_one()

    print()
    print("  --- INTEGRIDADE ---")
    print(f"  veredito depois     : {depois_rec}")
    print(f"  veredito inalterado : {antes_rec == depois_rec}")
    print(f"  evidencias inalteradas: {len(antes_evd) == len(depois_evd)}")
    print(f"  audit_event         : {antes_aud} -> {depois_aud} "
          f"({'inalterado' if antes_aud == depois_aud else 'ALTERADO'})")
    print(f"  gemini_analysis     : {analises} registro(s)")

    # --- Amostra do conteudo interpretativo (sem dados sensiveis)
    print()
    print("  --- AMOSTRA DO TEXTO GERADO (primeiros 400 chars) ---")
    amostra = (resposta.resumo or "")[:400]
    print(f"  {amostra}")
    if resposta.interpretacao:
        print()
        print("  INTERPRETACAO (primeiros 400 chars):")
        print(f"  {resposta.interpretacao[:400]}")

    # --- JSON completo para o relatorio
    saida = BACKEND.parent / "backups" / "gemini-validacao-v1.json"
    registro = {
        "executado_em": _dt.datetime.now(_dt.UTC).isoformat(),
        "associacao": ASSOCIACAO,
        "duracao_total_s": round(duracao_total, 2),
        "estado": resposta.estado.estado,
        "detalhe": resposta.estado.detalhe,
        "modelo": resposta.uso.modelo,
        "tokens": {
            "entrada": resposta.uso.entrada,
            "saida": resposta.uso.saida,
            "total": resposta.uso.total,
        },
        "latencia_ms": resposta.uso.latencia_ms,
        "cache_hit": resposta.uso.cache_hit,
        "status_oficial": resposta.status_oficial,
        "confianca_oficial": resposta.confianca_oficial,
        "justificativa_oficial": resposta.justificativa_oficial,
        "fatos": [f.model_dump() for f in resposta.fatos],
        "evidencias": [e.model_dump() for e in resposta.evidencias],
        "interpretativo": {
            "resumo": resposta.resumo,
            "interpretacao": resposta.interpretacao,
            "inconsistencias": resposta.inconsistencias,
            "hipoteses": resposta.hipoteses,
            "nao_verificado": resposta.nao_verificado,
            "recomendacoes": resposta.recomendacoes,
            "informacoes_adicionais": resposta.informacoes_adicionais,
        },
        "integridade": {
            "veredito_antes": antes_rec,
            "veredito_depois": depois_rec,
            "veredito_inalterado": antes_rec == depois_rec,
            "evidencias_antes": len(antes_evd),
            "evidencias_depois": len(depois_evd),
            "audit_antes": int(antes_aud),
            "audit_depois": int(depois_aud),
            "analises_gravadas": int(analises),
        },
    }
    saida.write_text(
        json.dumps(registro, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    print()
    print(f"  resultado salvo em: {saida.name}")

print()
print("=" * 74)
print("FIM — NENHUMA NOVA CHAMADA SERA FEITA")
print("=" * 74)
