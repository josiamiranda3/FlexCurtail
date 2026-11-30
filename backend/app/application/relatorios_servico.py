"""Serviço de Relatórios Inteligentes.

## Fluxo

```
parâmetros
  → consolidar (determinístico, SQL)
  → [opcional] interpretar (Gemini, sem tocar em número)
  → montar RelatorioOut
  → persistir conteúdo congelado
```

## Ponto crítico: falha da IA não derruba o relatório

O relatório é útil sem IA. Se o provedor falhar, o documento sai com
`estado = CONCLUIDO_SEM_IA` e `interpretacao = None` — não com erro 500.

A exceção é `SEM_DADOS`: sem dado não há relatório, e chamar a IA seria gasto
inútil.

## O schema enviado à IA não tem campo numérico

Mesmo princípio do Intelligence: o modelo recebe os números no prompt e não
consegue expressá-los na resposta. A seção interpretativa é texto.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas_relatorios import (
    EstadoRelatorio,
    InterpretacaoIA,
    RelatorioOut,
    RelatorioResumo,
    SecaoRelatorio,
    TipoRelatorio,
)
from app.application.relatorios_consolidacao import (
    VERSION_TEMPLATE,
    ConsolidadorRelatorio,
    ContextoRelatorio,
)
from app.core.config import get_settings
from app.core.errors import NaoEncontrado
from app.infrastructure.gemini import GeminiCliente
from app.persistence.schema import Report

__all__ = ["ServicoRelatorios", "VERSION_PROMPT_RELATORIO"]

VERSION_PROMPT_RELATORIO = "report-v1"

PROMPT_SISTEMA_RELATORIO = """Você redige a seção interpretativa de um \
relatório operacional do FlexCurtail, plataforma de reconciliação de dados do \
setor elétrico brasileiro.

Você recebe os indicadores JÁ CALCULADOS por um motor determinístico.

