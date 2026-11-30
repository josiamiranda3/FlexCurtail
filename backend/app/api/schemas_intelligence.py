"""Contratos do Gemini Intelligence.

## Diferença em relação ao Analyst

O **Analyst** olha UMA associação: evento, evidências, veredito.
O **Intelligence** olha um CONJUNTO agregado: período, subsistema, distribuição
de vereditos, taxas, anomalias.

Consequência de contrato: no Analyst o status oficial é de um registro só; aqui
não existe "status oficial" — existe a **apuração determinística do período**,
que a IA interpreta mas não recalcula.

## Natureza epistêmica dos campos

O contrato separa três camadas, e a separação é o que impede a IA de virar
fonte de verdade:

1. **`agregado`** — números calculados pelo motor, em SQL. A IA recebe, não
   produz.
2. **`observacoes` / `hipoteses` / `limitacoes`** — interpretação da IA.
3. **`estado`** — metadados da operação.

Nenhum campo de `agregado` é escrito pela IA. O schema enviado ao provedor nem
inclui esses campos, então o modelo não consegue expressá-los.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "DistribuicaoVeredito",
    "AgregadoPeriodo",
    "AnomaliaDetectada",
    "ReferenciaAgregado",
    "UsoTokensIntelligence",
    "EstadoIntelligence",
    "IntelligenceIn",
    "IntelligenceOut",
    "EstadoIntelligenceValor",
]


EstadoIntelligenceValor = Literal[
    "CONCLUIDA",
    "CONFIGURACAO_AUSENTE",
    "FALHA_PROVEDOR",
    "QUOTA_EXCEDIDA",
    "RESPOSTA_INVALIDA",
    "LIMITE_EXCEDIDO",
    "CIRCUITO_ABERTO",
    "SEM_DADOS",
]


class DistribuicaoVeredito(BaseModel):
    """Contagem por veredito no escopo analisado."""

    model_config = ConfigDict(extra="forbid")

    veredito: str
    total: int
    percentual: float = Field(description="Percentual sobre o total do escopo.")


class AnomaliaDetectada(BaseModel):
    """Comportamento atípico identificado pelo MOTOR, não pela IA.

    A detecção é determinística: compara a taxa do recorte com a do período de
    referência. A IA apenas interpreta o que o motor já achou.
    """

    model_config = ConfigDict(extra="forbid")

    tipo: str
    descricao: str
    valor_observado: float
    valor_referencia: float
    desvio_percentual: float
    severidade: Literal["BAIXA", "MEDIA", "ALTA"]


class AgregadoPeriodo(BaseModel):
    """Apuração determinística do escopo. Calculada em SQL, nunca pela IA."""

    model_config = ConfigDict(extra="forbid")

    de: str
    ate: str
    subsistema: str | None = None

    eventos_no_periodo: int
    eventos_avaliados: int
    cobertura_percentual: float

    associacoes: int
    evidencias: int
    evidencias_por_associacao: float

    #: Distribuição por veredito — o núcleo da leitura.
    distribuicao: list[DistribuicaoVeredito] = Field(default_factory=list)

    #: Energia restringida somada no escopo, em MWh (string decimal).
    energia_restringida_mwh: str = "0"

    #: Anomalias que o MOTOR identificou comparando com o período de referência.
    anomalias: list[AnomaliaDetectada] = Field(default_factory=list)


class ReferenciaAgregado(BaseModel):
    """Rastreabilidade: de onde vieram os números."""

    model_config = ConfigDict(extra="forbid")

    escopo: str
    tabelas_consultadas: list[str] = Field(default_factory=list)
    consultado_em: str
    total_eventos_base: int
    filtro_sql: str = Field(
        default="",
        description="Predicado aplicado, para reprodução da consulta.",
    )


class UsoTokensIntelligence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entrada: int = 0
    saida: int = 0
    total: int = 0
    modelo: str = ""
    latencia_ms: int = 0
    cache_hit: bool = False


class EstadoIntelligence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estado: EstadoIntelligenceValor
    detalhe: str = ""
    versao_prompt: str = "intelligence-v1"
    gerado_em: str
    duracao_ms: int = 0


class IntelligenceIn(BaseModel):
    """Parâmetros de entrada.

    O período é opcional: sem ele, o motor usa o histórico completo disponível
    — o mesmo comportamento do endpoint de overview, que evita mostrar zero
    quando o dado é de outro mês.
    """

    model_config = ConfigDict(extra="forbid")

    de: str | None = Field(default=None, description="ISO 8601, inclusive.")
    ate: str | None = Field(default=None, description="ISO 8601, exclusive.")
    subsistema: Literal["N", "NE", "S", "SE"] | None = None
    forcar: bool = False


class IntelligenceOut(BaseModel):
    """Resposta do Gemini Intelligence."""

    model_config = ConfigDict(extra="forbid")

    # ---- Determinístico (do motor, nunca da IA) ----
    agregado: AgregadoPeriodo
    referencia: ReferenciaAgregado

    # ---- Interpretativo (da IA) ----
    sintese: str = ""
    padroes: list[str] = Field(default_factory=list)
    tendencias: list[str] = Field(default_factory=list)
    anomalias_interpretadas: list[str] = Field(default_factory=list)
    hipoteses: list[str] = Field(default_factory=list)
    limitacoes: list[str] = Field(default_factory=list)
    recomendacoes: list[str] = Field(default_factory=list)

    # ---- Metadados ----
    estado: EstadoIntelligence
    uso: UsoTokensIntelligence = Field(default_factory=UsoTokensIntelligence)
