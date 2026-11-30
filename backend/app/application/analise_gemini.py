"""Gemini Analyst — montagem de contexto, limites, cache e orquestração.

## Fronteira com o motor determinístico

Este módulo **lê** do banco e **nunca escreve** em `reconciliation`,
`evidence_association`, `calculation` ou `audit_event`. A análise vive em tabela
própria (`gemini_analysis`).

O status oficial é copiado do registro e injetado na resposta **depois** da
chamada à IA. Se o modelo devolver um `status_oficial` no JSON, ele é
**descartado** — o schema de resposta do provedor nem inclui esse campo.

## Minimização de dados

O contexto enviado ao modelo contém:

- O evento (id, janela, subsistema, usina, energia).
- A associação (veredito, confiança, justificativa, versão da regra).
- As cinco evidências (tipo, resultado, mensagem, campos comparados).
- Contadores agregados do escopo.

Não contém: nome de usuário, e-mail, tokens de sessão, hash de senha, ids de
outras associações, preços de outros eventos. Nada que permita reconstruir a
base inteira.

## Controle de custo

Três camadas, nesta ordem:

1. **Circuit breaker** (no adaptador) — se o provedor está falhando, não insiste.
2. **Limites por usuário** — hora e dia, contados no PostgreSQL.
3. **Cache** — mesma associação + mesmas evidências ⇒ mesma análise, por 1 h.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas_gemini import (
    AnaliseGeminiOut,
    EstadoAnalise,
    EvidenciaResumida,
    FatoVerificado,
    ReferenciaDados,
    UsoTokens,
)
from app.core.config import get_settings
from app.core.errors import LimiteExcedido, NaoEncontrado
from app.infrastructure.gemini import GeminiCliente, ResultadoChamada
from app.persistence.schema import (
    Event,
    EvidenceAssociation,
    GeminiAnalysis,
    Reconciliation,
)

__all__ = ["AnalisadorGemini", "VERSION_PROMPT"]

VERSION_PROMPT = "analyst-v1"

#: Os cinco tipos de evidência obrigatória do domínio.
#: Usados para detectar citação de evidência inexistente na resposta da IA.
_TIPOS_EVIDENCIA = ("IDENTIFIER", "PERIOD", "UNIT", "SEMANTICS", "DATA")

#: Prompt de sistema. Curto de propósito: instrução longa consome tokens em
#: toda chamada e não melhora a qualidade de uma análise estruturada.
PROMPT_SISTEMA = """Você é um analista técnico do FlexCurtail, plataforma de reconciliação \
de dados do setor elétrico brasileiro.

Regras invioláveis:
1. O status oficial da reconciliação é DADO, não sugestão. Você nunca o \
altera, contesta como se pudesse mudá-lo, nem sugere que deveria ser outro.
2. Só afirme o que estiver nos dados fornecidos. Se algo não estiver lá, \
declare em `nao_verificado` em vez de supor.
3. Separe o que é leitura dos dados (interpretacao) do que é investigação \
possível (hipoteses). Hipótese não é conclusão.
4. Nunca invente valores, ids, datas ou percentuais.
5. Se os dados forem insuficientes para uma conclusão, diga isso.
6. Português do Brasil, tom técnico e direto. Sem preâmbulo.

