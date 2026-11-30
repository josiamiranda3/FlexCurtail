"""Contratos dos Relatórios Inteligentes.

## Estrutura em três camadas

Um relatório combina três naturezas de informação, e a separação é o que impede
a IA de virar fonte de verdade:

1. **`indicadores`** — números do motor determinístico, em SQL. A IA recebe,
   nunca produz.
2. **`interpretacao`** — texto da IA. Opcional: sem chave, o relatório ainda é
   gerado, com esta seção marcada como ausente.
3. **`metadados`** — período, geração, versão, rastreabilidade.

## Por que a interpretação é anulável

Um relatório sem IA é **útil**, não incompleto. O usuário precisa dos números,
do período e da rastreabilidade — a prosa é complemento. Deixar
`interpretacao: None` explícito é mais honesto que preencher com texto vazio.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "TipoRelatorio",
    "FormatoExportacao",
    "RelatorioIn",
    "IndicadorKpi",
    "LinhaTabela",
    "SerieGrafico",
    "SecaoRelatorio",
    "NotaMetodologica",
    "FonteDados",
    "InterpretacaoIA",
    "RelatorioOut",
    "RelatorioResumo",
    "ListaRelatoriosOut",
    "EstadoRelatorioValor",
]


TipoRelatorio = Literal["EXECUTIVO", "PERIODO", "SUBSISTEMA", "ANOMALIAS"]
FormatoExportacao = Literal["json", "pdf"]

EstadoRelatorioValor = Literal[
    "CONCLUIDO",
    "CONCLUIDO_SEM_IA",
    "SEM_DADOS",
    "FALHA_IA",
]


class RelatorioIn(BaseModel):
    """Parâmetros de geração."""

    model_config = ConfigDict(extra="forbid")

    tipo: TipoRelatorio = "EXECUTIVO"
    de: str | None = Field(default=None, description="ISO 8601, inclusive.")
    ate: str | None = Field(default=None, description="ISO 8601, exclusive.")
    subsistema: Literal["N", "NE", "S", "SE"] | None = None
    #: Inclui a seção interpretativa da IA. Sem chave configurada, é ignorado.
    incluir_ia: bool = True


class IndicadorKpi(BaseModel):
    """Indicador destacado. Sempre determinístico."""

    model_config = ConfigDict(extra="forbid")

    chave: str
    rotulo: str
    valor: str = Field(description="Valor formatado para exibição.")
    unidade: str = ""
    #: Origem verificável do número.
    fonte: str
    #: Contexto: variação, participação, etc. Opcional.
    detalhe: str = ""


class LinhaTabela(BaseModel):
    """Linha de tabela do relatório."""

    model_config = ConfigDict(extra="forbid")

    celulas: list[str]
    #: Realce visual (ex.: veredito crítico).
    destaque: bool = False


class SerieGrafico(BaseModel):
    """Série para gráfico. Valores já calculados pelo motor."""

    model_config = ConfigDict(extra="forbid")

    rotulo: str
    valores: list[float]
    #: Rótulos do eixo X, quando aplicável.
    categorias: list[str] = Field(default_factory=list)


class SecaoRelatorio(BaseModel):
    """Uma seção do relatório."""

    model_config = ConfigDict(extra="forbid")

    id: str
    titulo: str
    #: Parágrafo introdutório. Nunca contém número que não esteja nos indicadores.
    texto: str = ""
    kpis: list[IndicadorKpi] = Field(default_factory=list)
    colunas: list[str] = Field(default_factory=list)
    linhas: list[LinhaTabela] = Field(default_factory=list)
    series: list[SerieGrafico] = Field(default_factory=list)
    #: A seção é interpretativa (IA) ou determinística (motor)?
    natureza: Literal["DETERMINISTICA", "INTERPRETATIVA"] = "DETERMINISTICA"


class NotaMetodologica(BaseModel):
    """Nota sobre como um número foi obtido."""

    model_config = ConfigDict(extra="forbid")

    titulo: str
    texto: str


class FonteDados(BaseModel):
    """Rastreabilidade: tabela consultada e o que dela veio."""

    model_config = ConfigDict(extra="forbid")

    tabela: str
    descricao: str
    registros: int


class InterpretacaoIA(BaseModel):
    """Seção interpretativa produzida pelo Gemini."""

    model_config = ConfigDict(extra="forbid")

    sintese: str = ""
    padroes: list[str] = Field(default_factory=list)
    tendencias: list[str] = Field(default_factory=list)
    hipoteses: list[str] = Field(default_factory=list)
    limitacoes: list[str] = Field(default_factory=list)
    recomendacoes: list[str] = Field(default_factory=list)
    modelo: str = ""
    versao_prompt: str = ""
    tokens_entrada: int = 0
    tokens_saida: int = 0
    #: O provedor respondeu e o JSON foi validado?
    gerada: bool = True
    #: Motivo quando não foi gerada.
    motivo_ausencia: str = ""


class RelatorioOut(BaseModel):
    """Relatório completo."""

    model_config = ConfigDict(extra="forbid")

    id: str
    tipo: TipoRelatorio
    titulo: str
    subtitulo: str = ""

    # ---- Período e geração ----
    periodo_de: str
    periodo_ate: str
    subsistema: str | None = None
    gerado_em: str
    gerado_por: str
    versao_template: str = "report-v1"

    # ---- Conteúdo determinístico ----
    secoes: list[SecaoRelatorio] = Field(default_factory=list)
    notas: list[NotaMetodologica] = Field(default_factory=list)
    fontes: list[FonteDados] = Field(default_factory=list)
    limitacoes_dados: list[str] = Field(default_factory=list)

    # ---- Conteúdo interpretativo (anulável) ----
    interpretacao: InterpretacaoIA | None = None

    # ---- Estado ----
    estado: EstadoRelatorio
    assinatura: str = ""


class EstadoRelatorio(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estado: EstadoRelatorioValor
    detalhe: str = ""
    duracao_ms: int = 0
    #: A interpretação por IA está presente?
    com_ia: bool = False


class RelatorioResumo(BaseModel):
    """Item de listagem — sem o conteúdo completo."""

    model_config = ConfigDict(extra="forbid")

    id: str
    tipo: TipoRelatorio
    titulo: str
    periodo_de: str
    periodo_ate: str
    subsistema: str | None
    gerado_em: str
    estado: str
    com_ia: bool


class ListaRelatoriosOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RelatorioResumo]
    page: int
    pageSize: int
    total: int
    totalPages: int
    hasNext: bool
