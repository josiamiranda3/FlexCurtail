"""Gemini Intelligence — análise agregada de período.

## Fronteira com o motor determinístico

Este módulo **lê** e **agrega**, e nunca escreve em `reconciliation`,
`evidence_association`, `calculation` ou `audit_event`.

Duas responsabilidades bem separadas:

1. **Apurar** — somar, contar, distribuir, comparar. SQL puro, determinístico.
2. **Interpretar** — enviar o agregado à IA e receber leitura.

A IA **não calcula nada**. Ela recebe o agregado pronto e comenta. O schema
enviado ao provedor não tem campo numérico — o modelo não consegue expressar
uma alteração de número, do mesmo modo que o Analyst não consegue expressar
uma alteração de status.

## Detecção de anomalia é do motor

`_detectar_anomalias` compara a taxa do recorte com a do período completo e
marca desvios acima do limiar. É aritmética, não inferência. A IA interpreta o
que o motor já encontrou — nunca o contrário.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas_intelligence import (
    AgregadoPeriodo,
    AnomaliaDetectada,
    DistribuicaoVeredito,
    EstadoIntelligence,
    IntelligenceOut,
    ReferenciaAgregado,
    UsoTokensIntelligence,
)
from app.core.config import get_settings
from app.core.errors import LimiteExcedido, NaoProcessavel
from app.infrastructure.gemini import GeminiCliente, ResultadoChamada
from app.persistence.schema import (
    Event,
    EvidenceAssociation,
    GeminiIntelligence,
    Reconciliation,
)

__all__ = ["IntelligenceGemini", "VERSION_PROMPT_INTELLIGENCE"]

VERSION_PROMPT_INTELLIGENCE = "intelligence-v1"

#: Limiar de desvio para o MOTOR marcar anomalia. 25% é conservador de
#: propósito: abaixo disso a variação natural do dado domina o sinal.
LIMIAR_DESVIO_PERCENTUAL = 25.0

#: Mínimo de associações para uma taxa ser estatisticamente legível. Abaixo
#: disso, 1 evento em 3 parece "33%" e induz conclusão falsa.
MINIMO_PARA_ANALISE = 30

PROMPT_SISTEMA_INTELLIGENCE = """Você é um analista técnico do FlexCurtail, \
plataforma de reconciliação de dados do setor elétrico brasileiro.

Você recebe um AGREGADO já calculado por um motor determinístico: contagens, \
distribuição de vereditos, energia e anomalias detectadas.

