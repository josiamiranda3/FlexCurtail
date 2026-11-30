"""Casos de uso de reconciliação.

Orquestra: buscar eventos -> buscar candidatos de preço -> executar o motor de
domínio -> persistir associações, evidências e execução.

A regra de decisão NÃO vive aqui: está em `app.domain.reconciliation`.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.application.auditoria import auditar_reconciliacao
from app.domain.enums import AssociationVerdict
from app.domain.reconciliation import reconciliar_evento
from app.persistence.repositories import (
    EvidenciaRepository,
    PrecoRepository,
    event_para_dominio,
)
from app.persistence.schema import (
    Event,
    EvidenceAssociation,
    Execution,
    Reconciliation,
)

__all__ = ["executar_reconciliacao"]


def _evidencias_iguais(
    atuais: list[EvidenceAssociation],
    novas: Sequence[Any],
) -> bool:
    """As evidencias gravadas sao equivalentes as recem-calculadas?

    Compara tipo, resultado, obrigatoriedade, mensagem e os quatro campos de
    contexto. Se tudo coincide, nao ha motivo para reescrever — e reescrever
    custa 1 DELETE + 5 INSERT por associacao.

    Ordem de comparacao: por `tipo`, que e unico por associacao.
    """
    if len(atuais) != len(novas):
        return False

    por_tipo = {e.tipo: e for e in atuais}
    for nova in novas:
        gravada = por_tipo.get(nova.tipo.value)
        if gravada is None:
            return False
        if (
            gravada.resultado != nova.resultado.value
            or gravada.obrigatoria != nova.obrigatoria
            or (gravada.mensagem or "") != (nova.mensagem or "")
            or (gravada.campo_evento or "") != (nova.campo_evento or "")
            or (gravada.valor_evento or "") != (nova.valor_evento or "")
            or (gravada.campo_preco or "") != (nova.campo_preco or "")
            or (gravada.valor_preco or "") != (nova.valor_preco or "")
            or gravada.ordem != nova.ordem
        ):
            return False
    return True


def executar_reconciliacao(
    session: Session,
    *,
    de: datetime,
    ate: datetime,
    subsistema: str | None = None,
    executado_por: str | None = None,
) -> dict[str, Any]:
    """Reconcilia todos os eventos do escopo.

    Devolve um resumo com contagem por veredito e o id da execução.
    As associações são persistidas com suas evidências.
    """
    execucao_id = f"REC-{uuid4().hex[:16]}"
    inicio_exec = datetime.now(UTC)

    # A FK `fk_reconciliation_execution_ref` exige a execução registrada antes
    # das associações que a referenciam.
    session.add(
        Execution(
            id=execucao_id,
            tipo="RECONCILIATION",
            estado="RUNNING",
            iniciado_em=inicio_exec,
            criado_por=executado_por,
            parametros={
                "de": de.isoformat(),
                "ate": ate.isoformat(),
                "subsistema": subsistema,
            },
            resultado={},
            reprocessavel=True,
        )
    )
    session.flush()

    # Intervalo SEMIABERTO [de, ate): inclui `de`, exclui `ate`.
    # Antes era inclusivo (`<= ate`), o que fazia uma execucao pedida para
    # 01/09..04/09 incluir tambem os eventos exatamente as 00:00 de 04/09.
    consulta = select(Event).where(Event.inicio >= de, Event.inicio < ate)
    if subsistema:
        consulta = consulta.where(Event.subsistema_codigo == subsistema)
    consulta = consulta.order_by(Event.inicio)

    eventos = session.execute(consulta).scalars().all()
    precos = PrecoRepository(session)

    # Idempotência: `uq_reconciliation (event_id, price_observation_id,
    # regra_versao)` impede inserir a mesma associação duas vezes. Reexecutar a
    # reconciliação no mesmo escopo ATUALIZA a decisão em vez de duplicar —
    # sem isso, a segunda execução levantaria UniqueViolation.
    existentes: dict[tuple[str, str | None], Reconciliation] = {}
    #: Evidencias ja gravadas, por associacao. Carregadas em LOTE: uma consulta
    #: para todo o escopo, em vez de uma por evento.
    evidencias_atuais: dict[str, list[EvidenceAssociation]] = {}
    if eventos:
        ids_eventos = [e.id for e in eventos]
        for linha_existente in session.execute(
            select(Reconciliation).where(
                Reconciliation.event_id.in_(ids_eventos),
                Reconciliation.regra_versao == "2026.1",
            )
        ).scalars():
            existentes[
                (linha_existente.event_id, linha_existente.price_observation_id)
            ] = linha_existente

        # Uma unica consulta para todas as evidencias do escopo.
        if existentes:
            ids_assoc = [r.id for r in existentes.values()]
            for ev in session.execute(
                select(EvidenceAssociation).where(
                    EvidenceAssociation.reconciliation_id.in_(ids_assoc)
                )
            ).scalars():
                evidencias_atuais.setdefault(ev.reconciliation_id, []).append(ev)

    contagem: dict[str, int] = {v.value: 0 for v in AssociationVerdict}
    persistidas = 0
    atualizadas = 0
    #: Quantas vezes as evidencias foram efetivamente reescritas.
    _escritas_evidencia = 0

    # Pre-carrega todos os candidatos do escopo em UMA consulta, em vez de
    # uma por evento. Elimina o N+1 (medido em ~2 consultas/evento so nisto).
    candidatos_por_chave = precos.candidatos_em_lote(
        de=de, ate=ate, subsistema=subsistema
    )

    for linha in eventos:
        evento = event_para_dominio(linha)
        if linha.subsistema_codigo:
            chave = (linha.subsistema_codigo, linha.inicio, linha.fim)
            candidatos = candidatos_por_chave.get(chave)
            if candidatos is None:
                # Fallback defensivo: evento cujo preco esta fora da janela
                # carregada (nao deve ocorrer, pois a janela e a mesma).
                candidatos = precos.candidatos(
                    subsistema=linha.subsistema_codigo,
                    inicio=linha.inicio,
                    fim=linha.fim,
                )
        else:
            candidatos = []

        resultado = reconciliar_evento(evento, candidatos)
        contagem[resultado.veredito.value] += 1

        observacao_id = (
            resultado.observacao.observacao_id
            if resultado.observacao is not None
            else None
        )
        anterior = existentes.get((evento.evento_id, observacao_id))

        if anterior is not None:
            anterior.veredito = resultado.veredito.value
            anterior.confianca = resultado.confianca.value
            anterior.justificativa = resultado.justificativa
            anterior.ambiguidade = resultado.ambiguidade
            anterior.origem = evento.origem.value
            anterior.execution_id = execucao_id
            associacao_id = anterior.id
            atualizadas += 1
        else:
            associacao_id = f"AS-{uuid4().hex[:16]}"
            session.add(
                Reconciliation(
                    id=associacao_id,
                    event_id=evento.evento_id,
                    price_observation_id=observacao_id,
                    veredito=resultado.veredito.value,
                    confianca=resultado.confianca.value,
                    regra="R1-R5",
                    regra_versao="2026.1",
                    justificativa=resultado.justificativa,
                    ambiguidade=resultado.ambiguidade,
                    origem=evento.origem.value,
                    execution_id=execucao_id,
                )
            )
            persistidas += 1

        # Evidências: reescreve SOMENTE se o conteudo mudou.
        #
        # Antes, todo evento reescrevia as 5 evidencias (1 DELETE + 5 INSERT)
        # mesmo quando nada mudou. Numa reexecucao isso gerava 37.730 escritas
        # inuteis por dia e respondia por ~78% do tempo em SELECT/INSERT do ORM
        # (medido na Fase 3). Agora comparamos o conteudo antes de escrever.
        anteriores = evidencias_atuais.get(associacao_id)
        if anteriores is None or not _evidencias_iguais(
            anteriores, resultado.evidencias
        ):
            session.execute(
                delete(EvidenceAssociation).where(
                    EvidenceAssociation.reconciliation_id == associacao_id
                )
            )
            for evidencia in resultado.evidencias:
                EvidenciaRepository(session).adicionar(associacao_id, evidencia)
            _escritas_evidencia += 1

    session.flush()

    # Fecha a execução com o resultado consolidado.
    execucao = session.get(Execution, execucao_id)
    if execucao is not None:
        execucao.estado = "COMPLETED"
        execucao.concluido_em = datetime.now(UTC)
        execucao.duracao_ms = int(
            (execucao.concluido_em - inicio_exec).total_seconds() * 1000
        )
        execucao.resultado = {
            "eventosAvaliados": len(eventos),
            "porVeredito": dict(contagem),
        }

    session.flush()

    # Trilha de auditoria: sem isto a cadeia fica vazia e /audit/verify responde
    # "valida" sobre zero eventos, o que nao comprova nada.
    auditar_reconciliacao(
        session,
        execution_id=execucao_id,
        eventos_avaliados=len(eventos),
        por_veredito=dict(contagem),
        escopo={
            "de": de.isoformat(),
            "ate": ate.isoformat(),
            "subsistema": subsistema,
        },
        usuario_id=executado_por,
    )

    duracao_ms = int((datetime.now(UTC) - inicio_exec).total_seconds() * 1000)
    return {
        "executionId": execucao_id,
        "eventosAvaliados": len(eventos),
        "associacoesPersistidas": persistidas,
        "associacoesAtualizadas": atualizadas,
        "duracaoMs": duracao_ms,
        "porVeredito": contagem,
        "executadoPor": executado_por,
        "escopo": {
            "de": de.isoformat(),
            "ate": ate.isoformat(),
            "subsistema": subsistema,
        },
        "regraVersao": "2026.1",
    }