Regras invioláveis:
1. Os números são DADOS. Você nunca os altera, recalcula ou contesta.
2. Sua função é INTERPRETAR: o que os indicadores sugerem, o que merece \
atenção, o que não pode ser concluído.
3. Nunca invente valores, percentuais, datas ou identificadores. Use apenas o \
que foi fornecido.
4. Separe observação (o que os dados mostram) de hipótese (o que poderia \
explicar). Hipótese não é conclusão.
5. Se a amostra for pequena, diga isso explicitamente.
6. Não sugira que um veredito deveria ser diferente. O motor decide.
7. Não apresente valores de referência como compensação oficial ou crédito \
reconhecido.
8. Português do Brasil, tom técnico e sóbrio. Sem preâmbulo, sem saudação."""

#: Campos permitidos na resposta. Nenhum é numérico.
SCHEMA_RELATORIO: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sintese": {"type": "string"},
        "padroes": {"type": "array", "items": {"type": "string"}},
        "tendencias": {"type": "array", "items": {"type": "string"}},
        "hipoteses": {"type": "array", "items": {"type": "string"}},
        "limitacoes": {"type": "array", "items": {"type": "string"}},
        "recomendacoes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["sintese"],
    "propertyOrdering": [
        "sintese",
        "padroes",
        "tendencias",
        "hipoteses",
        "limitacoes",
        "recomendacoes",
    ],
}


class ServicoRelatorios:
    """Gera, persiste e consulta relatórios."""

    def __init__(
        self, session: Session, *, cliente: GeminiCliente | None = None
    ) -> None:
        self.s = session
        self.cliente = cliente or GeminiCliente()
        self.config = get_settings()

    # ================================================================ GERAÇÃO
    def gerar(
        self,
        *,
        usuario_id: str,
        tipo: TipoRelatorio,
        de: datetime | None,
        ate: datetime | None,
        subsistema: str | None,
        incluir_ia: bool = True,
    ) -> RelatorioOut:
        """Gera o relatório. Nunca levanta exceção de provedor."""
        inicio = datetime.now(UTC)
        consolidador = ConsolidadorRelatorio(self.s)
        ctx = consolidador.consolidar(
            tipo=tipo, de=de, ate=ate, subsistema=subsistema
        )

        if not ctx.tem_dados:
            return self._persistir(
                usuario_id=usuario_id,
                ctx=ctx,
                interpretacao=None,
                estado="SEM_DADOS",
                detalhe=(
                    "O periodo informado nao possui associacoes. Nenhuma "
                    "chamada ao provedor foi feita."
                ),
                inicio=inicio,
            )

        interpretacao: InterpretacaoIA | None = None
        estado = "CONCLUIDO_SEM_IA"
        detalhe = ""

        if not incluir_ia:
            detalhe = "Interpretacao por IA nao solicitada."
        elif not self.cliente.configurado:
            detalhe = (
                "FLEXCURTAIL_GEMINI_API_KEY ausente: relatorio gerado com "
                "indicadores deterministicos e sem secao interpretativa."
            )
        else:
            interpretacao, estado, detalhe = self._interpretar(ctx)

        return self._persistir(
            usuario_id=usuario_id,
            ctx=ctx,
            interpretacao=interpretacao,
            estado=estado,
            detalhe=detalhe,
            inicio=inicio,
        )

    def _interpretar(
        self, ctx: ContextoRelatorio
    ) -> tuple[InterpretacaoIA | None, str, str]:
        """Chama o provedor. Em qualquer falha, devolve None sem derrubar."""
        resultado = self.cliente.gerar(
            prompt_sistema=PROMPT_SISTEMA_RELATORIO,
            prompt_usuario=ctx.para_prompt(),
            json_schema=SCHEMA_RELATORIO,
            max_tokens_saida=self.config.gemini_max_tokens_relatorio,
        )

        if not resultado.ok:
            return (
                None,
                "FALHA_IA",
                (
                    "A secao interpretativa nao pode ser gerada "
                    f"({resultado.estado}). Os indicadores deterministicos "
                    "permanecem completos e verificaveis."
                    + (f" Detalhe: {resultado.detalhe}" if resultado.detalhe else "")
                ),
            )

        try:
            carga = json.loads(resultado.texto)
        except ValueError:
            return (
                None,
                "FALHA_IA",
                (
                    "A resposta do provedor nao e JSON valido. Os indicadores "
                    "deterministicos permanecem completos. Trecho: "
                    f"{(resultado.texto or '')[:300]!r}"
                ),
            )

        if not isinstance(carga, dict):
            return (
                None,
                "FALHA_IA",
                "A resposta do provedor nao e objeto JSON.",
            )

        interp = _normalizar(carga, resultado, self.cliente.modelo or "")
        return interp, "CONCLUIDO", ""

    # ============================================================= PERSISTÊNCIA
    def _persistir(
        self,
        *,
        usuario_id: str,
        ctx: ContextoRelatorio,
        interpretacao: InterpretacaoIA | None,
        estado: str,
        detalhe: str,
        inicio: datetime,
    ) -> RelatorioOut:
        agora = datetime.now(UTC)
        duracao = int((agora - inicio).total_seconds() * 1000)

        relatorio = RelatorioOut(
            id=f"RP-{uuid4().hex[:16]}",
            tipo=ctx.tipo,
            titulo=ctx.titulo,
            subtitulo=ctx.subtitulo,
            periodo_de=ctx.de.isoformat() if ctx.de else "inicio-do-historico",
            periodo_ate=ctx.ate.isoformat() if ctx.ate else "fim-do-historico",
            subsistema=ctx.subsistema,
            gerado_em=agora.isoformat(),
            gerado_por=usuario_id,
            versao_template=VERSION_TEMPLATE,
            secoes=ctx.secoes,
            notas=ctx.notas,
            fontes=ctx.fontes,
            limitacoes_dados=ctx.limitacoes,
            interpretacao=interpretacao,
            estado=EstadoRelatorio(
                estado=estado,  # type: ignore[arg-type]
                detalhe=detalhe,
                duracao_ms=duracao,
                com_ia=interpretacao is not None,
            ),
            assinatura=ctx.assinatura,
        )

        self.s.add(
            Report(
                id=relatorio.id,
                usuario_id=usuario_id,
                tipo=ctx.tipo,
                titulo=ctx.titulo[:200],
                periodo_de=ctx.de,
                periodo_ate=ctx.ate,
                subsistema=ctx.subsistema,
                assinatura=ctx.assinatura,
                versao_template=VERSION_TEMPLATE,
                estado=estado,
                detalhe=detalhe[:500],
                # Conteúdo CONGELADO: o relatório não muda se o banco mudar.
                conteudo_json=relatorio.model_dump_json(),
                com_ia=interpretacao is not None,
                modelo=interpretacao.modelo if interpretacao else None,
                tokens_entrada=interpretacao.tokens_entrada if interpretacao else 0,
                tokens_saida=interpretacao.tokens_saida if interpretacao else 0,
                gerado_em=agora,
            )
        )
        self.s.flush()
        return relatorio

    # ================================================================ CONSULTA
    def obter(self, *, usuario_id: str, relatorio_id: str) -> RelatorioOut:
        """Recupera o relatório CONGELADO. Só do próprio usuário."""
        reg = self.s.execute(
            select(Report).where(
                Report.id == relatorio_id,
                Report.usuario_id == usuario_id,
            )
        ).scalars().first()
        if reg is None:
            raise NaoEncontrado("relatorio", relatorio_id)

        try:
            carga = json.loads(reg.conteudo_json)
        except ValueError as exc:
            raise NaoEncontrado("relatorio", relatorio_id) from exc
        return RelatorioOut.model_validate(carga)

    def listar(
        self,
        *,
        usuario_id: str,
        page: int = 1,
        page_size: int = 20,
        tipo: TipoRelatorio | None = None,
    ) -> tuple[list[RelatorioResumo], int]:
        """Lista relatórios do usuário, mais recentes primeiro."""
        from sqlalchemy import func

        filtros = [Report.usuario_id == usuario_id]
        if tipo:
            filtros.append(Report.tipo == tipo)

        total = int(
            self.s.execute(
                select(func.count()).select_from(Report).where(*filtros)
            ).scalar_one()
        )

        registros = self.s.execute(
            select(Report)
            .where(*filtros)
            .order_by(Report.gerado_em.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).scalars().all()

        return [
            RelatorioResumo(
                id=r.id,
                tipo=r.tipo,  # type: ignore[arg-type]
                titulo=r.titulo,
                periodo_de=(
                    r.periodo_de.isoformat() if r.periodo_de else "inicio"
                ),
                periodo_ate=r.periodo_ate.isoformat() if r.periodo_ate else "fim",
                subsistema=r.subsistema,
                gerado_em=r.gerado_em.isoformat(),
                estado=r.estado,
                com_ia=r.com_ia,
            )
            for r in registros
        ], total


def _normalizar(
    carga: dict[str, Any], resultado: Any, modelo: str
) -> InterpretacaoIA:
    """Extrai as listas com segurança. Campo malformado não quebra a tela."""

    def _lista(chave: str) -> list[str]:
        v = carga.get(chave)
        if isinstance(v, list):
            return [str(x) for x in v if isinstance(x, (str, int, float))]
        if isinstance(v, str) and v.strip():
            return [v.strip()]
        return []

    sintese = carga.get("sintese")
    return InterpretacaoIA(
        sintese=sintese.strip() if isinstance(sintese, str) else "",
        padroes=_lista("padroes"),
        tendencias=_lista("tendencias"),
        hipoteses=_lista("hipoteses"),
        limitacoes=_lista("limitacoes"),
        recomendacoes=_lista("recomendacoes"),
        modelo=modelo,
        versao_prompt=VERSION_PROMPT_RELATORIO,
        tokens_entrada=getattr(resultado, "tokens_entrada", 0),
        tokens_saida=getattr(resultado, "tokens_saida", 0),
        gerada=True,
    )


def secao_interpretativa(interp: InterpretacaoIA) -> SecaoRelatorio:
    """Converte a interpretação em seção renderizável."""
    itens: list[str] = []
    for rotulo, lista in (
        ("Padrões observados", interp.padroes),
        ("Tendências", interp.tendencias),
        ("Hipóteses", interp.hipoteses),
        ("Limitações", interp.limitacoes),
        ("Recomendações", interp.recomendacoes),
    ):
        for item in lista:
            itens.append(f"{rotulo}: {item}")

    return SecaoRelatorio(
        id="interpretacao",
        titulo="Interpretação assistida por IA",
        texto=interp.sintese,
        colunas=["Observações"] if itens else [],
        linhas=[],
        natureza="INTERPRETATIVA",
    )