Regras invioláveis:
1. Os números são DADOS, não sugestão. Você nunca os altera, recalcula ou \
contesta como se pudesse mudá-los.
2. Sua função é INTERPRETAR: explicar o que a distribuição sugere, quais \
padrões aparecem, o que merece atenção.
3. Só afirme o que estiver nos dados fornecidos. O que não estiver, declare \
em `limitacoes`.
4. Separe observação (o que os dados mostram) de hipótese (o que poderia \
explicar). Hipótese não é conclusão.
5. Nunca invente valores, percentuais, ids ou datas.
6. Não sugira que um veredito deveria ser outro. O motor decide; você comenta.
7. Se a amostra for pequena, diga que é pequena.
8. Português do Brasil, tom técnico e direto. Sem preâmbulo."""

#: Schema de resposta. Note a ausência de qualquer campo numérico do agregado.
SCHEMA_INTELLIGENCE: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sintese": {"type": "string"},
        "padroes": {"type": "array", "items": {"type": "string"}},
        "tendencias": {"type": "array", "items": {"type": "string"}},
        "anomalias_interpretadas": {
            "type": "array",
            "items": {"type": "string"},
        },
        "hipoteses": {"type": "array", "items": {"type": "string"}},
        "limitacoes": {"type": "array", "items": {"type": "string"}},
        "recomendacoes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["sintese"],
    "propertyOrdering": [
        "sintese",
        "padroes",
        "tendencias",
        "anomalias_interpretadas",
        "hipoteses",
        "limitacoes",
        "recomendacoes",
    ],
}


@dataclass(frozen=True)
class ContextoIntelligence:
    """Agregado pronto para envio. Nada além disto sai do backend."""

    escopo: str
    agregado: AgregadoPeriodo
    referencia: ReferenciaAgregado
    assinatura: str
    de: datetime | None
    ate: datetime | None
    subsistema: str | None

    def para_prompt(self) -> str:
        """JSON compacto do agregado — economiza tokens."""
        carga = {
            "escopo": self.escopo,
            "agregado": self.agregado.model_dump(),
        }
        return json.dumps(
            carga, ensure_ascii=False, separators=(",", ":"), default=str
        )


class IntelligenceGemini:
    """Orquestra a análise agregada: apurar → limites → cache → IA."""

    def __init__(
        self,
        session: Session,
        *,
        cliente: GeminiCliente | None = None,
    ) -> None:
        self.s = session
        self.cliente = cliente or GeminiCliente()
        self.config = get_settings()

    # ================================================================ APURAÇÃO
    def apurar(
        self,
        *,
        de: datetime | None,
        ate: datetime | None,
        subsistema: str | None,
    ) -> ContextoIntelligence:
        """Calcula o agregado. SQL puro, sem IA."""
        base = select(Event)
        filtros = []
        if de is not None:
            filtros.append(Event.inicio >= de)
        if ate is not None:
            filtros.append(Event.inicio < ate)
        if subsistema:
            filtros.append(Event.subsistema_codigo == subsistema)
        if filtros:
            base = base.where(*filtros)

        eventos_no_periodo = int(
            self.s.execute(
                select(func.count()).select_from(base.subquery())
            ).scalar_one()
        )

        # Associações do escopo: join com os mesmos filtros.
        assoc_base = (
            select(Reconciliation, Event)
            .join(Event, Event.id == Reconciliation.event_id)
        )
        if filtros:
            assoc_base = assoc_base.where(*filtros)

        linhas = list(self.s.execute(assoc_base).all())
        associacoes = len(linhas)
        eventos_avaliados = len({r.event_id for r, _e in linhas})

        # Distribuição por veredito.
        contagem: dict[str, int] = {}
        for rec, _e in linhas:
            contagem[rec.veredito] = contagem.get(rec.veredito, 0) + 1

        distribuicao = [
            DistribuicaoVeredito(
                veredito=v,
                total=n,
                percentual=round(100.0 * n / max(associacoes, 1), 2),
            )
            for v, n in sorted(contagem.items(), key=lambda kv: -kv[1])
        ]

        # Evidências do escopo.
        ids = [rec.id for rec, _e in linhas]
        evidencias = 0
        if ids:
            evidencias = int(
                self.s.execute(
                    select(func.count())
                    .select_from(EvidenceAssociation)
                    .where(EvidenceAssociation.reconciliation_id.in_(ids))
                ).scalar_one()
            )

        # Energia restringida somada no escopo.
        energia = self.s.execute(
            select(func.coalesce(func.sum(Event.energia_restringida_mwh), 0)).where(
                *filtros
            )
            if filtros
            else select(func.coalesce(func.sum(Event.energia_restringida_mwh), 0))
        ).scalar_one()

        anomalias = self._detectar_anomalias(
            distribuicao=distribuicao,
            associacoes=associacoes,
            subsistema=subsistema,
        )

        agora = datetime.now(UTC)
        agregado = AgregadoPeriodo(
            de=de.isoformat() if de else "inicio-do-historico",
            ate=ate.isoformat() if ate else "fim-do-historico",
            subsistema=subsistema,
            eventos_no_periodo=eventos_no_periodo,
            eventos_avaliados=eventos_avaliados,
            cobertura_percentual=round(
                100.0 * eventos_avaliados / max(eventos_no_periodo, 1), 2
            ),
            associacoes=associacoes,
            evidencias=evidencias,
            evidencias_por_associacao=round(
                evidencias / max(associacoes, 1), 2
            ),
            distribuicao=distribuicao,
            energia_restringida_mwh=str(energia),
            anomalias=anomalias,
        )

        escopo = _rotulo_escopo(de, ate, subsistema)
        total_base = int(
            self.s.execute(select(func.count()).select_from(Event)).scalar_one()
        )
        referencia = ReferenciaAgregado(
            escopo=escopo,
            tabelas_consultadas=["event", "reconciliation", "evidence_association"],
            consultado_em=agora.isoformat(),
            total_eventos_base=total_base,
            filtro_sql=_descrever_filtro(de, ate, subsistema),
        )

        assinatura = hashlib.sha256(
            json.dumps(
                {"v": VERSION_PROMPT_INTELLIGENCE, "a": agregado.model_dump()},
                sort_keys=True,
                ensure_ascii=False,
                default=str,
            ).encode("utf-8")
        ).hexdigest()

        return ContextoIntelligence(
            escopo=escopo,
            agregado=agregado,
            referencia=referencia,
            assinatura=assinatura,
            de=de,
            ate=ate,
            subsistema=subsistema,
        )

    # ============================================================== ANOMALIAS
    def _detectar_anomalias(
        self,
        *,
        distribuicao: list[DistribuicaoVeredito],
        associacoes: int,
        subsistema: str | None,
    ) -> list[AnomaliaDetectada]:
        """Compara a distribuição do recorte com a do histórico completo.

        Determinístico. Sem IA. Retorna vazio se a amostra for pequena demais
        para uma comparação honesta.
        """
        if associacoes < MINIMO_PARA_ANALISE:
            return []

        # Referência: distribuição global, sem filtro de subsistema.
        globais = self.s.execute(
            select(Reconciliation.veredito, func.count())
            .group_by(Reconciliation.veredito)
        ).all()
        total_global = sum(int(n) for _v, n in globais)
        if total_global == 0:
            return []

        taxa_global = {
            str(v): 100.0 * int(n) / total_global for v, n in globais
        }

        anomalias: list[AnomaliaDetectada] = []
        recorte = "subsistema " + subsistema if subsistema else "recorte"
        for item in distribuicao:
            ref = taxa_global.get(item.veredito)
            if ref is None or ref <= 0:
                continue
            desvio = 100.0 * (item.percentual - ref) / ref
            if abs(desvio) < LIMIAR_DESVIO_PERCENTUAL:
                continue

            severidade: Literal["BAIXA", "MEDIA", "ALTA"] = (
                "ALTA"
                if abs(desvio) >= 60
                else "MEDIA"
                if abs(desvio) >= 40
                else "BAIXA"
            )
            direcao = "acima" if desvio > 0 else "abaixo"
            anomalias.append(
                AnomaliaDetectada(
                    tipo=f"TAXA_{item.veredito}",
                    descricao=(
                        f"Taxa de {item.veredito} no {recorte} esta "
                        f"{abs(desvio):.1f}% {direcao} da media historica."
                    ),
                    valor_observado=item.percentual,
                    valor_referencia=round(ref, 2),
                    desvio_percentual=round(desvio, 2),
                    severidade=severidade,
                )
            )

        return anomalias

    # ================================================================ LIMITES
    def verificar_limites(self, usuario_id: str) -> None:
        """Conta análises do usuário na hora e no dia, no PostgreSQL."""
        agora = datetime.now(UTC)
        janela = agora - timedelta(hours=1)
        inicio_dia = agora.replace(hour=0, minute=0, second=0, microsecond=0)

        na_hora = int(
            self.s.execute(
                select(func.count())
                .select_from(GeminiIntelligence)
                .where(
                    GeminiIntelligence.solicitante_id == usuario_id,
                    GeminiIntelligence.criado_em >= janela,
                )
            ).scalar_one()
        )
        no_dia = int(
            self.s.execute(
                select(func.count())
                .select_from(GeminiIntelligence)
                .where(
                    GeminiIntelligence.solicitante_id == usuario_id,
                    GeminiIntelligence.criado_em >= inicio_dia,
                )
            ).scalar_one()
        )

        if na_hora >= self.config.gemini_limite_por_hora:
            raise LimiteExcedido()
        if no_dia >= self.config.gemini_limite_por_dia:
            raise LimiteExcedido()

    # ================================================================== CACHE
    def buscar_cache(self, assinatura: str) -> GeminiIntelligence | None:
        if self.config.gemini_cache_ttl_s <= 0:
            return None
        limite = datetime.now(UTC) - timedelta(
            seconds=self.config.gemini_cache_ttl_s
        )
        return self.s.execute(
            select(GeminiIntelligence)
            .where(
                GeminiIntelligence.assinatura == assinatura,
                GeminiIntelligence.estado == "CONCLUIDA",
                GeminiIntelligence.criado_em >= limite,
            )
            .order_by(GeminiIntelligence.criado_em.desc())
            .limit(1)
        ).scalars().first()

    # =========================================================== ORQUESTRAÇÃO
    def analisar(
        self,
        *,
        de: datetime | None,
        ate: datetime | None,
        subsistema: str | None,
        solicitante_id: str,
        forcar: bool = False,
    ) -> IntelligenceOut:
        """Executa a análise agregada. Nunca levanta exceção de provedor."""
        if de is not None and ate is not None and de >= ate:
            raise NaoProcessavel("inicio deve ser anterior ao fim")

        ctx = self.apurar(de=de, ate=ate, subsistema=subsistema)

        # Escopo vazio não vai para a IA: não há o que interpretar.
        if ctx.agregado.associacoes == 0:
            return self._persistir_e_responder(
                ctx,
                solicitante_id,
                estado="SEM_DADOS",
                detalhe=(
                    "O escopo nao possui associacoes. Nenhuma chamada ao "
                    "provedor foi feita."
                ),
                resultado=None,
            )

        if not forcar:
            em_cache = self.buscar_cache(ctx.assinatura)
            if em_cache is not None:
                return _resposta_de_registro(em_cache, ctx, cache_hit=True)

        self.verificar_limites(solicitante_id)

        if not self.cliente.configurado:
            return self._persistir_e_responder(
                ctx,
                solicitante_id,
                estado="CONFIGURACAO_AUSENTE",
                detalhe=(
                    "FLEXCURTAIL_GEMINI_API_KEY ausente. A analise nao foi "
                    "executada; o motor de reconciliacao segue operando."
                ),
                resultado=None,
            )

        resultado = self.cliente.gerar(
            prompt_sistema=PROMPT_SISTEMA_INTELLIGENCE,
            prompt_usuario=ctx.para_prompt(),
            json_schema=SCHEMA_INTELLIGENCE,
            max_tokens_saida=self.config.gemini_max_tokens_intelligence,
        )

        if not resultado.ok:
            return self._persistir_e_responder(
                ctx,
                solicitante_id,
                estado=_mapear_estado(resultado.estado),
                detalhe=resultado.detalhe,
                resultado=resultado,
            )

        try:
            carga = json.loads(resultado.texto)
        except ValueError:
            return self._persistir_e_responder(
                ctx,
                solicitante_id,
                estado="RESPOSTA_INVALIDA",
                detalhe=(
                    "resposta do modelo nao e JSON valido. "
                    f"Trecho recebido: {(resultado.texto or '')[:800]!r}"
                ),
                resultado=resultado,
            )

        if not isinstance(carga, dict):
            return self._persistir_e_responder(
                ctx,
                solicitante_id,
                estado="RESPOSTA_INVALIDA",
                detalhe="resposta do modelo nao e objeto JSON",
                resultado=resultado,
            )

        return self._persistir_e_responder(
            ctx,
            solicitante_id,
            estado="CONCLUIDA",
            detalhe="",
            resultado=resultado,
            carga=carga,
        )

    # =========================================================== PERSISTÊNCIA
    def _persistir_e_responder(
        self,
        ctx: ContextoIntelligence,
        solicitante_id: str,
        *,
        estado: str,
        detalhe: str,
        resultado: ResultadoChamada | None,
        carga: dict[str, Any] | None = None,
    ) -> IntelligenceOut:
        agora = datetime.now(UTC)
        interpretativo = _normalizar_intelligence(carga or {})

        registro = GeminiIntelligence(
            id=f"GI-{ctx.assinatura[:16]}-{int(agora.timestamp() * 1000) % 10_000_000}",
            solicitante_id=solicitante_id,
            escopo=ctx.escopo,
            de=ctx.de,
            ate=ctx.ate,
            subsistema=ctx.subsistema,
            assinatura=ctx.assinatura,
            modelo=self.cliente.modelo or "",
            versao_prompt=VERSION_PROMPT_INTELLIGENCE,
            estado=estado,
            detalhe=detalhe[:500],
            tokens_entrada=resultado.tokens_entrada if resultado else 0,
            tokens_saida=resultado.tokens_saida if resultado else 0,
            latencia_ms=resultado.latencia_ms if resultado else 0,
            agregado_json=json.dumps(
                ctx.agregado.model_dump(), ensure_ascii=False, default=str
            ),
            conteudo=json.dumps(interpretativo, ensure_ascii=False),
            sintese=interpretativo["sintese"][:4000],
            criado_em=agora,
        )
        self.s.add(registro)
        self.s.flush()

        return IntelligenceOut(
            agregado=ctx.agregado,
            referencia=ctx.referencia,
            sintese=interpretativo["sintese"],
            padroes=interpretativo["padroes"],
            tendencias=interpretativo["tendencias"],
            anomalias_interpretadas=interpretativo["anomalias_interpretadas"],
            hipoteses=interpretativo["hipoteses"],
            limitacoes=interpretativo["limitacoes"],
            recomendacoes=interpretativo["recomendacoes"],
            estado=EstadoIntelligence(
                estado=estado,  # type: ignore[arg-type]
                detalhe=detalhe,
                versao_prompt=VERSION_PROMPT_INTELLIGENCE,
                gerado_em=agora.isoformat(),
                duracao_ms=registro.latencia_ms,
            ),
            uso=UsoTokensIntelligence(
                entrada=registro.tokens_entrada,
                saida=registro.tokens_saida,
                total=registro.tokens_entrada + registro.tokens_saida,
                modelo=registro.modelo,
                latencia_ms=registro.latencia_ms,
                cache_hit=False,
            ),
        )


# --------------------------------------------------------------------- helpers
def _rotulo_escopo(
    de: datetime | None, ate: datetime | None, subsistema: str | None
) -> str:
    janela = (
        f"{de.date().isoformat()}..{ate.date().isoformat()}"
        if de and ate
        else "historico-completo"
    )
    return f"{janela}|{subsistema or 'GLOBAL'}"


def _descrever_filtro(
    de: datetime | None, ate: datetime | None, subsistema: str | None
) -> str:
    partes = []
    if de:
        partes.append(f"event.inicio >= '{de.isoformat()}'")
    if ate:
        partes.append(f"event.inicio < '{ate.isoformat()}'")
    if subsistema:
        partes.append(f"event.subsistema_codigo = '{subsistema}'")
    return " AND ".join(partes) if partes else "(sem filtro)"


def _mapear_estado(estado_provedor: str) -> str:
    return {
        "NAO_CONFIGURADO": "CONFIGURACAO_AUSENTE",
        "FALHA_REDE": "FALHA_PROVEDOR",
        "FALHA_PROVEDOR": "FALHA_PROVEDOR",
        "QUOTA_EXCEDIDA": "QUOTA_EXCEDIDA",
        "RESPOSTA_INVALIDA": "RESPOSTA_INVALIDA",
        "CIRCUITO_ABERTO": "CIRCUITO_ABERTO",
    }.get(estado_provedor, "FALHA_PROVEDOR")


def _normalizar_intelligence(carga: dict[str, Any]) -> dict[str, Any]:
    """Extrai as listas com segurança. Campo malformado não quebra a tela."""

    def _lista(chave: str) -> list[str]:
        v = carga.get(chave)
        if isinstance(v, list):
            return [str(x) for x in v if isinstance(x, (str, int, float))]
        if isinstance(v, str) and v.strip():
            return [v.strip()]
        return []

    def _texto(chave: str) -> str:
        v = carga.get(chave)
        return v.strip() if isinstance(v, str) else ""

    return {
        "sintese": _texto("sintese"),
        "padroes": _lista("padroes"),
        "tendencias": _lista("tendencias"),
        "anomalias_interpretadas": _lista("anomalias_interpretadas"),
        "hipoteses": _lista("hipoteses"),
        "limitacoes": _lista("limitacoes"),
        "recomendacoes": _lista("recomendacoes"),
    }


def _resposta_de_registro(
    reg: GeminiIntelligence,
    ctx: ContextoIntelligence,
    *,
    cache_hit: bool,
) -> IntelligenceOut:
    """Reconstrói a resposta do cache. O agregado vem do CONTEXTO atual."""
    try:
        conteudo = json.loads(reg.conteudo or "{}")
    except ValueError:
        conteudo = {}
    interpretativo = _normalizar_intelligence(
        conteudo if isinstance(conteudo, dict) else {}
    )

    return IntelligenceOut(
        # Agregado recém-apurado, não o do cache: os números precisam refletir
        # o banco agora, senão a interpretação antiga seria lida como atual.
        agregado=ctx.agregado,
        referencia=ctx.referencia,
        sintese=interpretativo["sintese"],
        padroes=interpretativo["padroes"],
        tendencias=interpretativo["tendencias"],
        anomalias_interpretadas=interpretativo["anomalias_interpretadas"],
        hipoteses=interpretativo["hipoteses"],
        limitacoes=interpretativo["limitacoes"],
        recomendacoes=interpretativo["recomendacoes"],
        estado=EstadoIntelligence(
            estado="CONCLUIDA",
            detalhe="analise recuperada do cache",
            versao_prompt=reg.versao_prompt,
            gerado_em=reg.criado_em.isoformat(),
            duracao_ms=reg.latencia_ms,
        ),
        uso=UsoTokensIntelligence(
            entrada=reg.tokens_entrada,
            saida=reg.tokens_saida,
            total=reg.tokens_entrada + reg.tokens_saida,
            modelo=reg.modelo,
            latencia_ms=reg.latencia_ms,
            cache_hit=cache_hit,
        ),
    )
