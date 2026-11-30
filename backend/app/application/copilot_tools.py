"""Ferramentas de leitura do Gemini Copilot.

## O que é uma ferramenta aqui

Um nome público, uma descrição, um schema de argumentos e uma função Python
que executa uma consulta **somente leitura**. O modelo escolhe qual chamar; ele
nunca escreve SQL nem vê o banco.

## Por que registro explícito, e não `getattr` dinâmico

O modelo devolve um nome de string. Se o orquestrador resolvesse esse nome por
atributo dinâmico, um erro de digitação do modelo — ou um nome malicioso —
poderia alcançar qualquer função do módulo. Aqui o registro é um `dict` fechado:
nome fora dele é rejeitado, sem exceção.

## Garantia de leitura

Cada ferramenta recebe uma `Session` e **só usa `select`**. Três camadas
impedem escrita:

1. As funções não têm `session.add`/`execute(insert|update|delete)`.
2. Há teste que inspeciona o código-fonte de cada uma.
3. Há teste de integração que confere as contagens do banco antes e depois.

A terceira é a que vale: as duas primeiras podem ser contornadas por um
`session.execute(text(...))` bem escrito. A terceira não.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.persistence.schema import (
    Event,
    EvidenceAssociation,
    Reconciliation,
)

__all__ = [
    "Ferramenta",
    "REGISTRO",
    "declaracoes_para_gemini",
    "executar_ferramenta",
    "nome_ferramenta_valido",
]

#: Limite de linhas devolvidas por ferramenta. Acima disso o contexto explode e
#: a resposta fica pior, não melhor — o modelo lê tudo e cita nada.
MAX_LINHAS = 25


@dataclass(frozen=True)
class Ferramenta:
    """Definição de uma ferramenta read-only."""

    nome: str
    descricao: str
    schema: dict[str, Any]
    executar: Callable[[Session, dict[str, Any]], dict[str, Any]]


# --------------------------------------------------------------------- helpers
def _parse_data(valor: Any, campo: str) -> datetime | None:
    """Converte argumento ISO em datetime. Erro de formato vira argumento inválido."""
    if valor is None or valor == "":
        return None
    if not isinstance(valor, str):
        raise ValueError(f"'{campo}' deve ser string ISO 8601")
    try:
        lido = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"'{campo}' nao esta em ISO 8601: {valor!r}") from exc
    if lido.tzinfo is None:
        raise ValueError(f"'{campo}' precisa de fuso horario")
    return lido


def _filtros_evento(
    de: datetime | None, ate: datetime | None, subsistema: str | None
) -> list[Any]:
    filtros: list[Any] = []
    if de is not None:
        filtros.append(Event.inicio >= de)
    if ate is not None:
        filtros.append(Event.inicio < ate)
    if subsistema:
        filtros.append(Event.subsistema_codigo == subsistema)
    return filtros


def _resposta(
    dados: Any, *, vazio: str, fonte: str
) -> dict[str, Any]:
    """Envelope padrão de resposta de ferramenta.

    `vazio` explica a ausência em linguagem natural — o modelo precisa saber
    que "não há dados" é diferente de "a consulta falhou".
    """
    return {
        "fonte": fonte,
        "consultado_em": datetime.now(UTC).isoformat(),
        "dados": dados,
        "vazio": dados is None or (isinstance(dados, list) and not dados),
        "mensagem_vazio": vazio,
    }


# ------------------------------------------------------------------ ferramentas
def _consultar_reconciliacoes(
    s: Session, args: dict[str, Any]
) -> dict[str, Any]:
    """Lista reconciliações, opcionalmente filtradas por veredito e período."""
    veredito = args.get("veredito")
    de = _parse_data(args.get("de"), "de")
    ate = _parse_data(args.get("ate"), "ate")
    subsistema = args.get("subsistema")
    limite = min(int(args.get("limite") or MAX_LINHAS), MAX_LINHAS)

    consulta = (
        select(Reconciliation, Event)
        .join(Event, Event.id == Reconciliation.event_id)
        .order_by(Event.inicio.desc())
        .limit(limite)
    )
    filtros = _filtros_evento(de, ate, subsistema)
    if veredito:
        filtros.append(Reconciliation.veredito == veredito)
    if filtros:
        consulta = consulta.where(*filtros)

    linhas = s.execute(consulta).all()
    itens = [
        {
            "associacao_id": r.id,
            "evento_id": r.event_id,
            "veredito": r.veredito,
            "confianca": r.confianca,
            "inicio": e.inicio.isoformat(),
            "subsistema": e.subsistema_codigo,
            "usina": e.usina_nome,
            "energia_mwh": (
                str(e.energia_restringida_mwh)
                if e.energia_restringida_mwh is not None
                else None
            ),
        }
        for r, e in linhas
    ]
    return _resposta(
        itens,
        vazio="Nenhuma reconciliacao encontrada com esses filtros.",
        fonte="reconciliation + event",
    )


def _resumo_por_veredito(s: Session, args: dict[str, Any]) -> dict[str, Any]:
    """Contagem e percentual por veredito no período."""
    de = _parse_data(args.get("de"), "de")
    ate = _parse_data(args.get("ate"), "ate")
    subsistema = args.get("subsistema")

    filtros = _filtros_evento(de, ate, subsistema)
    consulta = (
        select(Reconciliation.veredito, func.count())
        .join(Event, Event.id == Reconciliation.event_id)
        .group_by(Reconciliation.veredito)
    )
    if filtros:
        consulta = consulta.where(*filtros)

    linhas = s.execute(consulta).all()
    total = sum(int(n) for _v, n in linhas)
    dados = [
        {
            "veredito": str(v),
            "total": int(n),
            "percentual": round(100.0 * int(n) / total, 2) if total else 0.0,
        }
        for v, n in sorted(linhas, key=lambda kv: -int(kv[1]))
    ]
    return _resposta(
        {"total": total, "distribuicao": dados},
        vazio="Nenhuma reconciliacao no periodo informado.",
        fonte="reconciliation + event",
    )


def _concentracao_por_subsistema(
    s: Session, args: dict[str, Any]
) -> dict[str, Any]:
    """Quais subsistemas concentram mais ocorrências."""
    de = _parse_data(args.get("de"), "de")
    ate = _parse_data(args.get("ate"), "ate")

    filtros = _filtros_evento(de, ate, None)
    consulta = (
        select(Event.subsistema_codigo, func.count())
        .select_from(Reconciliation)
        .join(Event, Event.id == Reconciliation.event_id)
        .group_by(Event.subsistema_codigo)
        .order_by(func.count().desc())
    )
    if filtros:
        consulta = consulta.where(*filtros)

    linhas = s.execute(consulta).all()
    total = sum(int(n) for _v, n in linhas)
    dados = [
        {
            "subsistema": str(v) if v else "NAO_INFORMADO",
            "total": int(n),
            "percentual": round(100.0 * int(n) / total, 2) if total else 0.0,
        }
        for v, n in linhas
    ]
    return _resposta(
        {"total": total, "por_subsistema": dados},
        vazio="Nenhuma ocorrencia no periodo informado.",
        fonte="reconciliation + event.subsistema_codigo",
    )


def _detalhar_evento(s: Session, args: dict[str, Any]) -> dict[str, Any]:
    """Detalha UM evento: veredito, evidências e contexto."""
    evento_id = args.get("evento_id") or args.get("associacao_id")
    if not isinstance(evento_id, str) or not evento_id.strip():
        raise ValueError("informe 'evento_id' ou 'associacao_id'")

    alvo = evento_id.strip()

    # Aceita tanto id de associação quanto de evento.
    rec = s.execute(
        select(Reconciliation).where(Reconciliation.id == alvo)
    ).scalars().first()
    if rec is not None:
        ev = s.execute(select(Event).where(Event.id == rec.event_id)).scalars().first()
    else:
        ev = s.execute(select(Event).where(Event.id == alvo)).scalars().first()
        rec = (
            s.execute(
                select(Reconciliation).where(Reconciliation.event_id == alvo)
            ).scalars().first()
            if ev is not None
            else None
        )

    if ev is None:
        return _resposta(
            None,
            vazio=f"Nao encontrei evento nem associacao com identificador {alvo!r}.",
            fonte="event + reconciliation",
        )

    evidencias = []
    if rec is not None:
        registros = s.execute(
            select(EvidenceAssociation)
            .where(EvidenceAssociation.reconciliation_id == rec.id)
            .order_by(EvidenceAssociation.ordem)
        ).scalars().all()
        evidencias = [
            {
                "tipo": e.tipo,
                "resultado": e.resultado,
                "obrigatoria": e.obrigatoria,
                "mensagem": e.mensagem,
            }
            for e in registros
        ]

    dados = {
        "evento_id": ev.id,
        "ons_id": ev.ons_id,
        "inicio": ev.inicio.isoformat(),
        "fim": ev.fim.isoformat(),
        "subsistema": ev.subsistema_codigo,
        "usina": ev.usina_nome,
        "energia_mwh": (
            str(ev.energia_restringida_mwh)
            if ev.energia_restringida_mwh is not None
            else None
        ),
        "veredito": rec.veredito if rec else None,
        "confianca": rec.confianca if rec else None,
        "justificativa": rec.justificativa if rec else None,
        "evidencias": evidencias,
    }
    return _resposta(dados, vazio="", fonte="event + reconciliation + evidence")


def _resumo_geral(s: Session, args: dict[str, Any]) -> dict[str, Any]:
    """Panorama: totais de eventos, reconciliações e evidências."""
    eventos = int(s.execute(select(func.count()).select_from(Event)).scalar_one())
    associacoes = int(
        s.execute(select(func.count()).select_from(Reconciliation)).scalar_one()
    )
    evidencias = int(
        s.execute(select(func.count()).select_from(EvidenceAssociation)).scalar_one()
    )

    # Janela coberta pelos dados.
    primeira = s.execute(select(func.min(Event.inicio))).scalar_one()
    ultima = s.execute(select(func.max(Event.inicio))).scalar_one()

    dados = {
        "eventos": eventos,
        "associacoes": associacoes,
        "evidencias": evidencias,
        "evidencias_por_associacao": (
            round(evidencias / associacoes, 2) if associacoes else 0.0
        ),
        "periodo_coberto": {
            "primeiro_evento": primeira.isoformat() if primeira else None,
            "ultimo_evento": ultima.isoformat() if ultima else None,
        },
    }
    return _resposta(dados, vazio="A base nao possui eventos.", fonte="event + reconciliation")


def _evidencias_com_falha(s: Session, args: dict[str, Any]) -> dict[str, Any]:
    """Quais tipos de evidência mais falham — onde investigar primeiro."""
    de = _parse_data(args.get("de"), "de")
    ate = _parse_data(args.get("ate"), "ate")

    consulta = (
        select(EvidenceAssociation.tipo, func.count())
        .select_from(EvidenceAssociation)
        .join(
            Reconciliation,
            Reconciliation.id == EvidenceAssociation.reconciliation_id,
        )
        .join(Event, Event.id == Reconciliation.event_id)
        .where(EvidenceAssociation.resultado == "FAIL")
        .group_by(EvidenceAssociation.tipo)
        .order_by(func.count().desc())
    )
    filtros = _filtros_evento(de, ate, None)
    if filtros:
        consulta = consulta.where(*filtros)

    linhas = s.execute(consulta).all()
    dados = [{"tipo": str(t), "falhas": int(n)} for t, n in linhas]
    return _resposta(
        {"por_tipo": dados},
        vazio="Nenhuma evidencia em FAIL no periodo informado.",
        fonte="evidence_association",
    )


# -------------------------------------------------------------------- registro
REGISTRO: dict[str, Ferramenta] = {
    "consultar_reconciliacoes": Ferramenta(
        nome="consultar_reconciliacoes",
        descricao=(
            "Lista reconciliacoes recentes com veredito, confianca, subsistema "
            "e energia. Use quando a pergunta pedir registros ou exemplos."
        ),
        schema={
            "type": "object",
            "properties": {
                "veredito": {
                    "type": "string",
                    "enum": [
                        "ASSOCIATED",
                        "NO_MATCH",
                        "INCOMPATIBLE",
                        "INSUFFICIENT_INFORMATION",
                        "SYNTHETIC",
                    ],
                },
                "de": {"type": "string", "description": "ISO 8601, inclusive"},
                "ate": {"type": "string", "description": "ISO 8601, exclusive"},
                "subsistema": {"type": "string", "enum": ["N", "NE", "S", "SE"]},
                "limite": {"type": "integer", "minimum": 1, "maximum": MAX_LINHAS},
            },
        },
        executar=_consultar_reconciliacoes,
    ),
    "resumo_por_veredito": Ferramenta(
        nome="resumo_por_veredito",
        descricao=(
            "Conta quantas reconciliacoes existem por veredito e o percentual. "
            "Use para perguntas sobre distribuicao ou proporcao."
        ),
        schema={
            "type": "object",
            "properties": {
                "de": {"type": "string"},
                "ate": {"type": "string"},
                "subsistema": {"type": "string", "enum": ["N", "NE", "S", "SE"]},
            },
        },
        executar=_resumo_por_veredito,
    ),
    "concentracao_por_subsistema": Ferramenta(
        nome="concentracao_por_subsistema",
        descricao=(
            "Mostra quais subsistemas concentram mais ocorrencias. Use para "
            "perguntas sobre concentracao regional."
        ),
        schema={
            "type": "object",
            "properties": {"de": {"type": "string"}, "ate": {"type": "string"}},
        },
        executar=_concentracao_por_subsistema,
    ),
    "detalhar_evento": Ferramenta(
        nome="detalhar_evento",
        descricao=(
            "Detalha UM evento ou associacao pelo identificador, incluindo as "
            "cinco evidencias. Use quando a pergunta citar um id."
        ),
        schema={
            "type": "object",
            "properties": {
                "associacao_id": {"type": "string"},
                "evento_id": {"type": "string"},
            },
        },
        executar=_detalhar_evento,
    ),
    "resumo_geral": Ferramenta(
        nome="resumo_geral",
        descricao=(
            "Panorama da base: total de eventos, associacoes, evidencias e "
            "periodo coberto. Use para perguntas amplas de contexto."
        ),
        schema={"type": "object", "properties": {}},
        executar=_resumo_geral,
    ),
    "evidencias_com_falha": Ferramenta(
        nome="evidencias_com_falha",
        descricao=(
            "Quais tipos de evidencia obrigatoria mais falham. Use para "
            "perguntas sobre causas de insuficiencia."
        ),
        schema={
            "type": "object",
            "properties": {"de": {"type": "string"}, "ate": {"type": "string"}},
        },
        executar=_evidencias_com_falha,
    ),
}


def declaracoes_para_gemini() -> list[dict[str, Any]]:
    """Converte o registro no formato `functionDeclarations` da API."""
    return [
        {
            "name": f.nome,
            "description": f.descricao,
            "parameters": f.schema,
        }
        for f in REGISTRO.values()
    ]


def nome_ferramenta_valido(nome: str) -> bool:
    """O nome corresponde a uma ferramenta registrada?

    Comparação exata contra o dicionário. Sem `getattr`, sem prefixo, sem
    curinga — nome fora do registro é rejeitado.
    """
    return isinstance(nome, str) and nome in REGISTRO


def executar_ferramenta(
    s: Session, nome: str, argumentos: dict[str, Any]
) -> dict[str, Any]:
    """Executa uma ferramenta registrada.

    Nunca levanta exceção para o orquestrador: erro vira `{"erro": ...}`, que
    é devolvido ao modelo para que ele possa reformular a pergunta.
    """
    ferramenta = REGISTRO.get(nome)
    if ferramenta is None:
        return {
            "erro": "FERRAMENTA_INEXISTENTE",
            "mensagem": f"Nao existe ferramenta chamada {nome!r}.",
            "disponiveis": sorted(REGISTRO),
        }

    if not isinstance(argumentos, dict):
        return {
            "erro": "ARGUMENTOS_INVALIDOS",
            "mensagem": "Os argumentos devem ser um objeto JSON.",
        }

    try:
        return ferramenta.executar(s, argumentos)
    except ValueError as exc:
        # Argumento semântico inválido (data malformada, campo faltando).
        return {
            "erro": "ARGUMENTOS_INVALIDOS",
            "mensagem": str(exc),
        }
    except Exception as exc:  # noqa: BLE001
        # Falha de consulta: devolve ao modelo em vez de derrubar a conversa.
        return {
            "erro": "FALHA_CONSULTA",
            "mensagem": f"{type(exc).__name__}: {exc}"[:300],
        }


def serializar(resultado: dict[str, Any]) -> str:
    """Serializa o resultado para envio ao modelo (compacto)."""
    return json.dumps(resultado, ensure_ascii=False, separators=(",", ":"), default=str)