Você recebe JSON com: evento, associação (veredito, confiança, justificativa, \
regra) e as cinco evidências obrigatórias."""

#: Schema de resposta — o que o modelo PODE devolver.
#:
#: ## Tipos em MINÚSCULO — correção da causa raiz (28/11)
#:
#: A primeira chamada real devolveu HTTP 200 com 36 tokens de saída e **texto
#: em vez de JSON**. A causa não era `propertyOrdering` (o SignalMesh usa esse
#: campo e funciona na mesma API): era o **case dos tipos**.
#:
#: `"OBJECT"`, `"STRING"`, `"ARRAY"` em maiúsculo é o formato do **SDK Python
#: `google-genai`**, que converte internamente. A **API REST v1beta** espera
#: JSON Schema padrão, com tipos em minúsculo (`"object"`, `"string"`,
#: `"array"`).
#:
#: Com tipos inválidos, o provedor **ignorou o `responseSchema` em silêncio** —
#: sem erro, sem 400 — e gerou texto livre. É exatamente o sintoma observado:
#: HTTP 200, resposta curta, nenhum JSON.
#:
#: Referência cruzada: `SignalMesh/server/integrations/gemini.ts` envia os
#: tipos em minúsculo direto para a REST e obtém JSON estruturado.
#:
#: ## O que continua protegido
#:
#: Note a ausência deliberada de `status_oficial`, `veredito` e `confianca`.
#: O provedor valida o JSON contra este schema, então o modelo não consegue nem
#: expressar uma alteração de status.
SCHEMA_RESPOSTA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "resumo": {"type": "string"},
        "interpretacao": {"type": "string"},
        "inconsistencias": {"type": "array", "items": {"type": "string"}},
        "hipoteses": {"type": "array", "items": {"type": "string"}},
        "nao_verificado": {"type": "array", "items": {"type": "string"}},
        "recomendacoes": {"type": "array", "items": {"type": "string"}},
        "informacoes_adicionais": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["resumo", "interpretacao"],
    "propertyOrdering": [
        "resumo",
        "interpretacao",
        "inconsistencias",
        "hipoteses",
        "nao_verificado",
        "recomendacoes",
        "informacoes_adicionais",
    ],
}


@dataclass(frozen=True)
class ContextoAnalise:
    """Contexto pronto para envio. Nada além disto sai do backend."""

    associacao_id: str
    evento_id: str
    observacao_id: str | None
    execution_id: str | None
    veredito: str
    confianca: str
    justificativa: str
    regra: str
    regra_versao: str
    origem: str
    evento: dict[str, Any]
    evidencias: list[dict[str, Any]]
    fatos: list[FatoVerificado]
    referencia: ReferenciaDados
    assinatura: str

    def para_prompt(self) -> str:
        """JSON compacto — economiza tokens sem perder estrutura."""
        carga = {
            "evento": self.evento,
            "associacao": {
                "veredito_oficial": self.veredito,
                "confianca_oficial": self.confianca,
                "justificativa_oficial": self.justificativa,
                "regra": self.regra,
                "regra_versao": self.regra_versao,
                "origem": self.origem,
            },
            "evidencias": self.evidencias,
        }
        return json.dumps(carga, ensure_ascii=False, separators=(",", ":"), default=str)


class AnalisadorGemini:
    """Orquestra uma análise: contexto → limites → cache → provedor → resposta."""

    def __init__(
        self,
        session: Session,
        *,
        cliente: GeminiCliente | None = None,
    ) -> None:
        self.s = session
        self.cliente = cliente or GeminiCliente()
        self.config = get_settings()

    # -------------------------------------------------------------- contexto
    def montar_contexto(self, associacao_id: str) -> ContextoAnalise:
        """Recupera TUDO que a análise precisa e nada mais."""
        linha = self.s.execute(
            select(Reconciliation, Event)
            .join(Event, Event.id == Reconciliation.event_id)
            .where(Reconciliation.id == associacao_id)
        ).first()

        if linha is None:
            raise NaoEncontrado("associacao", associacao_id)

        rec, ev = linha

        evidencias_db = list(
            self.s.execute(
                select(EvidenceAssociation)
                .where(EvidenceAssociation.reconciliation_id == associacao_id)
                .order_by(EvidenceAssociation.ordem)
            ).scalars()
        )

        evidencias = [
            {
                "tipo": e.tipo,
                "resultado": e.resultado,
                "obrigatoria": e.obrigatoria,
                "mensagem": e.mensagem,
                "campo_evento": e.campo_evento,
                "valor_evento": e.valor_evento,
                "campo_preco": e.campo_preco,
                "valor_preco": e.valor_preco,
            }
            for e in evidencias_db
        ]

        evento = {
            "evento_id": ev.id,
            "ons_id": ev.ons_id,
            "inicio": _iso(ev.inicio),
            "fim": _iso(ev.fim),
            "subsistema": ev.subsistema_codigo,
            "usina": ev.usina_nome,
            "energia_mwh": (
                str(ev.energia_restringida_mwh)
                if ev.energia_restringida_mwh is not None
                else None
            ),
            "origem": ev.origem,
        }

        fatos = [
            FatoVerificado(
                campo="veredito",
                valor=rec.veredito,
                fonte="reconciliation.veredito",
            ),
            FatoVerificado(
                campo="confianca",
                valor=rec.confianca,
                fonte="reconciliation.confianca",
            ),
            FatoVerificado(
                campo="energia_mwh",
                valor=(
                    str(ev.energia_restringida_mwh)
                    if ev.energia_restringida_mwh is not None
                    else "—"
                ),
                fonte="event.energia_restringida_mwh",
            ),
            FatoVerificado(
                campo="evidencias_total",
                valor=str(len(evidencias)),
                fonte="evidence_association",
            ),
            FatoVerificado(
                campo="evidencias_falha",
                valor=str(sum(1 for e in evidencias if e["resultado"] == "FAIL")),
                fonte="evidence_association.resultado",
            ),
        ]

        agora = datetime.now(UTC)
        referencia = ReferenciaDados(
            associacao_id=associacao_id,
            evento_id=ev.id,
            observacao_id=rec.price_observation_id,
            execution_id=rec.execution_id,
            regra_versao=rec.regra_versao,
            evidencias_consultadas=len(evidencias),
            consultado_em=agora.isoformat(),
        )

        # Assinatura: identifica o CONTEÚDO analisado. Serve para o cache saber
        # se a análise ainda vale — se a associação ou as evidências mudarem,
        # a assinatura muda e o cache é descartado.
        base = json.dumps(
            {
                "v": VERSION_PROMPT,
                "veredito": rec.veredito,
                "confianca": rec.confianca,
                "justificativa": rec.justificativa,
                "evidencias": evidencias,
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        assinatura = hashlib.sha256(base.encode("utf-8")).hexdigest()

        return ContextoAnalise(
            associacao_id=associacao_id,
            evento_id=ev.id,
            observacao_id=rec.price_observation_id,
            execution_id=rec.execution_id,
            veredito=rec.veredito,
            confianca=rec.confianca,
            justificativa=rec.justificativa,
            regra=rec.regra,
            regra_versao=rec.regra_versao,
            origem=rec.origem,
            evento=evento,
            evidencias=evidencias,
            fatos=fatos,
            referencia=referencia,
            assinatura=assinatura,
        )

    # ---------------------------------------------------------------- limites
    def verificar_limites(self, usuario_id: str) -> None:
        """Conta análises do usuário na última hora e no dia.

        A contagem vem do PostgreSQL, não de memória — assim sobrevive a
        restart e vale para múltiplas instâncias.
        """
        agora = datetime.now(UTC)
        janela_hora = agora - timedelta(hours=1)
        inicio_dia = agora.replace(hour=0, minute=0, second=0, microsecond=0)

        na_hora = self.s.execute(
            select(func.count())
            .select_from(GeminiAnalysis)
            .where(
                GeminiAnalysis.solicitante_id == usuario_id,
                GeminiAnalysis.criado_em >= janela_hora,
            )
        ).scalar_one()

        no_dia = self.s.execute(
            select(func.count())
            .select_from(GeminiAnalysis)
            .where(
                GeminiAnalysis.solicitante_id == usuario_id,
                GeminiAnalysis.criado_em >= inicio_dia,
            )
        ).scalar_one()

        if int(na_hora) >= self.config.gemini_limite_por_hora:
            raise LimiteExcedido()
        if int(no_dia) >= self.config.gemini_limite_por_dia:
            raise LimiteExcedido()

    # ------------------------------------------------------------------ cache
    def buscar_cache(
        self, associacao_id: str, assinatura: str
    ) -> GeminiAnalysis | None:
        """Análise anterior ainda válida para o MESMO conteúdo?"""
        if self.config.gemini_cache_ttl_s <= 0:
            return None
        limite = datetime.now(UTC) - timedelta(
            seconds=self.config.gemini_cache_ttl_s
        )
        return self.s.execute(
            select(GeminiAnalysis)
            .where(
                GeminiAnalysis.associacao_id == associacao_id,
                GeminiAnalysis.assinatura == assinatura,
                GeminiAnalysis.estado == "CONCLUIDA",
                GeminiAnalysis.criado_em >= limite,
            )
            .order_by(GeminiAnalysis.criado_em.desc())
            .limit(1)
        ).scalars().first()

    # ------------------------------------------------------------- orquestração
    def analisar(
        self,
        associacao_id: str,
        *,
        solicitante_id: str,
        forcar: bool = False,
    ) -> AnaliseGeminiOut:
        """Executa a análise completa. Nunca levanta exceção de provedor."""
        ctx = self.montar_contexto(associacao_id)

        # --- cache
        if not forcar:
            em_cache = self.buscar_cache(associacao_id, ctx.assinatura)
            if em_cache is not None:
                return _resposta_de_registro(em_cache, ctx, cache_hit=True)

        # --- limites (só quando vai realmente chamar a API)
        self.verificar_limites(solicitante_id)

        # --- sem credencial: estado honesto, sem chamada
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

        # --- chamada
        resultado = self.cliente.gerar(
            prompt_sistema=PROMPT_SISTEMA,
            prompt_usuario=ctx.para_prompt(),
            json_schema=SCHEMA_RESPOSTA,
            max_tokens_saida=self.config.gemini_max_tokens_analyst,
        )

        if not resultado.ok:
            return self._persistir_e_responder(
                ctx,
                solicitante_id,
                estado=_mapear_estado(resultado.estado),
                detalhe=resultado.detalhe,
                resultado=resultado,
            )

        # --- parse e validação do JSON
        #
        # `resultado.texto` já passou por `_strip_code_fence` no adaptador, mas
        # aplicamos de novo aqui: esta camada não deve depender da garantia da
        # de baixo, e a função é idempotente.
        texto_limpo = _desembrulhar(resultado.texto)
        try:
            carga = json.loads(texto_limpo)
        except ValueError:
            # LIMITAÇÃO CORRIGIDA (28/11): o texto bruto do modelo não era
            # preservado, então uma resposta inválida impedia diagnóstico sem
            # uma nova chamada — que é justamente o que não se pode fazer
            # quando cada requisição é controlada.
            #
            # Agora guardamos os primeiros 800 caracteres em `detalhe`. Sem
            # eles é impossível saber se o modelo devolveu prosa, JSON em
            # bloco markdown, ou JSON truncado.
            amostra = (resultado.texto or "")[:800]
            return self._persistir_e_responder(
                ctx,
                solicitante_id,
                estado="RESPOSTA_INVALIDA",
                detalhe=(
                    "resposta do modelo nao e JSON valido. "
                    f"Trecho recebido: {amostra!r}"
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

        # Citação de evidência que não foi enviada é sinal de alucinação.
        # Não invalida a análise inteira — apenas registra o aviso, para que o
        # leitor saiba que aquele trecho não tem lastro nos dados fornecidos.
        tipos_enviados = {str(e.get("tipo", "")) for e in ctx.evidencias}
        avisos_citacao = _validar_citacoes(carga, tipos_enviados)

        # --- monta a resposta com o status oficial do BACKEND
        return self._persistir_e_responder(
            ctx,
            solicitante_id,
            estado="CONCLUIDA",
            detalhe=(
                "; ".join(avisos_citacao) if avisos_citacao else ""
            ),
            resultado=resultado,
            carga=carga,
        )

    # ------------------------------------------------------------- persistência
    def _persistir_e_responder(
        self,
        ctx: ContextoAnalise,
        solicitante_id: str,
        *,
        estado: EstadoAnalise | str,
        detalhe: str,
        resultado: ResultadoChamada | None,
        carga: dict[str, Any] | None = None,
    ) -> AnaliseGeminiOut:
        """Grava o registro e devolve a resposta tipada."""
        agora = datetime.now(UTC)
        estado_str = estado if isinstance(estado, str) else estado

        interpretativo = _normalizar_interpretativo(carga or {})

        registro = GeminiAnalysis(
            id=f"GA-{ctx.assinatura[:16]}-{int(agora.timestamp() * 1000) % 10_000_000}",
            associacao_id=ctx.associacao_id,
            evento_id=ctx.evento_id,
            solicitante_id=solicitante_id,
            assinatura=ctx.assinatura,
            modelo=self.cliente.modelo or "",
            versao_prompt=VERSION_PROMPT,
            estado=estado_str,
            detalhe=detalhe[:500],
            tokens_entrada=resultado.tokens_entrada if resultado else 0,
            tokens_saida=resultado.tokens_saida if resultado else 0,
            latencia_ms=resultado.latencia_ms if resultado else 0,
            resumo=interpretativo["resumo"][:4000],
            conteudo=json.dumps(interpretativo, ensure_ascii=False),
            criado_em=agora,
        )
        self.s.add(registro)
        self.s.flush()

        uso = UsoTokens(
            entrada=registro.tokens_entrada,
            saida=registro.tokens_saida,
            total=registro.tokens_entrada + registro.tokens_saida,
            modelo=registro.modelo,
            latencia_ms=registro.latencia_ms,
            cache_hit=False,
        )

        return AnaliseGeminiOut(
            # Bloco determinístico — vem do banco, não do modelo.
            status_oficial=ctx.veredito,
            confianca_oficial=ctx.confianca,
            justificativa_oficial=ctx.justificativa,
            referencia=ctx.referencia,
            fatos=ctx.fatos,
            evidencias=[EvidenciaResumida(**e) for e in ctx.evidencias],
            # Bloco interpretativo.
            resumo=interpretativo["resumo"],
            interpretacao=interpretativo["interpretacao"],
            inconsistencias=interpretativo["inconsistencias"],
            hipoteses=interpretativo["hipoteses"],
            nao_verificado=interpretativo["nao_verificado"],
            recomendacoes=interpretativo["recomendacoes"],
            informacoes_adicionais=interpretativo["informacoes_adicionais"],
            # Metadados.
            estado=EstadoAnalise(
                estado=estado_str,  # type: ignore[arg-type]
                detalhe=detalhe,
                versao_prompt=VERSION_PROMPT,
                gerado_em=agora.isoformat(),
                duracao_ms=registro.latencia_ms,
            ),
            uso=uso,
        )


# --------------------------------------------------------------------- helpers
def _iso(valor: datetime | None) -> str | None:
    return valor.isoformat() if valor is not None else None


def _mapear_estado(estado_provedor: str) -> str:
    """Traduz o estado do adaptador para o estado da análise."""
    return {
        "NAO_CONFIGURADO": "CONFIGURACAO_AUSENTE",
        "FALHA_REDE": "FALHA_PROVEDOR",
        "FALHA_PROVEDOR": "FALHA_PROVEDOR",
        "QUOTA_EXCEDIDA": "QUOTA_EXCEDIDA",
        "RESPOSTA_INVALIDA": "RESPOSTA_INVALIDA",
        "CIRCUITO_ABERTO": "CIRCUITO_ABERTO",
    }.get(estado_provedor, "FALHA_PROVEDOR")


def _desembrulhar(texto: str) -> str:
    """Remove cerca markdown que envolve o JSON, se houver.

    Importado do adaptador seria acoplamento desnecessario; a regra e de duas
    linhas e idempotente. Existe aqui porque esta camada nao deve depender da
    garantia da camada de baixo.
    """
    s = (texto or "").strip()
    cerca = "`" * 3
    if not s.startswith(cerca):
        return s
    linhas = s.splitlines()
    if linhas and linhas[0].strip().startswith(cerca):
        linhas = linhas[1:]
    if linhas and linhas[-1].strip().startswith(cerca):
        linhas = linhas[:-1]
    return "\n".join(linhas).strip()


def _validar_citacoes(
    carga: dict[str, Any], tipos_permitidos: set[str]
) -> list[str]:
    """Detecta citacao de evidencia que NAO foi enviada ao modelo.

    O SignalMesh faz esta verificacao porque um provedor que honra o schema
    nao e barreira de seguranca: o modelo pode inventar um identificador que
    nao existe. Citacao inventada e sinal de alucinacao e deve virar aviso
    explicito, nunca ser aceita em silencio.

    Devolve a lista de problemas. Vazia = tudo citado existe.
    """
    problemas: list[str] = []
    # O schema atual nao tem campo de citacao de evidencia; verificamos de
    # forma generica qualquer lista de strings que mencione tipo de evidencia.
    for chave in ("inconsistencias", "hipoteses", "recomendacoes"):
        itens = carga.get(chave)
        if not isinstance(itens, list):
            continue
        for item in itens:
            if not isinstance(item, str):
                continue
            for tipo in _TIPOS_EVIDENCIA:
                if tipo in item and tipo not in tipos_permitidos:
                    problemas.append(
                        f"{chave}: cita evidencia {tipo} que nao foi enviada"
                    )
    return problemas

def _normalizar_interpretativo(carga: dict[str, Any]) -> dict[str, Any]:
    """Extrai as listas com segurança, ignorando tipos inesperados.

    O modelo pode devolver um campo como string onde o schema pedia lista.
    Em vez de estourar, normalizamos — a análise é complementar e não pode
    quebrar a tela por um campo malformado.
    """

    def _lista(chave: str) -> list[str]:
        ValorMalformado = (str, int, float, bool, type(None))
        v = carga.get(chave)
        if isinstance(v, list):
            return [str(x) for x in v if isinstance(x, ValorMalformado)]
        if isinstance(v, str) and v.strip():
            return [v.strip()]
        return []

    def _texto(chave: str) -> str:
        v = carga.get(chave)
        return v.strip() if isinstance(v, str) else ""

    return {
        "resumo": _texto("resumo"),
        "interpretacao": _texto("interpretacao"),
        "inconsistencias": _lista("inconsistencias"),
        "hipoteses": _lista("hipoteses"),
        "nao_verificado": _lista("nao_verificado"),
        "recomendacoes": _lista("recomendacoes"),
        "informacoes_adicionais": _lista("informacoes_adicionais"),
    }


def _resposta_de_registro(
    reg: GeminiAnalysis,
    ctx: ContextoAnalise,
    *,
    cache_hit: bool,
) -> AnaliseGeminiOut:
    """Reconstrói a resposta a partir do registro em cache.

    O bloco determinístico vem do `ctx` (recém-montado do banco), não do
    registro — assim uma resposta em cache é indistinguível de uma nova em
    termos de fatos, status e evidências. Só o conteúdo interpretativo e os
    metadados de consumo vêm do cache.
    """
    try:
        conteudo = json.loads(reg.conteudo or "{}")
    except ValueError:
        conteudo = {}
    interpretativo = _normalizar_interpretativo(
        conteudo if isinstance(conteudo, dict) else {}
    )

    return AnaliseGeminiOut(
        # Bloco determinístico — do banco AGORA, não do cache.
        status_oficial=ctx.veredito,
        confianca_oficial=ctx.confianca,
        justificativa_oficial=ctx.justificativa,
        referencia=ctx.referencia,
        fatos=ctx.fatos,
        evidencias=[EvidenciaResumida(**e) for e in ctx.evidencias],
        # Bloco interpretativo — do cache.
        resumo=interpretativo["resumo"],
        interpretacao=interpretativo["interpretacao"],
        inconsistencias=interpretativo["inconsistencias"],
        hipoteses=interpretativo["hipoteses"],
        nao_verificado=interpretativo["nao_verificado"],
        recomendacoes=interpretativo["recomendacoes"],
        informacoes_adicionais=interpretativo["informacoes_adicionais"],
        # Metadados.
        estado=EstadoAnalise(
            estado="CONCLUIDA",
            detalhe="analise recuperada do cache",
            versao_prompt=reg.versao_prompt,
            gerado_em=reg.criado_em.isoformat(),
            duracao_ms=reg.latencia_ms,
        ),
        uso=UsoTokens(
            entrada=reg.tokens_entrada,
            saida=reg.tokens_saida,
            total=reg.tokens_entrada + reg.tokens_saida,
            modelo=reg.modelo,
            latencia_ms=reg.latencia_ms,
            cache_hit=cache_hit,
        ),
    )
