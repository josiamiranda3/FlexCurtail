"""Routers de leitura: fontes, eventos, preços, agregações."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import Sessao, UsuarioAtual
from app.api.schemas import (
    AgregadoDiaOut,
    DiagnosticoOut,
    EventoDetalhe,
    EventoResumo,
    FonteOut,
    IngestaoOut,
    PrecoResumo,
)
from app.core.pagination import Page
from app.domain.models import RegistroEvento
from app.persistence.repositories import (
    EventoRepository,
)
from app.persistence.schema import (
    Ingestion,
    Source,
    ValidationDiagnostic,
)

router = APIRouter(tags=["dados"])


def _para_resumo(e: RegistroEvento) -> EventoResumo:
    return EventoResumo(
        evento_id=e.evento_id,
        ons_id=e.ons_id or e.identificador_ativo,
        usina_nome=e.usina_nome,
        ceg=e.ceg,
        subsistema_codigo=(
            e.subsistema_codigo.value if e.subsistema_codigo is not None else None
        ),
        inicio=e.inicio,
        fim=e.fim,
        duracao_horas=e.duracao_horas,
        energia_restringida_mwh=e.energia_restringida,
        motivo=e.razao_restricao.value,
        origem=e.origem.value,
        versao_registro=e.versao_registro,
        hash_artefato=e.hash_artefato,
    )


@router.get("/sources", response_model=list[FonteOut], summary="Lista fontes de dados")
def listar_fontes(session: Sessao, _: UsuarioAtual) -> list[FonteOut]:
    linhas = session.execute(select(Source).order_by(Source.id)).scalars().all()
    return [
        FonteOut(
            fonte_id=s.id,
            nome=s.nome,
            tipo=s.tipo,
            url=s.url,
            versao=s.versao,
            disponivel=s.disponivel,
            origem=s.origem,
            ultima_coleta_em=s.ultima_coleta_em,
        )
        for s in linhas
    ]


@router.get("/sources/status", summary="Estado agregado das fontes")
def status_fontes(session: Sessao, _: UsuarioAtual) -> list[dict[str, object]]:
    linhas = session.execute(select(Source).order_by(Source.id)).scalars().all()
    return [
        {
            "fonte": s.id,
            "nome": s.nome,
            "disponivel": s.disponivel,
            # `estado` vem do banco, medido por verificacao datada. Antes era
            # derivado de uma constante que fixava CCEE como "NAO_VALIDADA" —
            # uma suposicao, nao uma medicao.
            "estado": s.estado,
            "motivo": s.estado_motivo,
            "verificadoEm": (
                s.verificado_em.isoformat() if s.verificado_em else None
            ),
            "dadosAte": (s.dados_ate.isoformat() if s.dados_ate else None),
            "endpoint": s.endpoint_efetivo,
            "ultimaColeta": (
                s.ultima_coleta_em.isoformat() if s.ultima_coleta_em else None
            ),
        }
        for s in linhas
    ]


@router.get("/events", response_model=Page[EventoResumo], summary="Lista eventos")
def listar_eventos(
    session: Sessao,
    _: UsuarioAtual,
    de: datetime | None = None,
    ate: datetime | None = None,
    subsistema: str | None = Query(default=None, pattern="^(N|NE|S|SE)$"),
    motivo: str | None = Query(default=None, pattern="^(REL|CNF|ENE|PAR|UNKNOWN)$"),
    origem: str | None = Query(default=None, pattern="^(REAL|SYNTHETIC)$"),
    q: str | None = None,
    energia_minima: Decimal | None = None,
    ordenar: str = Query(default="inicio", pattern="^(inicio|energia|usina)$"),
    desc: bool = True,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=50, ge=1, le=500),
) -> Page[EventoResumo]:
    repo = EventoRepository(session)
    eventos, total = repo.listar(
        de=de, ate=ate, subsistema=subsistema, motivo=motivo, origem=origem,
        q=q, energia_minima=energia_minima, ordenar=ordenar, desc=desc,
        offset=(page - 1) * pageSize, limite=pageSize,
    )
    return Page[EventoResumo].criar(
        [_para_resumo(e) for e in eventos],
        page=page, page_size=pageSize, total=total,
    )


@router.get("/events/aggregate", response_model=list[AgregadoDiaOut])
def agregado_eventos(
    session: Sessao,
    _: UsuarioAtual,
    de: datetime | None = None,
    ate: datetime | None = None,
    subsistema: str | None = Query(default=None, pattern="^(N|NE|S|SE)$"),
) -> list[AgregadoDiaOut]:
    fim = ate or datetime.now(UTC)
    inicio = de or (fim - timedelta(days=7))
    dados = EventoRepository(session).agregado_por_dia(
        de=inicio, ate=fim, subsistema=subsistema
    )
    return [
        AgregadoDiaOut(
            dia=d["dia"],
            subsistema=d["subsistema"],
            intervalos=d["intervalos"],
            energia_mwh=d["energia_mwh"],
        )
        for d in dados
    ]


@router.get("/events/{evento_id}", response_model=EventoDetalhe)
def obter_evento(evento_id: str, session: Sessao, _: UsuarioAtual) -> EventoDetalhe:
    from app.core.errors import NaoEncontrado

    evento = EventoRepository(session).obter(evento_id)
    if evento is None:
        raise NaoEncontrado("evento", evento_id)
    return EventoDetalhe(
        evento_id=evento.evento_id,
        ons_id=evento.ons_id or evento.identificador_ativo,
        usina_nome=evento.usina_nome,
        ceg=evento.ceg,
        subsistema_codigo=(
            evento.subsistema_codigo.value
            if evento.subsistema_codigo is not None
            else None
        ),
        subsistema_nome=evento.subsistema_nome,
        inicio=evento.inicio,
        fim=evento.fim,
        duracao_horas=evento.duracao_horas,
        energia_restringida_mwh=evento.energia_restringida,
        motivo=evento.razao_restricao.value,
        origem=evento.origem.value,
        versao_registro=evento.versao_registro,
        hash_artefato=evento.hash_artefato,
        fonte_id=evento.fonte_id,
        potencia_geracao_mwmed=evento.potencia_geracao_mwmed,
        potencia_limitada_mwmed=evento.potencia_limitada_mwmed,
        potencia_referencia_mwmed=evento.potencia_referencia_mwmed,
        gnra_fonte_mwh=evento.gnra_fonte_mwh,
        gnra_calculada_mwh=evento.gnra_calculada_mwh,
        gnra_divergente=evento.gnra_divergente,
        descricao_restricao=evento.motivo,
        agente_operador=None,
        ponto_conexao_id=None,
        ingestion_id=evento.ingestion_id,
    )


@router.get("/prices", response_model=Page[PrecoResumo], summary="Lista preços")
def listar_precos(
    session: Sessao,
    _: UsuarioAtual,
    de: datetime | None = None,
    ate: datetime | None = None,
    subsistema: str | None = Query(default=None, pattern="^(N|NE|S|SE)$"),
    tipo_preco: str | None = Query(default=None, pattern="^(CMO|PLD|OTHER)$"),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=50, ge=1, le=500),
) -> Page[PrecoResumo]:
    from app.persistence.repositories import PrecoRepository

    precos, total = PrecoRepository(session).listar(
        de=de, ate=ate, subsistema=subsistema, tipo_preco=tipo_preco,
        offset=(page - 1) * pageSize, limite=pageSize,
    )
    return Page[PrecoResumo].criar(
        [
            PrecoResumo(
                observacao_id=p.observacao_id,
                subsistema_codigo=(
                    p.subsistema_codigo.value if p.subsistema_codigo else None
                ),
                tipo_preco=p.tipo_preco.value,
                inicio=p.inicio,
                fim=p.fim,
                preco=p.preco,
                valor_bruto=p.valor_bruto,
                unidade_preco=p.unidade_preco.value,
                origem=p.origem.value,
                versao_registro=p.versao_registro,
                hash_artefato=p.hash_artefato,
            )
            for p in precos
        ],
        page=page, page_size=pageSize, total=total,
    )


@router.get("/prices/series", summary="Série de preços para gráfico")
def serie_precos(
    session: Sessao,
    _: UsuarioAtual,
    de: datetime | None = None,
    ate: datetime | None = None,
    subsistema: str | None = Query(default=None, pattern="^(N|NE|S|SE)$"),
) -> list[dict[str, object]]:
    from app.persistence.repositories import PrecoRepository

    fim = ate or datetime.now(UTC)
    inicio = de or (fim - timedelta(days=2))
    dados = PrecoRepository(session).serie(
        de=inicio, ate=fim, subsistema=subsistema
    )
    return [
        {
            "inicio": d["inicio"].isoformat(),
            "subsistema": d["subsistema"],
            "tipoPreco": d["tipo_preco"],
            "preco": (format(d["preco"], "f") if d["preco"] is not None else None),
        }
        for d in dados
    ]


@router.get("/ingestions", response_model=Page[IngestaoOut])
def listar_ingestoes(
    session: Sessao,
    _: UsuarioAtual,
    estado: str | None = None,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=25, ge=1, le=200),
) -> Page[IngestaoOut]:
    consulta = select(Ingestion)
    if estado:
        consulta = consulta.where(Ingestion.estado == estado)
    total = session.execute(
        select(func.count()).select_from(consulta.subquery())
    ).scalar_one()
    linhas = session.execute(
        consulta.order_by(Ingestion.iniciado_em.desc())
        .offset((page - 1) * pageSize)
        .limit(pageSize)
    ).scalars().all()
    return Page[IngestaoOut].criar(
        [
            IngestaoOut(
                ingestion_id=i.id,
                fonte_id=i.source_id,
                dataset=i.dataset,
                estado=i.estado,
                modo=i.modo,
                iniciado_em=i.iniciado_em,
                concluido_em=i.concluido_em,
                registros_lidos=i.registros_lidos,
                registros_validos=i.registros_validos,
                registros_rejeitados=i.registros_rejeitados,
                registros_duplicados=i.registros_duplicados,
                artefato_id=i.artefato_id,
                periodo_inicio=i.periodo_inicio,
                periodo_fim=i.periodo_fim,
                mensagem=i.mensagem,
            )
            for i in linhas
        ],
        page=page, page_size=pageSize, total=int(total),
    )


@router.get("/ingestions/{ingestion_id}", response_model=IngestaoOut)
def obter_ingestao(ingestion_id: str, session: Sessao, _: UsuarioAtual) -> IngestaoOut:
    from app.core.errors import NaoEncontrado

    i = session.get(Ingestion, ingestion_id)
    if i is None:
        raise NaoEncontrado("ingestao", ingestion_id)
    return IngestaoOut(
        ingestion_id=i.id, fonte_id=i.source_id, dataset=i.dataset, estado=i.estado,
        modo=i.modo, iniciado_em=i.iniciado_em, concluido_em=i.concluido_em,
        registros_lidos=i.registros_lidos, registros_validos=i.registros_validos,
        registros_rejeitados=i.registros_rejeitados,
        registros_duplicados=i.registros_duplicados, artefato_id=i.artefato_id,
        periodo_inicio=i.periodo_inicio, periodo_fim=i.periodo_fim,
        mensagem=i.mensagem,
    )


@router.get("/ingestions/{ingestion_id}/errors", response_model=list[DiagnosticoOut])
def erros_ingestao(
    ingestion_id: str, session: Sessao, _: UsuarioAtual
) -> list[DiagnosticoOut]:
    linhas = session.execute(
        select(ValidationDiagnostic)
        .where(ValidationDiagnostic.ingestion_id == ingestion_id)
        .order_by(ValidationDiagnostic.severidade)
        .limit(500)
    ).scalars().all()
    return [
        DiagnosticoOut(
            diagnostico_id=d.id, entidade=d.entidade, linha=d.linha, campo=d.campo,
            codigo=d.codigo, severidade=d.severidade, mensagem=d.mensagem,
            valor_bruto=d.valor_bruto,
        )
        for d in linhas
    ]
