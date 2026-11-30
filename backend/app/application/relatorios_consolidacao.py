"""Consolidação determinística dos Relatórios Inteligentes.

## Fronteira

Este módulo **lê** e **agrega**. Nunca escreve em `reconciliation`,
`evidence_association`, `calculation` ou `audit_event`.

Ele reutiliza `IntelligenceGemini.apurar` para o agregado de período — a mesma
consulta já validada pelo módulo Intelligence. Não há segunda implementação de
contagem, o que evita duas fontes de verdade que divergem com o tempo.

## O que cada tipo de relatório acrescenta

| Tipo | Foco |
|---|---|
| `EXECUTIVO` | panorama + distribuição + destaques |
| `PERIODO` | evolução temporal (série por dia) |
| `SUBSISTEMA` | comparação entre subsistemas |
| `ANOMALIAS` | desvios e as evidências que os explicam |

Todos compartilham o mesmo núcleo determinístico; o que muda é o recorte e o
conjunto de seções.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas_relatorios import (
    FonteDados,
    IndicadorKpi,
    LinhaTabela,
    NotaMetodologica,
    SecaoRelatorio,
    SerieGrafico,
    TipoRelatorio,
)
from app.application.intelligence_gemini import (
    LIMIAR_DESVIO_PERCENTUAL,
    MINIMO_PARA_ANALISE,
    IntelligenceGemini,
)
from app.persistence.schema import (
    Calculation,
    Event,
    EvidenceAssociation,
    Reconciliation,
)

__all__ = ["ConsolidadorRelatorio", "VERSION_TEMPLATE", "ContextoRelatorio"]

VERSION_TEMPLATE = "report-v1"

#: Nº máximo de linhas de tabela por seção. Relatório é leitura, não dump.
MAX_LINHAS_TABELA = 20

ROTULO_VEREDITO = {
    "ASSOCIATED": "Associada",
    "NO_MATCH": "Sem correspondência",
    "INCOMPATIBLE": "Incompatível",
    "INSUFFICIENT_INFORMATION": "Informação insuficiente",
    "SYNTHETIC": "Sintética",
}

ROTULO_SUBSISTEMA = {
    "N": "Norte",
    "NE": "Nordeste",
    "S": "Sul",
    "SE": "Sudeste/Centro-Oeste",
}


@dataclass(frozen=True)
class ContextoRelatorio:
    """Dados consolidados, prontos para virar seções."""

    tipo: TipoRelatorio
    titulo: str
    subtitulo: str
    de: datetime | None
    ate: datetime | None
    subsistema: str | None
    secoes: list[SecaoRelatorio]
    notas: list[NotaMetodologica]
    fontes: list[FonteDados]
    limitacoes: list[str]
    assinatura: str
    tem_dados: bool

    def para_prompt(self) -> str:
        """Resumo compacto para a IA — só números, sem texto de seção."""
        carga = {
            "tipo": self.tipo,
            "periodo": {
                "de": self.de.isoformat() if self.de else "inicio",
                "ate": self.ate.isoformat() if self.ate else "fim",
            },
            "subsistema": self.subsistema,
            "kpis": [
                {"rotulo": k.rotulo, "valor": k.valor, "unidade": k.unidade}
                for s in self.secoes
                for k in s.kpis
            ],
            "tabelas": {
                s.id: {
                    "colunas": s.colunas,
                    "linhas": [ln.celulas for ln in s.linhas],
                }
                for s in self.secoes
                if s.linhas
            },
            "limitacoes": self.limitacoes,
        }
        return json.dumps(carga, ensure_ascii=False, separators=(",", ":"), default=str)


class ConsolidadorRelatorio:
    """Monta o relatório a partir de consultas verificáveis."""

    def __init__(self, session: Session) -> None:
        self.s = session
        self._intelligence = IntelligenceGemini(session)

    # ================================================================== PÚBLICO
    def consolidar(
        self,
        *,
        tipo: TipoRelatorio,
        de: datetime | None,
        ate: datetime | None,
        subsistema: str | None,
    ) -> ContextoRelatorio:
        """Consolida os dados do recorte. Determinístico, sem IA."""
        agregado = self._intelligence.apurar(
            de=de, ate=ate, subsistema=subsistema
        )
        agg = agregado.agregado

        fontes = self._fontes(de, ate, subsistema)
        limitacoes: list[str] = []

        if agg.associacoes == 0:
            return ContextoRelatorio(
                tipo=tipo,
                titulo=self._titulo(tipo, de, ate, subsistema),
                subtitulo="",
                de=de,
                ate=ate,
                subsistema=subsistema,
                secoes=[],
                notas=self._notas(),
                fontes=fontes,
                limitacoes=["O periodo informado nao possui associacoes."],
                assinatura=self._assinatura(tipo, de, ate, subsistema, {}),
                tem_dados=False,
            )

        if agg.associacoes < MINIMO_PARA_ANALISE:
            limitacoes.append(
                f"Amostra pequena ({agg.associacoes} associacoes): percentuais "
                "podem variar muito e nao sustentam conclusao estatistica."
            )
        if agg.cobertura_percentual < 100.0:
            limitacoes.append(
                f"Cobertura de {agg.cobertura_percentual}%: "
                f"{agg.eventos_no_periodo - agg.eventos_avaliados} evento(s) do "
                "periodo ainda sem reconciliacao."
            )

        secoes: list[SecaoRelatorio] = []

        # --- 1. Panorama (todos os tipos)
        secoes.append(self._secao_panorama(agg, agregado.escopo))

        # --- 2. Distribuição por veredito (todos, exceto ANOMALIAS)
        if tipo != "ANOMALIAS":
            secoes.append(self._secao_distribuicao(agg))

        # --- 3. Seções específicas
        if tipo == "PERIODO":
            secoes.append(self._secao_evolucao(de, ate, subsistema))
        if tipo in ("SUBSISTEMA", "EXECUTIVO"):
            secoes.append(self._secao_subsistemas(de, ate))
        if tipo == "ANOMALIAS":
            secoes.append(self._secao_anomalias(agg))
            secoes.append(self._secao_evidencias_falha(de, ate, subsistema))
        if tipo == "EXECUTIVO":
            secoes.append(self._secao_financeiro(de, ate, subsistema))
            secoes.append(self._secao_destaques(de, ate, subsistema))

        return ContextoRelatorio(
            tipo=tipo,
            titulo=self._titulo(tipo, de, ate, subsistema),
            subtitulo=(
                f"{ROTULO_SUBSISTEMA.get(subsistema or '', 'Todos os subsistemas')}"
                f" · {agg.associacoes:,} associacoes analisadas".replace(",", ".")
            ),
            de=de,
            ate=ate,
            subsistema=subsistema,
            # Uma secao apenas com texto NAO e uma secao vazia: 'nenhuma
            # anomalia detectada' e um RESULTADO, e some-la faria o leitor
            # concluir que a deteccao falhou. Preservamos texto tambem.
            secoes=[s for s in secoes if s.kpis or s.linhas or s.series or s.texto],
            notas=self._notas(),
            fontes=fontes,
            limitacoes=limitacoes,
            assinatura=self._assinatura(
                tipo, de, ate, subsistema, agg.model_dump()
            ),
            tem_dados=True,
        )

    # ================================================================ SEÇÕES
    def _secao_panorama(self, agg: Any, escopo: str) -> SecaoRelatorio:
        kpis = [
            IndicadorKpi(
                chave="associacoes",
                rotulo="Associações",
                valor=f"{agg.associacoes:,}".replace(",", "."),
                fonte="reconciliation",
                detalhe=f"Escopo: {escopo}",
            ),
            IndicadorKpi(
                chave="eventos",
                rotulo="Eventos no período",
                valor=f"{agg.eventos_no_periodo:,}".replace(",", "."),
                fonte="event",
                detalhe=f"{agg.eventos_avaliados:,} avaliados".replace(",", "."),
            ),
            IndicadorKpi(
                chave="cobertura",
                rotulo="Cobertura",
                valor=f"{agg.cobertura_percentual:.1f}",
                unidade="%",
                fonte="reconciliation / event",
                detalhe="Eventos com reconciliação",
            ),
            IndicadorKpi(
                chave="evidencias",
                rotulo="Evidências",
                valor=f"{agg.evidencias:,}".replace(",", "."),
                fonte="evidence_association",
                detalhe=f"{agg.evidencias_por_associacao:.2f} por associação",
            ),
        ]
        return SecaoRelatorio(
            id="panorama",
            titulo="Panorama",
            texto=(
                "Indicadores consolidados do período de referência, calculados "
                "diretamente sobre as tabelas de eventos e reconciliações."
            ),
            kpis=kpis,
        )

    def _secao_distribuicao(self, agg: Any) -> SecaoRelatorio:
        linhas = [
            LinhaTabela(
                celulas=[
                    ROTULO_VEREDITO.get(d.veredito, d.veredito),
                    f"{d.total:,}".replace(",", "."),
                    f"{d.percentual:.2f}%",
                ],
                destaque=d.veredito in ("INCOMPATIBLE", "NO_MATCH"),
            )
            for d in agg.distribuicao
        ]
        series = [
            SerieGrafico(
                rotulo="Distribuição por veredito",
                valores=[d.total for d in agg.distribuicao],
                categorias=[
                    ROTULO_VEREDITO.get(d.veredito, d.veredito)
                    for d in agg.distribuicao
                ],
            )
        ]
        return SecaoRelatorio(
            id="distribuicao",
            titulo="Distribuição por veredito",
            texto=(
                "Resultado do motor determinístico de reconciliação. Estes "
                "vereditos não são alterados por interpretação de IA."
            ),
            colunas=["Veredito", "Associações", "Participação"],
            linhas=linhas,
            series=series,
        )

    def _secao_evolucao(
        self, de: datetime | None, ate: datetime | None, subsistema: str | None
    ) -> SecaoRelatorio:
        """Série diária de associações no período."""
        filtros = []
        if de is not None:
            filtros.append(Event.inicio >= de)
        if ate is not None:
            filtros.append(Event.inicio < ate)
        if subsistema:
            filtros.append(Event.subsistema_codigo == subsistema)

        consulta = (
            select(
                func.date(Event.inicio).label("dia"),
                func.count(Reconciliation.id),
            )
            .select_from(Reconciliation)
            .join(Event, Event.id == Reconciliation.event_id)
            .group_by(func.date(Event.inicio))
            .order_by(func.date(Event.inicio))
        )
        if filtros:
            consulta = consulta.where(*filtros)

        linhas_brutas = self.s.execute(consulta).all()
        if not linhas_brutas:
            return SecaoRelatorio(
                id="evolucao", titulo="Evolução no período", texto="Sem dados."
            )

        # Tabela: só os destaques (maior e menor dia), não os 30 dias.
        ordenado = sorted(linhas_brutas, key=lambda kv: int(kv[1]), reverse=True)
        destaques = ordenado[:5] + ordenado[-5:] if len(ordenado) > 10 else ordenado
        vistos: set[str] = set()
        linhas: list[LinhaTabela] = []
        for dia, total in destaques:
            chave = str(dia)
            if chave in vistos:
                continue
            vistos.add(chave)
            linhas.append(
                LinhaTabela(celulas=[chave, f"{int(total):,}".replace(",", ".")])
            )

        return SecaoRelatorio(
            id="evolucao",
            titulo="Evolução no período",
            texto=(
                f"Série diária de associações ao longo de "
                f"{len(linhas_brutas)} dia(s) com movimento. "
                "A tabela mostra os dias de maior e menor volume."
            ),
            colunas=["Dia", "Associações"],
            linhas=linhas[:MAX_LINHAS_TABELA],
            series=[
                SerieGrafico(
                    rotulo="Associações por dia",
                    valores=[int(n) for _d, n in linhas_brutas],
                    categorias=[str(d) for d, _n in linhas_brutas],
                )
            ],
        )

    def _secao_subsistemas(
        self, de: datetime | None, ate: datetime | None
    ) -> SecaoRelatorio:
        filtros = []
        if de is not None:
            filtros.append(Event.inicio >= de)
        if ate is not None:
            filtros.append(Event.inicio < ate)

        consulta = (
            select(Event.subsistema_codigo, func.count(Reconciliation.id))
            .select_from(Reconciliation)
            .join(Event, Event.id == Reconciliation.event_id)
            .group_by(Event.subsistema_codigo)
            .order_by(func.count(Reconciliation.id).desc())
        )
        if filtros:
            consulta = consulta.where(*filtros)

        linhas_brutas = self.s.execute(consulta).all()
        total = sum(int(n) for _s, n in linhas_brutas) or 1

        linhas = [
            LinhaTabela(
                celulas=[
                    ROTULO_SUBSISTEMA.get(str(s), str(s) or "Não informado"),
                    f"{int(n):,}".replace(",", "."),
                    f"{100.0 * int(n) / total:.2f}%",
                ]
            )
            for s, n in linhas_brutas
        ]
        return SecaoRelatorio(
            id="subsistemas",
            titulo="Distribuição por subsistema",
            texto=(
                "Concentração das ocorrências entre os subsistemas do SIN. "
                "Percentuais calculados sobre o total do período."
            ),
            colunas=["Subsistema", "Associações", "Participação"],
            linhas=linhas,
            series=[
                SerieGrafico(
                    rotulo="Associações por subsistema",
                    valores=[int(n) for _s, n in linhas_brutas],
                    categorias=[
                        ROTULO_SUBSISTEMA.get(str(s), str(s) or "N/I")
                        for s, _n in linhas_brutas
                    ],
                )
            ],
        )

    def _secao_anomalias(self, agg: Any) -> SecaoRelatorio:
        if not agg.anomalias:
            return SecaoRelatorio(
                id="anomalias",
                titulo="Anomalias detectadas",
                texto=(
                    "Nenhum desvio acima do limiar de "
                    f"{LIMIAR_DESVIO_PERCENTUAL:.0f}% em relacao a media "
                    "historica. A ausencia de anomalia e um resultado, nao "
                    "uma falha de deteccao."
                ),
            )

        linhas = [
            LinhaTabela(
                celulas=[
                    a.tipo.replace("TAXA_", ""),
                    f"{a.valor_observado:.2f}%",
                    f"{a.valor_referencia:.2f}%",
                    f"{a.desvio_percentual:+.2f}%",
                    a.severidade,
                ],
                destaque=a.severidade == "ALTA",
            )
            for a in agg.anomalias
        ]
        return SecaoRelatorio(
            id="anomalias",
            titulo="Anomalias detectadas",
            texto=(
                "Desvios identificados pelo motor deterministico, comparando a "
                f"taxa do recorte com a media historica (limiar "
                f"{LIMIAR_DESVIO_PERCENTUAL:.0f}%). A IA interpreta, mas nao "
                "detecta: os desvios abaixo sao aritmeticos."
            ),
            colunas=["Indicador", "Observado", "Referência", "Desvio", "Severidade"],
            linhas=linhas,
        )

    def _secao_evidencias_falha(
        self, de: datetime | None, ate: datetime | None, subsistema: str | None
    ) -> SecaoRelatorio:
        filtros = []
        if de is not None:
            filtros.append(Event.inicio >= de)
        if ate is not None:
            filtros.append(Event.inicio < ate)
        if subsistema:
            filtros.append(Event.subsistema_codigo == subsistema)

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
        if filtros:
            consulta = consulta.where(*filtros)

        linhas_brutas = self.s.execute(consulta).all()
        linhas = [
            LinhaTabela(celulas=[str(t), f"{int(n):,}".replace(",", ".")])
            for t, n in linhas_brutas
        ]
        return SecaoRelatorio(
            id="evidencias_falha",
            titulo="Evidências em falha",
            texto=(
                "Tipos de evidência obrigatória que falharam com mais frequência. "
                "É o primeiro lugar a investigar quando a taxa de informação "
                "insuficiente sobe."
            ),
            colunas=["Tipo de evidência", "Falhas"],
            linhas=linhas,
        )

    def _secao_financeiro(
        self, de: datetime | None, ate: datetime | None, subsistema: str | None
    ) -> SecaoRelatorio:
        """Valores de referência do motor. NÃO são compensações oficiais."""
        consulta = (
            select(
                func.count(Calculation.id),
                func.coalesce(func.sum(Calculation.valor_referencia), 0),
                func.coalesce(func.sum(Calculation.valor_alocado), 0),
            )
            .select_from(Calculation)
            .join(Event, Event.id == Calculation.event_id)
        )
        filtros = []
        if de is not None:
            filtros.append(Event.inicio >= de)
        if ate is not None:
            filtros.append(Event.inicio < ate)
        if subsistema:
            filtros.append(Event.subsistema_codigo == subsistema)
        if filtros:
            consulta = consulta.where(*filtros)

        n, soma_ref, soma_aloc = self.s.execute(consulta).one()

        def _brl(v: Any) -> str:
            d = Decimal(str(v or 0))
            inteiro, _, centavos = f"{d:.2f}".partition(".")
            grupos: list[str] = []
            while len(inteiro) > 3:
                grupos.insert(0, inteiro[-3:])
                inteiro = inteiro[:-3]
            grupos.insert(0, inteiro)
            return f"R$ {'.'.join(grupos)},{centavos}"

        kpis = [
            IndicadorKpi(
                chave="calc_execucoes",
                rotulo="Execuções de cálculo",
                valor=f"{int(n):,}".replace(",", "."),
                fonte="calculation",
            ),
            IndicadorKpi(
                chave="valor_referencia",
                rotulo="Valor de referência",
                valor=_brl(soma_ref),
                fonte="calculation.valor_referencia",
                detalhe="Estimativa do motor — não é compensação oficial",
            ),
            IndicadorKpi(
                chave="valor_alocado",
                rotulo="Valor alocado",
                valor=_brl(soma_aloc),
                fonte="calculation.valor_alocado",
                detalhe="Alocação simulada — não é crédito reconhecido",
            ),
        ]
        return SecaoRelatorio(
            id="financeiro",
            titulo="Valores de referência",
            texto=(
                "Valores produzidos pelo motor de cálculo a partir dos cenários "
                "cadastrados. São estimativas de referência: não constituem "
                "compensação oficial, crédito reconhecido ou valor regulatório "
                "garantido."
            ),
            kpis=kpis,
            colunas=[],
            linhas=[],
        )

    def _secao_destaques(
        self, de: datetime | None, ate: datetime | None, subsistema: str | None
    ) -> SecaoRelatorio:
        """Maiores eventos por energia restringida."""
        filtros = []
        if de is not None:
            filtros.append(Event.inicio >= de)
        if ate is not None:
            filtros.append(Event.inicio < ate)
        if subsistema:
            filtros.append(Event.subsistema_codigo == subsistema)

        consulta = (
            select(Event.ons_id, Event.usina_nome, Event.subsistema_codigo,
                   Event.inicio, Event.energia_restringida_mwh)
            .order_by(Event.energia_restringida_mwh.desc())
            .limit(MAX_LINHAS_TABELA)
        )
        if filtros:
            consulta = consulta.where(*filtros)

        linhas_brutas = self.s.execute(consulta).all()
        linhas = [
            LinhaTabela(
                celulas=[
                    str(ons),
                    (nome or "—")[:34],
                    ROTULO_SUBSISTEMA.get(str(sub), str(sub) or "N/I"),
                    inicio.strftime("%d/%m/%Y %H:%M"),
                    f"{Decimal(str(energia or 0)):,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                ]
            )
            for ons, nome, sub, inicio, energia in linhas_brutas
        ]
        return SecaoRelatorio(
            id="destaques",
            titulo="Maiores eventos por energia restringida",
            texto=(
                f"Os {len(linhas)} eventos de maior energia restringida no "
                "recorte. Ordenação determinística, sem intervenção de IA."
            ),
            colunas=["ONS", "Usina", "Subsistema", "Início", "Energia (MWh)"],
            linhas=linhas,
        )

    # ============================================================== AUXILIARES
    def _fontes(
        self, de: datetime | None, ate: datetime | None, subsistema: str | None
    ) -> list[FonteDados]:
        """Rastreabilidade: quantos registros cada tabela forneceu."""
        filtros = []
        if de is not None:
            filtros.append(Event.inicio >= de)
        if ate is not None:
            filtros.append(Event.inicio < ate)
        if subsistema:
            filtros.append(Event.subsistema_codigo == subsistema)

        n_eventos = int(
            self.s.execute(
                select(func.count()).select_from(Event).where(*filtros)
                if filtros
                else select(func.count()).select_from(Event)
            ).scalar_one()
        )
        n_rec = int(
            self.s.execute(
                select(func.count()).select_from(Reconciliation)
            ).scalar_one()
        )
        n_evd = int(
            self.s.execute(
                select(func.count()).select_from(EvidenceAssociation)
            ).scalar_one()
        )
        n_calc = int(
            self.s.execute(select(func.count()).select_from(Calculation)).scalar_one()
        )

        return [
            FonteDados(
                tabela="event",
                descricao="Eventos de restrição do período de referência",
                registros=n_eventos,
            ),
            FonteDados(
                tabela="reconciliation",
                descricao="Associações evento-preço do motor determinístico",
                registros=n_rec,
            ),
            FonteDados(
                tabela="evidence_association",
                descricao="As cinco evidências obrigatórias por associação",
                registros=n_evd,
            ),
            FonteDados(
                tabela="calculation",
                descricao="Execuções de cálculo e valores de referência",
                registros=n_calc,
            ),
        ]

    def _notas(self) -> list[NotaMetodologica]:
        return [
            NotaMetodologica(
                titulo="Unidade e precisão",
                texto=(
                    "Valores monetários em BRL com duas casas decimais. Energia "
                    "em MWh. Percentuais com duas casas, calculados sobre o "
                    "total do recorte e arredondados — a soma pode diferir de "
                    "100,00% em ate 0,01 ponto percentual."
                ),
            ),
            NotaMetodologica(
                titulo="Fonte dos indicadores",
                texto=(
                    "Todos os indicadores são calculados por consulta direta ao "
                    "banco de dados. Nenhum número é produzido por modelo de "
                    "linguagem. A seção interpretativa, quando presente, é "
                    "claramente separada."
                ),
            ),
            NotaMetodologica(
                titulo="Natureza dos valores",
                texto=(
                    "Os valores de referência são estimativas produzidas pelo "
                    "motor de cálculo. Não constituem compensação oficial, "
                    "crédito reconhecido ou valor regulatório garantido. "
                    "Qualquer decisão financeira exige validação própria."
                ),
            ),
            NotaMetodologica(
                titulo="Período de referência",
                texto=(
                    "O intervalo é semiaberto: inclui o início e exclui o fim. "
                    "Eventos no instante exato do fim não entram no cômputo."
                ),
            ),
            NotaMetodologica(
                titulo="Detecção de anomalia",
                texto=(
                    f"Um desvio é marcado quando a taxa do recorte se afasta "
                    f"mais de {LIMIAR_DESVIO_PERCENTUAL:.0f}% da média "
                    "histórica, com no mínimo "
                    f"{MINIMO_PARA_ANALISE} associações no recorte. Abaixo "
                    "disso o percentual é instável e a comparação seria "
                    "enganosa."
                ),
            ),
        ]

    def _titulo(
        self,
        tipo: TipoRelatorio,
        de: datetime | None,
        ate: datetime | None,
        subsistema: str | None,
    ) -> str:
        base = {
            "EXECUTIVO": "Relatório Executivo",
            "PERIODO": "Relatório de Período",
            "SUBSISTEMA": "Relatório por Subsistema",
            "ANOMALIAS": "Relatório de Anomalias",
        }[tipo]

        if de and ate:
            janela = f"{de.strftime('%d/%m/%Y')} a {ate.strftime('%d/%m/%Y')}"
        elif de:
            janela = f"a partir de {de.strftime('%d/%m/%Y')}"
        elif ate:
            janela = f"até {ate.strftime('%d/%m/%Y')}"
        else:
            janela = "histórico completo"

        if subsistema:
            janela += f" · {ROTULO_SUBSISTEMA.get(subsistema, subsistema)}"
        return f"{base} — {janela}"

    def _assinatura(
        self,
        tipo: TipoRelatorio,
        de: datetime | None,
        ate: datetime | None,
        subsistema: str | None,
        dados: dict[str, Any],
    ) -> str:
        """SHA-256 dos parâmetros + números. Detecta geração repetida."""
        carga = {
            "v": VERSION_TEMPLATE,
            "tipo": tipo,
            "de": de.isoformat() if de else None,
            "ate": ate.isoformat() if ate else None,
            "subsistema": subsistema,
            "dados": dados,
        }
        return hashlib.sha256(
            json.dumps(carga, sort_keys=True, ensure_ascii=False, default=str).encode(
                "utf-8"
            )
        ).hexdigest()
