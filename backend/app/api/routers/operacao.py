"""Routers de operação: reconciliação, cenários, cálculos, execuções,
auditoria, overview e identidade."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select

from app.api.deps import Sessao, UsuarioAtual, requer_papel
from app.api.schemas import (
    AuditoriaOut,
    CalculoOut,
    CenarioIn,
    CenarioOut,
    EvidenciaOut,
    ExecucaoOut,
    MemoriaOut,
    OverviewOut,
    ReconciliacaoDetalhe,
    ReconciliacaoResumo,
    ReconciliacaoRunIn,
    ReconciliacaoRunOut,
    SessaoIn,
    SessaoOut,
    UsuarioOut,
)
from app.api.schemas_gemini import AnaliseGeminiOut, AnaliseIn
from app.api.schemas_intelligence import IntelligenceIn, IntelligenceOut
from app.application.analise_gemini import AnalisadorGemini
from app.application.calculos import criar_cenario, executar_calculo
from app.application.intelligence_gemini import IntelligenceGemini
from app.application.reconciliacao import executar_reconciliacao
from app.core.errors import Conflito, NaoEncontrado, NaoProcessavel
from app.core.pagination import Page
from app.core.security import criar_token, verificar_senha
from app.domain.enums import AssociationVerdict, Role
from app.persistence.repositories import ReconciliacaoRepository
from app.persistence.schema import (
    AuditEvent,
    Calculation,
    CalculationMemory,
    Event,
    Execution,
    Scenario,
    User,
)

router = APIRouter(tags=["operacao"])

#: Escopo máximo de uma reconciliação em uma requisição (30 dias).
LIMITE_DIAS_RECONCILIACAO = 31


# ------------------------------------------------------------------ overview
@router.get("/overview/summary", response_model=OverviewOut)
def overview(
    session: Sessao,
    _: UsuarioAtual,
    de: datetime | None = None,
    ate: datetime | None = None,
    subsistema: str | None = Query(default=None, pattern="^(N|NE|S|SE)$"),
) -> OverviewOut:
    # Sem período explícito, o panorama cobre o histórico INTEIRO disponível — não
    # os últimos 30 dias. Um painel que mostra zero porque o dado é de outro mês
    # induz o usuário a concluir que não há dados.
    if de is None or ate is None:
        limites = session.execute(
            select(func.min(Event.inicio), func.max(Event.fim))
        ).one()
        if limites[0] is not None:
            inicio = de or limites[0]
            fim = ate or limites[1]
        else:
            fim = ate or datetime.now(UTC)
            inicio = de or (fim - timedelta(days=30))
    else:
        inicio, fim = de, ate

    # Intervalo SEMIABERTO [inicio, fim). O `fim` padrao vem de
    # MAX(Event.fim), que e sempre >= MAX(Event.inicio), entao nenhum
    # registro do historico fica de fora.
    cond_eventos = [Event.inicio >= inicio, Event.inicio < fim]
    if subsistema:
        cond_eventos.append(Event.subsistema_codigo == subsistema)

    total_eventos = session.execute(
        select(func.count()).select_from(Event).where(*cond_eventos)
    ).scalar_one()
    validados = session.execute(
        select(func.count())
        .select_from(Event)
        .where(*cond_eventos, Event.energia_restringida_mwh.is_not(None))
    ).scalar_one()
    pendentes = int(total_eventos) - int(validados)

    vereditos = session.execute(
        select(ReconciliationAlias.veredito, func.count())
        .join(Event, Event.id == ReconciliationAlias.event_id)
        .where(*cond_eventos)
        .group_by(ReconciliationAlias.veredito)
    ).all()
    por_veredito = {v: int(q) for v, q in vereditos}

    ingest = session.execute(
        select(IngestionAlias.estado, func.count()).group_by(IngestionAlias.estado)
    ).all()

    return OverviewOut(
        periodo={"de": inicio.isoformat(), "ate": fim.isoformat()},
        eventos={
            "total": int(total_eventos),
            "validados": int(validados),
            "pendentes": pendentes,
        },
        reconciliacao={
            # Total de reconciliações no mesmo escopo da distribuição.
            # É a soma dos cinco vereditos, não uma segunda consulta — assim o
            # número exibido e as parcelas nunca divergem entre si.
            "total": sum(int(v) for v in por_veredito.values()),
            "associados": por_veredito.get(AssociationVerdict.ASSOCIATED.value, 0),
            "semCorrespondencia": por_veredito.get(
                AssociationVerdict.NO_MATCH.value, 0
            ),
            "incompativeis": por_veredito.get(
                AssociationVerdict.INCOMPATIBLE.value, 0
            ),
            "insuficientes": por_veredito.get(
                AssociationVerdict.INSUFFICIENT_INFORMATION.value, 0
            ),
            "sinteticos": por_veredito.get(AssociationVerdict.SYNTHETIC.value, 0),
        },
        ingestao={estado: int(q) for estado, q in ingest},
        totais={
            "calculos": int(
                session.execute(select(func.count()).select_from(Calculation)).scalar_one()
            ),
            "cenarios": int(
                session.execute(select(func.count()).select_from(Scenario)).scalar_one()
            ),
            "execucoes": int(
                session.execute(select(func.count()).select_from(Execution)).scalar_one()
            ),
        },
        geradoEm=datetime.now(UTC),
    )


# ------------------------------------------------------------ reconciliacao
@router.get("/reconciliations", response_model=Page[ReconciliacaoResumo])
def listar_reconciliacoes(
    session: Sessao,
    _: UsuarioAtual,
    veredito: str | None = Query(
        default=None, pattern="^(ASSOCIATED|NO_MATCH|INCOMPATIBLE|INSUFFICIENT_INFORMATION|SYNTHETIC)$"
    ),
    de: datetime | None = None,
    ate: datetime | None = None,
    subsistema: str | None = Query(default=None, pattern="^(N|NE|S|SE)$"),
    execution_id: str | None = None,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=50, ge=1, le=500),
) -> Page[ReconciliacaoResumo]:
    itens, total = ReconciliacaoRepository(session).listar(
        veredito=veredito, de=de, ate=ate, subsistema=subsistema,
        execution_id=execution_id, offset=(page - 1) * pageSize, limite=pageSize,
    )
    return Page[ReconciliacaoResumo].criar(
        [ReconciliacaoResumo(**i) for i in itens],
        page=page, page_size=pageSize, total=total,
    )


@router.get("/reconciliations/summary")
def resumo_reconciliacao(session: Sessao, _: UsuarioAtual) -> dict[str, int]:
    return ReconciliacaoRepository(session).resumo()


@router.get("/reconciliations/{associacao_id}", response_model=ReconciliacaoDetalhe)
def obter_reconciliacao(
    associacao_id: str, session: Sessao, _: UsuarioAtual
) -> ReconciliacaoDetalhe:
    """Detalhe de UMA associação, com suas evidências.

    O resumo é montado por consulta direta ao registro. Antes, o handler já
    tinha a associação em mãos, mas buscava o resumo numa listagem paginada de
    500 ordenada por `inicio DESC` — e o fallback também paginava 500. Toda
    associação fora dessa página virava 404 indevido: medido em 93,4% da base
    (7.046 de 7.546), com o caso testado na posição 7.520.

    404 agora significa apenas: o identificador não existe.
    """
    repo = ReconciliacaoRepository(session)

    resumo = repo.resumo_de(associacao_id)
    if resumo is None:
        raise NaoEncontrado("associacao", associacao_id)

    evidencias = repo.evidencias(associacao_id)

    return ReconciliacaoDetalhe(
        associacao=ReconciliacaoResumo(**resumo),
        evidencias=[
            EvidenciaOut(
                tipo=e.tipo, resultado=e.resultado, obrigatoria=e.obrigatoria,
                mensagem=e.mensagem, campo_evento=e.campo_evento,
                valor_evento=e.valor_evento, campo_preco=e.campo_preco,
                valor_preco=e.valor_preco, ordem=e.ordem,
            )
            for e in evidencias
        ],
    )


@router.post(
    "/reconciliations/run",
    response_model=ReconciliacaoRunOut,
    status_code=202,
    dependencies=[Depends(requer_papel(Role.ANALYST))],
)
def rodar_reconciliacao(
    corpo: ReconciliacaoRunIn, session: Sessao, usuario: UsuarioAtual
) -> ReconciliacaoRunOut:
    if corpo.ate <= corpo.de:
        raise NaoProcessavel("ate deve ser posterior a de")
    if (corpo.ate - corpo.de) > timedelta(days=LIMITE_DIAS_RECONCILIACAO):
        raise NaoProcessavel(
            f"escopo maximo de {LIMITE_DIAS_RECONCILIACAO} dias por execucao"
        )
    resultado = executar_reconciliacao(
        session, de=corpo.de, ate=corpo.ate, subsistema=corpo.subsistema,
        executado_por=usuario.id,
    )
    session.commit()
    return ReconciliacaoRunOut(**resultado)


# ------------------------------------------------------------------ cenarios
@router.get("/scenarios", response_model=Page[CenarioOut])
def listar_cenarios(
    session: Sessao,
    _: UsuarioAtual,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=25, ge=1, le=200),
) -> Page[CenarioOut]:
    total = session.execute(
        select(func.count()).select_from(Scenario)
    ).scalar_one()
    linhas = session.execute(
        select(Scenario)
        .order_by(Scenario.criado_em.desc())
        .offset((page - 1) * pageSize)
        .limit(pageSize)
    ).scalars().all()
    return Page[CenarioOut].criar(
        [
            CenarioOut(
                cenario_id=s.id, nome=s.nome, descricao=s.descricao,
                associacao_id=s.reconciliation_id,
                percentual=s.percentual_alocado,
                snapshot_energia_mwh=s.snapshot_energia_mwh,
                snapshot_preco_brl_mwh=s.snapshot_preco_brl_mwh,
                snapshot_valor_referencia=s.snapshot_valor_referencia,
                snapshot_em=s.snapshot_em, origem=s.origem, versao=s.versao,
                criado_em=s.criado_em,
            )
            for s in linhas
        ],
        page=page, page_size=pageSize, total=int(total),
    )


@router.post(
    "/scenarios",
    response_model=CenarioOut,
    status_code=201,
    dependencies=[Depends(requer_papel(Role.ANALYST))],
)
def novo_cenario(
    corpo: CenarioIn, session: Sessao, usuario: UsuarioAtual
) -> CenarioOut:
    try:
        cenario = criar_cenario(
            session, nome=corpo.nome, associacao_id=corpo.associacao_id,
            percentual=corpo.percentual, descricao=corpo.descricao,
            criado_por=usuario.id,
        )
    except ValueError as exc:
        raise NaoProcessavel(str(exc)) from exc
    session.commit()
    return CenarioOut(
        cenario_id=cenario.id, nome=cenario.nome, descricao=cenario.descricao,
        associacao_id=cenario.reconciliation_id,
        percentual=cenario.percentual_alocado,
        snapshot_energia_mwh=cenario.snapshot_energia_mwh,
        snapshot_preco_brl_mwh=cenario.snapshot_preco_brl_mwh,
        snapshot_valor_referencia=cenario.snapshot_valor_referencia,
        snapshot_em=cenario.snapshot_em, origem=cenario.origem,
        versao=cenario.versao, criado_em=cenario.criado_em,
    )


@router.get("/scenarios/{cenario_id}", response_model=CenarioOut)
def obter_cenario(cenario_id: str, session: Sessao, _: UsuarioAtual) -> CenarioOut:
    s = session.get(Scenario, cenario_id)
    if s is None:
        raise NaoEncontrado("cenario", cenario_id)
    return CenarioOut(
        cenario_id=s.id, nome=s.nome, descricao=s.descricao,
        associacao_id=s.reconciliation_id, percentual=s.percentual_alocado,
        snapshot_energia_mwh=s.snapshot_energia_mwh,
        snapshot_preco_brl_mwh=s.snapshot_preco_brl_mwh,
        snapshot_valor_referencia=s.snapshot_valor_referencia,
        snapshot_em=s.snapshot_em, origem=s.origem, versao=s.versao,
        criado_em=s.criado_em,
    )


# ------------------------------------------------------------------ calculos
@router.get("/calculations", response_model=Page[CalculoOut])
def listar_calculos(
    session: Sessao,
    _: UsuarioAtual,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=25, ge=1, le=200),
) -> Page[CalculoOut]:
    total = session.execute(
        select(func.count()).select_from(Calculation)
    ).scalar_one()
    linhas = session.execute(
        select(Calculation)
        .order_by(Calculation.criado_em.desc())
        .offset((page - 1) * pageSize)
        .limit(pageSize)
    ).scalars().all()
    return Page[CalculoOut].criar(
        [_calculo_out(c) for c in linhas],
        page=page, page_size=pageSize, total=int(total),
    )


@router.post(
    "/calculations/run",
    response_model=CalculoOut,
    status_code=201,
    dependencies=[Depends(requer_papel(Role.ANALYST))],
)
def rodar_calculo(
    cenario_id: str, session: Sessao, usuario: UsuarioAtual
) -> CalculoOut:
    try:
        resultado = executar_calculo(
            session, cenario_id=cenario_id, executado_por=usuario.id
        )
    except ValueError as exc:
        raise NaoProcessavel(str(exc)) from exc
    session.commit()
    calculo = session.get(Calculation, resultado["calculoId"])
    if calculo is None:  # pragma: no cover - defensivo
        raise NaoEncontrado("calculo", resultado["calculoId"])
    return _calculo_out(calculo)


@router.get("/calculations/{calculo_id}", response_model=CalculoOut)
def obter_calculo(calculo_id: str, session: Sessao, _: UsuarioAtual) -> CalculoOut:
    c = session.get(Calculation, calculo_id)
    if c is None:
        raise NaoEncontrado("calculo", calculo_id)
    return _calculo_out(c)


@router.get("/calculations/{calculo_id}/memory", response_model=MemoriaOut)
def memoria_calculo(
    calculo_id: str, session: Sessao, _: UsuarioAtual
) -> MemoriaOut:
    m = session.execute(
        select(CalculationMemory).where(CalculationMemory.calculation_id == calculo_id)
    ).scalar_one_or_none()
    if m is None:
        raise NaoEncontrado("memoria de calculo", calculo_id)
    return MemoriaOut(
        calculo_id=calculo_id, formula=m.formula, entradas=m.entradas or {},
        intermediarios=m.intermediarios or {}, unidades=m.unidades or {},
        fontes=m.fontes or {},
        limitacoes=list(m.limitacoes or []), versao_regras=m.versao_regras,
        hash_memoria=m.hash_memoria,
    )


def _calculo_out(c: Calculation) -> CalculoOut:
    return CalculoOut(
        calculo_id=c.id, evento_id=c.event_id,
        associacao_id=c.reconciliation_id, cenario_id=c.scenario_id,
        status=c.status, valor_referencia=c.valor_referencia,
        valor_alocado=c.valor_alocado, unidade=c.unidade_resultado,
        versao_regras=c.versao_regras, hash_memoria=None, criado_em=c.criado_em,
    )


# ----------------------------------------------------------------- execucoes
@router.get("/executions", response_model=Page[ExecucaoOut])
def listar_execucoes(
    session: Sessao,
    _: UsuarioAtual,
    tipo: str | None = None,
    estado: str | None = None,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=25, ge=1, le=200),
) -> Page[ExecucaoOut]:
    consulta = select(Execution)
    if tipo:
        consulta = consulta.where(Execution.tipo == tipo)
    if estado:
        consulta = consulta.where(Execution.estado == estado)
    total = session.execute(
        select(func.count()).select_from(consulta.subquery())
    ).scalar_one()
    linhas = session.execute(
        consulta.order_by(Execution.iniciado_em.desc())
        .offset((page - 1) * pageSize)
        .limit(pageSize)
    ).scalars().all()
    return Page[ExecucaoOut].criar(
        [
            ExecucaoOut(
                id=e.id, tipo=e.tipo, estado=e.estado, iniciado_em=e.iniciado_em,
                concluido_em=e.concluido_em, duracao_ms=e.duracao_ms,
                correlation_id=e.correlation_id, erro=e.erro,
            )
            for e in linhas
        ],
        page=page, page_size=pageSize, total=int(total),
    )


# ----------------------------------------------------------------- auditoria
@router.get("/audit", response_model=Page[AuditoriaOut])
def listar_auditoria(
    session: Sessao,
    _: UsuarioAtual,
    de: datetime | None = None,
    ate: datetime | None = None,
    acao: str | None = None,
    entidade_tipo: str | None = None,
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=50, ge=1, le=500),
) -> Page[AuditoriaOut]:
    consulta = select(AuditEvent)
    if de is not None:
        consulta = consulta.where(AuditEvent.ocorrido_em >= de)
    if ate is not None:
        consulta = consulta.where(AuditEvent.ocorrido_em <= ate)
    if acao:
        consulta = consulta.where(AuditEvent.acao == acao)
    if entidade_tipo:
        consulta = consulta.where(AuditEvent.entidade_tipo == entidade_tipo)

    total = session.execute(
        select(func.count()).select_from(consulta.subquery())
    ).scalar_one()
    linhas = session.execute(
        consulta.order_by(AuditEvent.sequencia.desc())
        .offset((page - 1) * pageSize)
        .limit(pageSize)
    ).scalars().all()
    return Page[AuditoriaOut].criar(
        [
            AuditoriaOut(
                evento_id=a.id, sequencia=a.sequencia, ocorrido_em=a.ocorrido_em,
                acao=a.acao, entidade_tipo=a.entidade_tipo,
                entidade_id=a.entidade_id, usuario_id=a.user_id,
                hash_anterior=a.hash_anterior, hash_atual=a.hash_atual,
            )
            for a in linhas
        ],
        page=page, page_size=pageSize, total=int(total),
    )


@router.get("/audit/verify")
def verificar_auditoria(session: Sessao, _: UsuarioAtual) -> dict[str, object]:
    """Verifica a cadeia de auditoria persistida."""
    from app.domain.audit import verificar_cadeia
    from app.domain.models import EventoAuditoria

    linhas = session.execute(
        select(AuditEvent).order_by(AuditEvent.sequencia)
    ).scalars().all()
    eventos = [
        EventoAuditoria(
            evento_id=a.id, sequencia=a.sequencia, ocorrido_em=a.ocorrido_em,
            acao=a.acao, entidade_tipo=a.entidade_tipo, entidade_id=a.entidade_id,
            usuario_id=a.user_id, antes=a.antes, depois=a.depois,
            execution_id=a.execution_id,
            ip=str(a.ip) if a.ip is not None else None,
            user_agent=a.user_agent, hash_anterior=a.hash_anterior,
            hash_atual=a.hash_atual,
        )
        for a in linhas
    ]
    resultado = verificar_cadeia(eventos)
    return {
        "valida": resultado.valida,
        "totalEventos": resultado.total_eventos,
        "motivo": resultado.motivo,
        "eventoFalha": resultado.evento_id_falha,
    }


# ---------------------------------------------------------------- identidade
@router.post("/auth/login", response_model=SessaoOut, tags=["identidade"])
def login(corpo: SessaoIn, session: Sessao, response: Response) -> SessaoOut:
    from app.core.config import get_settings

    usuario = session.execute(
        select(User).where(User.email == corpo.email.lower().strip())
    ).scalar_one_or_none()
    if usuario is None or not usuario.ativo or not verificar_senha(
        corpo.senha, usuario.senha_hash
    ):
        from app.core.errors import NaoAutenticado

        raise NaoAutenticado("Credenciais invalidas.")

    usu = requer_papel(Role.VIEWER)(usuario)
    papel = Role(usu.papel)
    token = criar_token(usuario_id=usu.id, papel=papel)
    s = get_settings()
    # `SameSite` e `Secure` vêm da configuração derivada do ambiente:
    # em dev/test o proxy torna tudo mesma origem e `lax` basta; em produção
    # frontend e API ficam em SITES diferentes e o cookie só trafega com
    # `none` + `secure`. Ver `Settings.cookie_samesite` / `cookie_secure`.
    response.set_cookie(
        key=s.session_cookie,
        value=token,
        httponly=True,
        samesite=s.cookie_samesite,  # type: ignore[arg-type]
        secure=s.cookie_secure,
        max_age=s.session_ttl_minutos * 60,
        path="/",
    )
    return SessaoOut(
        usuario=UsuarioOut(
            usuario_id=usu.id, email=usu.email, nome=usu.nome,
            papel=usu.papel, ativo=usu.ativo,
        ),
        expiraEm=datetime.now(UTC) + timedelta(minutes=s.session_ttl_minutos),
    )


@router.post("/auth/logout", status_code=204, tags=["identidade"])
def logout(response: Response) -> Response:
    from app.core.config import get_settings

    s = get_settings()
    # `delete_cookie` precisa dos MESMOS atributos usados no `set_cookie`
    # (`path`, `secure`, `samesite`, `httponly`). Com `Secure` ativo em
    # produção e o delete sem ele, o navegador trataria como cookies distintos
    # e a sessão sobreviveria ao logout.
    response.delete_cookie(
        key=s.session_cookie,
        path="/",
        httponly=True,
        samesite=s.cookie_samesite,  # type: ignore[arg-type]
        secure=s.cookie_secure,
    )
    response.status_code = 204
    return response


@router.get("/me", response_model=UsuarioOut, tags=["identidade"])
def eu(usuario: UsuarioAtual) -> UsuarioOut:
    return UsuarioOut(
        usuario_id=usuario.id, email=usuario.email, nome=usuario.nome,
        papel=usuario.papel, ativo=usuario.ativo,
    )


# Aliases para evitar import circular nas queries de overview
from app.persistence.schema import Ingestion as IngestionAlias  # noqa: E402
from app.persistence.schema import Reconciliation as ReconciliationAlias  # noqa: E402

__all__ = ["router", "Decimal", "Conflito"]

# ============================================================ GEMINI ANALYST
#
# Analise contextual. A IA interpreta; ela nao decide.
#
# Garantias verificadas por teste:
#   - `status_oficial`, `confianca_oficial` e `justificativa_oficial` sao
#     copiados do banco DEPOIS da chamada ao modelo; o modelo nao os escreve.
#   - Sem chave, devolve CONFIGURACAO_AUSENTE sem chamar a API.
#   - O motor de reconciliacao nao importa nada desta camada.


@router.post(
    "/reconciliations/{associacao_id}/analysis",
    response_model=AnaliseGeminiOut,
    tags=["inteligencia"],
)
def analisar_com_gemini(
    associacao_id: str,
    corpo: AnaliseIn,
    session: Sessao,
    usuario: UsuarioAtual,
) -> AnaliseGeminiOut:
    """Analisa uma associacao com o Gemini Analyst.

    Complementar, nunca obrigatoria: se o provedor estiver indisponivel, a
    resposta traz o estado da falha e o registro oficial segue intacto e
    consultavel pelos endpoints normais.
    """
    if corpo.associacao_id != associacao_id:
        raise NaoProcessavel(
            "associacao_id do corpo difere do caminho da requisicao"
        )

    analisador = AnalisadorGemini(session)
    return analisador.analisar(
        associacao_id,
        solicitante_id=usuario.id,
        forcar=corpo.forcar,
    )

# ====================================================== GEMINI INTELLIGENCE
#
# Análise AGREGADA de período. Complementar ao Analyst, que olha UMA associação.
#
# Garantias verificadas por teste:
#   - O agregado é calculado em SQL pelo motor; a IA recebe pronto.
#   - O schema enviado ao provedor NÃO tem campo numérico — o modelo não
#     consegue expressar alteração de número.
#   - Sem chave, devolve CONFIGURACAO_AUSENTE sem chamar a API.
#   - Escopo vazio devolve SEM_DADOS sem chamar a API.
#   - Nenhuma tabela determinística é escrita.


@router.post(
    "/intelligence/analysis",
    response_model=IntelligenceOut,
    tags=["inteligencia"],
)
def analisar_intelligence(
    corpo: IntelligenceIn,
    session: Sessao,
    usuario: UsuarioAtual,
) -> IntelligenceOut:
    """Analisa um periodo agregado com o Gemini Intelligence.

    O periodo e opcional: sem ele, cobre o historico completo — mesmo
    comportamento do overview, que evita mostrar zero quando o dado e de
    outro mes.

    A analise e complementar. Se o provedor estiver indisponivel, a resposta
    traz o estado da falha e o agregado deterministico continua completo.
    """
    de = _parse_data(corpo.de, "de")
    ate = _parse_data(corpo.ate, "ate")

    analisador = IntelligenceGemini(session)
    return analisador.analisar(
        de=de,
        ate=ate,
        subsistema=corpo.subsistema,
        solicitante_id=usuario.id,
        forcar=corpo.forcar,
    )


def _parse_data(valor: str | None, campo: str) -> datetime | None:
    """Converte ISO 8601 em datetime com fuso. Erro de formato vira 422."""
    if valor is None or not valor.strip():
        return None
    try:
        lido = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        raise NaoProcessavel(
            f"campo '{campo}' nao esta em ISO 8601: {valor!r}"
        ) from None
    if lido.tzinfo is None:
        raise NaoProcessavel(
            f"campo '{campo}' precisa de fuso horario (ex.: 2025-09-01T00:00:00Z)"
        )
    return lido

