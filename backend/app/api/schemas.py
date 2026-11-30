"""Schemas Pydantic da API.

Decimais são serializados como **string** para preservar precisão. Datas em ISO
8601 com offset. Nenhum `float` em campo financeiro.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

#: Decimal serializado como string decimal (nunca float).
DecimalStr = Annotated[
    Decimal, PlainSerializer(lambda v: format(v, "f"), return_type=str, when_used="json")
]

__all__ = [
    "DecimalStr",
    "EventoResumo",
    "EventoDetalhe",
    "PrecoResumo",
    "ReconciliacaoResumo",
    "EvidenciaOut",
    "CenarioIn",
    "CenarioOut",
    "CalculoOut",
    "IngestaoOut",
    "FonteOut",
    "ExecucaoOut",
    "AuditoriaOut",
    "SessaoIn",
    "UsuarioOut",
    "OverviewOut",
]


class _Base(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)


# ------------------------------------------------------------------ eventos
class EventoResumo(_Base):
    evento_id: str
    ons_id: str
    usina_nome: str | None = None
    ceg: str | None = None
    subsistema_codigo: str | None = None
    inicio: datetime
    fim: datetime
    duracao_horas: DecimalStr
    energia_restringida_mwh: DecimalStr | None = None
    motivo: str
    origem: Literal["REAL", "SYNTHETIC"]
    versao_registro: int
    hash_artefato: str | None = None


class EventoDetalhe(EventoResumo):
    subsistema_nome: str | None = None
    fonte_id: str
    potencia_geracao_mwmed: DecimalStr | None = None
    potencia_limitada_mwmed: DecimalStr | None = None
    potencia_referencia_mwmed: DecimalStr | None = None
    gnra_fonte_mwh: DecimalStr | None = None
    gnra_calculada_mwh: DecimalStr | None = None
    gnra_divergente: bool = False
    descricao_restricao: str | None = None
    agente_operador: str | None = None
    ponto_conexao_id: str | None = None
    ingestion_id: str | None = None


# ------------------------------------------------------------------- precos
class PrecoResumo(_Base):
    observacao_id: str
    subsistema_codigo: str | None = None
    tipo_preco: str
    inicio: datetime
    fim: datetime
    preco: DecimalStr | None = None
    valor_bruto: str | None = None
    unidade_preco: str
    origem: Literal["REAL", "SYNTHETIC"]
    versao_registro: int
    hash_artefato: str | None = None


# ------------------------------------------------------------ reconciliacao
class EvidenciaOut(_Base):
    tipo: str
    resultado: str
    obrigatoria: bool
    mensagem: str
    campo_evento: str | None = None
    valor_evento: str | None = None
    campo_preco: str | None = None
    valor_preco: str | None = None
    ordem: int


class ReconciliacaoResumo(_Base):
    associacao_id: str
    evento_id: str
    observacao_id: str | None = None
    veredito: str
    confianca: str
    regra: str
    regra_versao: str
    justificativa: str
    origem: str
    execution_id: str | None = None
    criado_em: datetime
    evento_inicio: datetime
    evento_fim: datetime
    subsistema: str | None = None
    usina: str | None = None
    ons_id: str
    energia_mwh: DecimalStr | None = None


class ReconciliacaoDetalhe(_Base):
    associacao: ReconciliacaoResumo
    evidencias: list[EvidenciaOut]


class ReconciliacaoRunIn(BaseModel):
    de: datetime
    ate: datetime
    subsistema: Literal["N", "NE", "S", "SE"] | None = None


class ReconciliacaoRunOut(BaseModel):
    executionId: str
    eventosAvaliados: int
    associacoesPersistidas: int
    duracaoMs: int
    porVeredito: dict[str, int]
    regraVersao: str


# ------------------------------------------------------------------ cenarios
class CenarioIn(BaseModel):
    nome: str = Field(min_length=3, max_length=80)
    associacao_id: str
    percentual: Decimal = Field(ge=0, le=100)
    descricao: str = Field(default="", max_length=500)


class CenarioOut(_Base):
    cenario_id: str
    nome: str
    descricao: str | None = None
    associacao_id: str | None = None
    percentual: DecimalStr
    snapshot_energia_mwh: DecimalStr | None = None
    snapshot_preco_brl_mwh: DecimalStr | None = None
    snapshot_valor_referencia: DecimalStr | None = None
    snapshot_em: datetime | None = None
    origem: str
    versao: int
    criado_em: datetime


# ------------------------------------------------------------------ calculos
class CalculoOut(_Base):
    calculo_id: str
    evento_id: str | None = None
    associacao_id: str | None = None
    cenario_id: str | None = None
    status: str
    valor_referencia: DecimalStr | None = None
    valor_alocado: DecimalStr | None = None
    unidade: str
    versao_regras: str
    hash_memoria: str | None = None
    criado_em: datetime


class MemoriaOut(BaseModel):
    calculo_id: str
    formula: str
    entradas: dict[str, object]
    intermediarios: dict[str, object]
    unidades: dict[str, object]
    fontes: dict[str, object]
    limitacoes: list[object]
    versao_regras: str
    hash_memoria: str


# ---------------------------------------------------------------- ingestao
class IngestaoOut(_Base):
    ingestion_id: str
    fonte_id: str
    dataset: str
    estado: str
    modo: str
    iniciado_em: datetime
    concluido_em: datetime | None = None
    registros_lidos: int
    registros_validos: int
    registros_rejeitados: int
    registros_duplicados: int
    artefato_id: str | None = None
    periodo_inicio: datetime | None = None
    periodo_fim: datetime | None = None
    mensagem: str | None = None


class IngestaoEventosIn(BaseModel):
    ano: int = Field(ge=2021, le=2100)
    mes: int = Field(ge=1, le=12)


class IngestaoPrecosIn(BaseModel):
    ano: int = Field(ge=2020, le=2100)


class DiagnosticoOut(_Base):
    diagnostico_id: str
    entidade: str
    linha: int | None = None
    campo: str | None = None
    codigo: str
    severidade: str
    mensagem: str
    valor_bruto: str | None = None


# -------------------------------------------------------------------- fontes
class FonteOut(_Base):
    fonte_id: str
    nome: str
    tipo: str
    url: str
    versao: str
    disponivel: bool
    origem: str
    ultima_coleta_em: datetime | None = None


# ----------------------------------------------------------------- execucoes
class ExecucaoOut(_Base):
    id: str
    tipo: str
    estado: str
    iniciado_em: datetime
    concluido_em: datetime | None = None
    duracao_ms: int | None = None
    correlation_id: str | None = None
    erro: str | None = None


# ----------------------------------------------------------------- auditoria
class AuditoriaOut(_Base):
    evento_id: str
    sequencia: int
    ocorrido_em: datetime
    acao: str
    entidade_tipo: str
    entidade_id: str
    usuario_id: str | None = None
    hash_anterior: str | None = None
    hash_atual: str


# ---------------------------------------------------------------- identidade
class SessaoIn(BaseModel):
    email: str
    senha: str


class UsuarioOut(_Base):
    usuario_id: str
    email: str
    nome: str
    papel: str
    ativo: bool


class SessaoOut(BaseModel):
    usuario: UsuarioOut
    expiraEm: datetime


# ------------------------------------------------------------------- overview
class OverviewOut(BaseModel):
    periodo: dict[str, str]
    eventos: dict[str, int]
    reconciliacao: dict[str, int]
    ingestao: dict[str, int]
    totais: dict[str, int]
    geradoEm: datetime


class AgregadoDiaOut(BaseModel):
    dia: datetime
    subsistema: str | None = None
    intervalos: int
    energia_mwh: DecimalStr
