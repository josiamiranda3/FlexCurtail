"""Modelos de dominio do FlexCurtail.

Evolucao da fundacao original (`models.py`), preservando as seis entidades centrais
e corrigindo o invariante de preco (ver especificacao secao 18.2, correcao C1).

Correcoes aplicadas sobre a fundacao:
  C1  `ObservacaoPreco` aceita preco negativo; rejeita apenas nao-finito.
  C3  `ExecucaoCalculo` ganha invariantes de status x valor.
  C6  `RegistroEvento` expoe `duracao_horas` explicita.
  C12 `AssociacaoEventoPreco` ganha veredito, confianca e evidencias.
  C13 `PremissaCenario` ganha snapshot imutavel.

Todos os modelos sao `frozen=True` para garantir imutabilidade e uso seguro como
valor de dominio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from .enums import (
    AssociationVerdict,
    CalculationStatus,
    Confidence,
    CurrencyUnit,
    DataOrigin,
    EnergyUnit,
    EvidenceResult,
    EvidenceType,
    IngestionMode,
    IngestionState,
    PriceKind,
    PriceUnit,
    RestrictionReason,
    Role,
    SubsistemaCodigo,
    ValidationSeverity,
)
from .immutability import congelar
from .temporal import duracao_horas as _duracao_horas
from .temporal import exigir_aware as _exigir_aware

__all__ = [
    "FonteBase",
    "IntervaloTemporal",
    "RegistroEvento",
    "ObservacaoPreco",
    "EvidenciaAssociacao",
    "AssociacaoEventoPreco",
    "PremissaCenario",
    "ExecucaoCalculo",
    "ArtefatoBruto",
    "VersaoFonte",
    "DiagnosticoValidacao",
    "EventoAuditoria",
    "Usuario",
]


DECIMAL_ZERO = Decimal("0")

#: Tolerancia da divergencia entre GNRA da fonte e GNRA reconstruida, em MWh.
#: Acima disto o registro gera `DiagnosticoValidacao` de codigo `GNR_DIVERGENTE`.
GNR_TOLERANCIA_MWH = Decimal("0.01")


def _require_aware(value: datetime, field_name: str) -> datetime:
    """Exige datetime com fuso. Datas ingenuas sao erro de dominio."""
    return _exigir_aware(value, field_name)


def _horas_entre(inicio: datetime, fim: datetime) -> Decimal:
    """Duracao em horas como Decimal, derivada do intervalo real.

    Regra normativa (D06): a duracao nunca e presumida. O fator 0.5 de um intervalo
    semi-horario e consequencia desta funcao, nao uma constante do dominio.

    Implementacao em `temporal.duracao_horas`: sem `total_seconds()` e sem float.
    """
    return _duracao_horas(inicio, fim)


@dataclass(frozen=True)
class IntervaloTemporal:
    """Intervalo fechado a esquerda e aberto a direita: [inicio, fim)."""

    inicio: datetime
    fim: datetime

    def __post_init__(self) -> None:
        _require_aware(self.inicio, "inicio")
        _require_aware(self.fim, "fim")
        if self.fim <= self.inicio:
            raise ValueError("fim deve ser posterior ao inicio")

    @property
    def duracao(self) -> timedelta:
        return self.fim - self.inicio

    @property
    def duracao_horas(self) -> Decimal:
        return _horas_entre(self.inicio, self.fim)


@dataclass(frozen=True)
class FonteBase:
    """Fonte de dados declarada. Preservada da fundacao, com campos de estado."""

    fonte_id: str
    nome: str
    url: str
    versao: str
    data_coleta: datetime
    origem: DataOrigin
    tipo: str = "FILE"
    disponivel: bool = True
    ultima_coleta_em: datetime | None = None

    def __post_init__(self) -> None:
        if not self.fonte_id.strip():
            raise ValueError("fonte_id obrigatorio")
        _require_aware(self.data_coleta, "data_coleta")


@dataclass(frozen=True)
class RegistroEvento:
    """Registro de restricao de geracao (constrained-off).

    Preserva o original (`potencia_*_mwmed`) e o normalizado (`energia_restringida_mwh`).

    A GNRA autoritativa da ONS (`gnra_fonte_mwh`) nunca e substituida pela
    reconstrucao (`gnra_calculada_mwh`): ambas coexistem e a divergencia e auditavel.
    """

    evento_id: str
    fonte_id: str
    identificador_ativo: str
    inicio: datetime
    fim: datetime
    energia_restringida: Decimal | None
    unidade_energia: EnergyUnit
    motivo: str | None
    origem: DataOrigin

    # --- campos normativos acrescentados (especificacao 19.2) ---
    subsistema_codigo: SubsistemaCodigo | None = None
    subsistema_nome: str | None = None
    ons_id: str | None = None
    ceg: str | None = None
    usina_nome: str | None = None
    potencia_geracao_mwmed: Decimal | None = None
    potencia_referencia_mwmed: Decimal | None = None
    potencia_limitada_mwmed: Decimal | None = None
    gnra_fonte_mwh: Decimal | None = None
    gnra_calculada_mwh: Decimal | None = None
    razao_restricao: RestrictionReason = RestrictionReason.UNKNOWN
    versao_registro: int = 1
    hash_artefato: str | None = None
    ingestion_id: str | None = None

    def __post_init__(self) -> None:
        _require_aware(self.inicio, "inicio")
        _require_aware(self.fim, "fim")
        if self.fim <= self.inicio:
            raise ValueError("fim deve ser posterior ao inicio")

        if self.energia_restringida is not None:
            if not self.energia_restringida.is_finite():
                raise ValueError("energia_restringida deve ser finita")
            if self.energia_restringida < 0:
                raise ValueError("energia_restringida nao pode ser negativa")

        for nome in ("gnra_fonte_mwh", "gnra_calculada_mwh"):
            valor = getattr(self, nome)
            if valor is not None:
                if not valor.is_finite():
                    raise ValueError(f"{nome} deve ser finito")
                if valor < 0:
                    raise ValueError(f"{nome} nao pode ser negativo")

        # A divergencia NAO e um atributo dinamico: e derivada dos dois valores,
        # ambos preservados. Nenhum dos dois e descartado nem promovido.
        if self.versao_registro < 1:
            raise ValueError("versao_registro deve ser >= 1")

    @property
    def duracao_horas(self) -> Decimal:
        return _horas_entre(self.inicio, self.fim)

    @property
    def gnra_divergente(self) -> bool:
        """True quando a GNRA da fonte difere da reconstruida em mais de 0.01 MWh.

        Derivado, nunca armazenado. `gnra_fonte_mwh` continua sendo o valor
        autoritativo; `gnra_calculada_mwh` e diagnostico. A camada de validacao
        converte este sinal em `DiagnosticoValidacao` de codigo `GNR_DIVERGENTE`.
        """
        if self.gnra_fonte_mwh is None or self.gnra_calculada_mwh is None:
            return False
        return abs(self.gnra_fonte_mwh - self.gnra_calculada_mwh) > GNR_TOLERANCIA_MWH

    @property
    def divergencia_gnra_mwh(self) -> Decimal | None:
        """Magnitude da divergencia, ou None quando um dos lados falta."""
        if self.gnra_fonte_mwh is None or self.gnra_calculada_mwh is None:
            return None
        return self.gnra_fonte_mwh - self.gnra_calculada_mwh

    @property
    def intervalo(self) -> IntervaloTemporal:
        return IntervaloTemporal(self.inicio, self.fim)


@dataclass(frozen=True)
class ObservacaoPreco:
    """Observacao de preco de referencia.

    CORRECAO C1: preco negativo e aceito.

    Verificado contra dados reais: 271 de 69.696 intervalos de CMO em 2025 sao
    negativos, com minimo de -39,24 R$/MWh. CMO negativo ocorre em situacoes de
    excesso de geracao ou restricao de transmissao e e um valor valido.
    """

    observacao_id: str
    fonte_id: str
    submercado: str
    inicio: datetime
    fim: datetime
    preco: Decimal | None
    unidade_preco: PriceUnit
    origem: DataOrigin

    # --- campos normativos acrescentados ---
    tipo_preco: PriceKind = PriceKind.CMO
    subsistema_codigo: SubsistemaCodigo | None = None
    valor_bruto: str | None = None
    versao_registro: int = 1
    hash_artefato: str | None = None
    ingestion_id: str | None = None

    def __post_init__(self) -> None:
        _require_aware(self.inicio, "inicio")
        _require_aware(self.fim, "fim")
        if self.fim <= self.inicio:
            raise ValueError("fim deve ser posterior ao inicio")

        if self.preco is not None and not self.preco.is_finite():
            # NaN e Infinity corrompem qualquer agregacao. Negativo NAO e erro.
            raise ValueError("preco deve ser finito")

        if self.versao_registro < 1:
            raise ValueError("versao_registro deve ser >= 1")

    @property
    def duracao_horas(self) -> Decimal:
        return _horas_entre(self.inicio, self.fim)


@dataclass(frozen=True)
class EvidenciaAssociacao:
    """Evidencia individualizada e persistivel de uma associacao.

    Cada evidencia corresponde a uma das cinco regras R1..R5.
    """

    tipo: EvidenceType
    resultado: EvidenceResult
    obrigatoria: bool
    mensagem: str
    campo_evento: str | None = None
    valor_evento: str | None = None
    campo_preco: str | None = None
    valor_preco: str | None = None
    ordem: int = 0

    def __post_init__(self) -> None:
        if not self.mensagem.strip():
            raise ValueError("mensagem da evidencia obrigatoria")
        if not isinstance(self.tipo, EvidenceType):
            raise ValueError("tipo de evidencia invalido")
        if not isinstance(self.resultado, EvidenceResult):
            raise ValueError("resultado de evidencia invalido")

    @property
    def bloqueia_associacao(self) -> bool:
        """Evidencia obrigatoria com FAIL impede o veredito ASSOCIATED."""
        return self.obrigatoria and self.resultado is EvidenceResult.FAIL


@dataclass(frozen=True)
class AssociacaoEventoPreco:
    """Associacao evento x preco com veredito e evidencias.

    CORRECAO C12: a fundacao guardava apenas `regra: str`, o que nao sustentava a
    exigencia de explicar por que uma associacao foi aceita ou rejeitada.
    """

    associacao_id: str
    evento_id: str
    observacao_id: str | None
    regra: str
    origem: DataOrigin
    veredito: AssociationVerdict = AssociationVerdict.INSUFFICIENT_INFORMATION
    confianca: Confidence = Confidence.LOW
    regra_versao: str = "2026.1"
    justificativa: str = ""
    evidencias: tuple[EvidenciaAssociacao, ...] = field(default_factory=tuple)
    execution_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.veredito, AssociationVerdict):
            raise ValueError("veredito invalido")
        if not isinstance(self.confianca, Confidence):
            raise ValueError("confianca invalida")

        # `observacao_id` vazio nunca e aceito: ou ha observacao, ou e None.
        if self.observacao_id is not None and not self.observacao_id.strip():
            raise ValueError(
                "observacao_id deve ser None ou um identificador nao vazio"
            )

        # Invariante central: ASSOCIATED exige exatamente as CINCO evidencias
        # normativas, cada uma uma unica vez, e todas em PASS.
        if self.veredito is AssociationVerdict.ASSOCIATED:
            self._validar_evidencias_obrigatorias()

        # ASSOCIATED exige uma observacao de preco concreta.
        if self.veredito is AssociationVerdict.ASSOCIATED and self.observacao_id is None:
            raise ValueError("ASSOCIATED exige observacao de preco")

        # Os demais vereditos PODEM nao ter observacao (NO_MATCH nao tem por
        # definicao; INSUFFICIENT_INFORMATION pode ter candidato sem dado
        # suficiente; SYNTHETIC nunca associa). Nao se exige ausencia: um candidato
        # incompativel ou insuficiente ainda e uma referencia rastreavel.

    def _validar_evidencias_obrigatorias(self) -> None:
        """Exige o conjunto completo, nao ambiguo e OBRIGATORIO das cinco evidencias.

        Regras, todas verificadas aqui no dominio (nao apenas no servico):
          - as cinco devem existir;
          - cada tipo aparece no maximo uma vez;
          - todas devem estar marcadas `obrigatoria=True`;
          - todas devem estar em PASS.

        O flag `obrigatoria` NAO pode ser usado para afrouxar o veredito: uma
        evidencia apresentada como opcional nao satisfaz `ASSOCIATED`. Se o emissor
        nao a considera obrigatoria, entao a associacao nao esta integralmente
        fundamentada.
        """
        if not self.evidencias:
            raise ValueError(
                "ASSOCIATED exige as cinco evidencias obrigatorias; nenhuma foi "
                "registrada"
            )

        # Duplicidade de tipo: torna o veredito ambiguo.
        vistos: dict[EvidenceType, int] = {}
        for evidencia in self.evidencias:
            vistos[evidencia.tipo] = vistos.get(evidencia.tipo, 0) + 1
        duplicadas = sorted(
            tipo.value for tipo, quantidade in vistos.items() if quantidade > 1
        )
        if duplicadas:
            raise ValueError(
                "ASSOCIATED nao admite evidencias duplicadas; tipos repetidos: "
                + ", ".join(duplicadas)
            )

        # Presenca das cinco.
        ausentes = sorted(
            tipo.value for tipo in EvidenceType if tipo not in vistos
        )
        if ausentes:
            raise ValueError(
                "ASSOCIATED exige as cinco evidencias obrigatorias; ausentes: "
                + ", ".join(ausentes)
            )

        # Todas em PASS. Verificado ANTES do flag `obrigatoria` porque uma
        # evidencia que falhou e o problema substantivo; a declaracao de
        # opcionalidade e secundaria. A mensagem nomeia as divergentes.
        nao_pass = sorted(
            f"{e.tipo.value}={e.resultado.value}"
            for e in self.evidencias
            if e.resultado is not EvidenceResult.PASS
        )
        if nao_pass:
            raise ValueError(
                "ASSOCIATED exige todas as evidencias em PASS; divergentes: "
                + ", ".join(nao_pass)
            )

        # Todas devem ser declaradas obrigatorias.
        nao_obrigatorias = sorted(
            e.tipo.value for e in self.evidencias if not e.obrigatoria
        )
        if nao_obrigatorias:
            raise ValueError(
                "ASSOCIATED exige as cinco evidencias marcadas obrigatoria=True; "
                "declaradas opcionais: " + ", ".join(nao_obrigatorias)
            )

    @property
    def evidencias_bloqueantes(self) -> tuple[EvidenciaAssociacao, ...]:
        return tuple(e for e in self.evidencias if e.bloqueia_associacao)


@dataclass(frozen=True)
class PremissaCenario:
    """Cenario parametrico com snapshot imutavel.

    CORRECAO C13: o percentual e premissa explicita do usuario. O snapshot garante
    que o cenario continue reproduzivel mesmo se a fonte for republicada.
    """

    premissa_id: str
    nome: str
    percentual_alocado: Decimal
    origem: DataOrigin

    # --- snapshot imutavel (gravado na criacao, nunca atualizado) ---
    associacao_id: str | None = None
    snapshot_energia_mwh: Decimal | None = None
    snapshot_preco_brl_mwh: Decimal | None = None
    snapshot_valor_referencia: Decimal | None = None
    snapshot_evento_versao: int | None = None
    snapshot_preco_versao: int | None = None
    snapshot_em: datetime | None = None
    descricao: str = ""
    criado_por: str | None = None
    versao: int = 1

    def __post_init__(self) -> None:
        if not self.percentual_alocado.is_finite():
            raise ValueError("percentual_alocado deve ser finito")
        if not (DECIMAL_ZERO <= self.percentual_alocado <= Decimal("100")):
            raise ValueError("percentual_alocado deve estar entre 0 e 100")
        if self.versao < 1:
            raise ValueError("versao deve ser >= 1")
        if self.snapshot_em is not None:
            _require_aware(self.snapshot_em, "snapshot_em")

    @property
    def percentual_e_premissa(self) -> bool:
        """Sempre True: documenta que o percentual nunca e inferido."""
        return True


@dataclass(frozen=True)
class ExecucaoCalculo:
    """Execucao do motor deterministico, com memoria de calculo."""

    execucao_id: str
    evento_id: str
    associacao_id: str | None
    premissa_id: str | None
    status: CalculationStatus
    valor_referencia: Decimal | None
    valor_alocado: Decimal | None
    unidade_resultado: CurrencyUnit
    origem: DataOrigin
    entradas: dict[str, object]
    versao_regras: str
    criado_em: datetime
    limitacoes: tuple[str, ...] = field(default_factory=tuple)
    hash_memoria: str | None = None

    def __post_init__(self) -> None:
        _require_aware(self.criado_em, "criado_em")
        if not self.versao_regras.strip():
            raise ValueError("versao_regras obrigatoria")

        # `entradas` sustenta a memoria: congela para que o hash seja verificavel.
        object.__setattr__(self, "entradas", congelar(self.entradas))

        # CORRECAO C3: invariantes de status x valor.
        if self.status is CalculationStatus.CALCULATED and self.valor_referencia is None:
            raise ValueError("CALCULATED exige valor_referencia")
        if (
            self.status is CalculationStatus.INSUFFICIENT_DATA
            and self.valor_referencia is not None
        ):
            raise ValueError("INSUFFICIENT_DATA nao pode ter valor_referencia")

        for nome in ("valor_referencia", "valor_alocado"):
            valor = getattr(self, nome)
            if valor is not None and not valor.is_finite():
                raise ValueError(f"{nome} deve ser finito")


@dataclass(frozen=True)
class ArtefatoBruto:
    """Artefato original preservado. Imutavel por definicao."""

    artefato_id: str
    ingestion_id: str
    nome_arquivo: str
    url_origem: str
    tamanho_bytes: int
    hash_sha256: str
    coletado_em: datetime
    storage_key: str
    content_type: str = "application/octet-stream"
    etag: str | None = None
    last_modified_origem: datetime | None = None

    def __post_init__(self) -> None:
        _require_aware(self.coletado_em, "coletado_em")
        if len(self.hash_sha256) != 64:
            raise ValueError("hash_sha256 deve ter 64 caracteres hexadecimais")
        try:
            int(self.hash_sha256, 16)
        except ValueError as exc:
            raise ValueError("hash_sha256 deve ser hexadecimal") from exc
        if self.tamanho_bytes < 0:
            raise ValueError("tamanho_bytes nao pode ser negativo")


@dataclass(frozen=True)
class VersaoFonte:
    """Versao de esquema detectada para uma fonte.

    Permite detectar mudanca de schema na origem (ex.: ONS muda um campo de tipo).
    """

    versao_id: str
    fonte_id: str
    versao: str
    schema_hash: str
    campos: tuple[str, ...] = field(default_factory=tuple)
    criado_em: datetime | None = None

    def __post_init__(self) -> None:
        if not self.versao.strip():
            raise ValueError("versao obrigatoria")
        if self.criado_em is not None:
            _require_aware(self.criado_em, "criado_em")


@dataclass(frozen=True)
class DiagnosticoValidacao:
    """Diagnostico de validacao de uma ingestao.

    Todo registro rejeitado tem motivo rastreavel.
    """

    diagnostico_id: str
    ingestion_id: str
    entidade: str
    codigo: str
    severidade: ValidationSeverity
    mensagem: str
    linha: int | None = None
    campo: str | None = None
    valor_bruto: str | None = None

    def __post_init__(self) -> None:
        if not self.codigo.strip():
            raise ValueError("codigo obrigatorio")
        if not isinstance(self.severidade, ValidationSeverity):
            raise ValueError("severidade invalida")
        if self.linha is not None and self.linha < 1:
            raise ValueError("linha deve ser >= 1")


@dataclass(frozen=True)
class Usuario:
    """Usuario da plataforma. RBAC por papel unico."""

    usuario_id: str
    email: str
    nome: str
    senha_hash: str
    papel: Role
    ativo: bool = True
    criado_em: datetime | None = None
    ultimo_login_em: datetime | None = None

    def __post_init__(self) -> None:
        if "@" not in self.email:
            raise ValueError("email invalido")
        if not isinstance(self.papel, Role):
            raise ValueError("papel invalido")
        if not self.senha_hash.strip():
            raise ValueError("senha_hash obrigatorio")


@dataclass(frozen=True)
class EventoAuditoria:
    """Trilha de auditoria append-only com hash encadeado.

    `sequencia` é a ordem **persistente** de registro, atribuída pelo banco. Ordenar
    por `ocorrido_em` seria ambíguo (dois eventos no mesmo microssegundo) e ordenar
    por `id` seria arbitrário. A sequência é autenticada pelo hash, portanto
    renumerar é adulteração detectável.
    """

    evento_id: str
    ocorrido_em: datetime
    acao: str
    entidade_tipo: str
    entidade_id: str
    hash_anterior: str | None
    hash_atual: str
    sequencia: int = 0
    usuario_id: str | None = None
    antes: dict[str, object] | None = None
    depois: dict[str, object] | None = None
    execution_id: str | None = None
    ip: str | None = None
    user_agent: str | None = None

    def __post_init__(self) -> None:
        _require_aware(self.ocorrido_em, "ocorrido_em")
        if not self.acao.strip():
            raise ValueError("acao obrigatoria")
        if len(self.hash_atual) != 64:
            raise ValueError("hash_atual deve ter 64 caracteres hexadecimais")
        if self.hash_anterior is not None and len(self.hash_anterior) != 64:
            raise ValueError("hash_anterior deve ter 64 caracteres hexadecimais")
        if self.sequencia < 0:
            raise ValueError("sequencia nao pode ser negativa")

        # O conteudo autenticado pela hash chain nao pode mudar apos a criacao.
        if self.antes is not None:
            object.__setattr__(self, "antes", congelar(self.antes))
        if self.depois is not None:
            object.__setattr__(self, "depois", congelar(self.depois))


@dataclass(frozen=True)
class RegistroIngestao:
    """Execucao de ingestao de um conjunto de dados."""

    ingestion_id: str
    fonte_id: str
    dataset: str
    estado: IngestionState
    modo: IngestionMode
    iniciado_em: datetime
    periodo_inicio: datetime | None = None
    periodo_fim: datetime | None = None
    concluido_em: datetime | None = None
    registros_lidos: int = 0
    registros_validos: int = 0
    registros_rejeitados: int = 0
    registros_duplicados: int = 0
    artefato_id: str | None = None
    execution_id: str | None = None
    mensagem: str | None = None
    duracao_ms: int | None = None

    def __post_init__(self) -> None:
        _require_aware(self.iniciado_em, "iniciado_em")
        for nome in (
            "registros_lidos",
            "registros_validos",
            "registros_rejeitados",
            "registros_duplicados",
        ):
            if getattr(self, nome) < 0:
                raise ValueError(f"{nome} nao pode ser negativo")
