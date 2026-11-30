"""Contratos do Gemini Analyst.

## Por que aqui, e não em `domain`

O domínio do FlexCurtail é **puro por design** — há um teste de arquitetura que
proíbe `pydantic`, `fastapi` e `sqlalchemy` em `app/domain/`. Esses contratos
existem para a fronteira HTTP e para a chamada ao provedor, portanto pertencem
à camada de API.

Isso não é detalhe burocrático: significa que se o Gemini for removido um dia,
nenhuma regra de domínio muda.

## Princípio central

A IA **interpreta**, não decide. Por isso a resposta é dividida em campos com
naturezas epistêmicas distintas:

- `fatos` — recuperados do banco, verificáveis. O backend os preenche, então o
  modelo não pode inventá-los sem contradição detectável.
- `interpretacao` — leitura da IA sobre os dados.
- `hipoteses` — caminhos de investigação, explicitamente não confirmados.
- `nao_verificado` — o que a IA afirma sem base nos dados fornecidos.
- `recomendacoes` — próximos passos sugeridos.

`status_oficial` **nunca** vem do modelo: é injetado pelo backend a partir do
motor determinístico. O schema de resposta enviado ao provedor (`SCHEMA_RESPOSTA`
em `infrastructure/gemini.py`) nem inclui esse campo — o modelo não consegue
expressar uma alteração de status.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "FatoVerificado",
    "EvidenciaResumida",
    "ReferenciaDados",
    "UsoTokens",
    "EstadoAnalise",
    "AnaliseIn",
    "AnaliseGeminiOut",
    "EstadoAnaliseValor",
]


EstadoAnaliseValor = Literal[
    "CONCLUIDA",
    "CONFIGURACAO_AUSENTE",
    "FALHA_PROVEDOR",
    "QUOTA_EXCEDIDA",
    "RESPOSTA_INVALIDA",
    "LIMITE_EXCEDIDO",
    "CIRCUITO_ABERTO",
    "EVENTO_NAO_ENCONTRADO",
]


class FatoVerificado(BaseModel):
    """Informação que o BACKEND confirmou nos dados.

    Não é gerada pelo modelo. O orquestrador preenche a partir do banco antes
    de chamar a API, e o modelo recebe como contexto imutável.
    """

    model_config = ConfigDict(extra="forbid")

    campo: str
    valor: str
    fonte: str = Field(description="Tabela/campo de origem no FlexCurtail.")


class EvidenciaResumida(BaseModel):
    """Uma das cinco evidências obrigatórias, como está no banco."""

    model_config = ConfigDict(extra="forbid")

    tipo: str
    resultado: str
    obrigatoria: bool
    mensagem: str
    campo_evento: str | None = None
    valor_evento: str | None = None
    campo_preco: str | None = None
    valor_preco: str | None = None


class ReferenciaDados(BaseModel):
    """Rastreabilidade: de onde a análise tirou o que diz."""

    model_config = ConfigDict(extra="forbid")

    associacao_id: str
    evento_id: str
    observacao_id: str | None = None
    execution_id: str | None = None
    regra_versao: str
    evidencias_consultadas: int
    consultado_em: str


class UsoTokens(BaseModel):
    """Consumo da chamada. Base para relatório de custo."""

    model_config = ConfigDict(extra="forbid")

    entrada: int = 0
    saida: int = 0
    total: int = 0
    modelo: str = ""
    latencia_ms: int = 0
    cache_hit: bool = False


class EstadoAnalise(BaseModel):
    """Metadados da operação. Separado do conteúdo interpretativo."""

    model_config = ConfigDict(extra="forbid")

    estado: EstadoAnaliseValor
    detalhe: str = ""
    versao_prompt: str = "analyst-v1"
    gerado_em: str
    duracao_ms: int = 0


class AnaliseIn(BaseModel):
    """Parâmetros de entrada da análise."""

    model_config = ConfigDict(extra="forbid")

    associacao_id: str = Field(min_length=3, max_length=64)
    #: Força nova chamada, ignorando cache.
    forcar: bool = False


class AnaliseGeminiOut(BaseModel):
    """Resposta completa do Gemini Analyst.

    Os três primeiros campos são cópia do motor determinístico. O modelo nunca
    os escreve — e há teste que falha se ele tentar.
    """

    model_config = ConfigDict(extra="forbid")

    # ---- Bloco determinístico (não vem da IA) ----
    status_oficial: str
    confianca_oficial: str
    justificativa_oficial: str
    referencia: ReferenciaDados
    fatos: list[FatoVerificado] = Field(default_factory=list)
    evidencias: list[EvidenciaResumida] = Field(default_factory=list)

    # ---- Bloco interpretativo (vem da IA) ----
    resumo: str = ""
    interpretacao: str = ""
    inconsistencias: list[str] = Field(default_factory=list)
    hipoteses: list[str] = Field(default_factory=list)
    nao_verificado: list[str] = Field(default_factory=list)
    recomendacoes: list[str] = Field(default_factory=list)
    informacoes_adicionais: list[str] = Field(default_factory=list)

    # ---- Metadados ----
    estado: EstadoAnalise
    uso: UsoTokens = Field(default_factory=UsoTokens)
