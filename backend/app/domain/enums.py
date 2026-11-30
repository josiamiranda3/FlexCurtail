"""Enums de dominio do FlexCurtail.

Preserva os cinco enums originais da fundacao (`DataOrigin`, `CalculationStatus`,
`EnergyUnit`, `PriceUnit`, `CurrencyUnit`) sem alteracao de valores, e acrescenta os
enums normativos exigidos pela especificacao (secoes 18.2 e 19.2):

- `AssociationVerdict` — os cinco estados de associacao.
- `Confidence` — nivel de confianca derivado das evidencias.
- `EvidenceType` / `EvidenceResult` — evidencias individualizadas e persistiveis.
- `PriceKind` — distincao explicita entre CMO e PLD.
- `RestrictionReason` — razoes de restricao publicadas pela ONS.
- `ExecutionType` / `ExecutionState` — execucoes.
- `ValidationSeverity` — severidade de diagnosticos.
- `Role` — RBAC.
- `IngestionMode` / `IngestionState` — ingestao.

Regra: CMO nunca e tratado como PLD. A distincao vive no enum `PriceKind`.
"""

from __future__ import annotations

from enum import Enum

__all__ = [
    "DataOrigin",
    "CalculationStatus",
    "EnergyUnit",
    "PriceUnit",
    "CurrencyUnit",
    "AssociationVerdict",
    "Confidence",
    "EvidenceType",
    "EvidenceResult",
    "PriceKind",
    "RestrictionReason",
    "ExecutionType",
    "ExecutionState",
    "ValidationSeverity",
    "Role",
    "IngestionMode",
    "IngestionState",
    "SubsistemaCodigo",
]


class DataOrigin(str, Enum):
    """Origem do dado. Isolamento real/sintetico e obrigatorio."""

    REAL = "REAL"
    SYNTHETIC = "SYNTHETIC"


class CalculationStatus(str, Enum):
    """Status de um calculo. Preservado da fundacao original."""

    OBSERVED = "OBSERVED"
    NORMALIZED = "NORMALIZED"
    CALCULATED = "CALCULATED"
    HYPOTHETICAL = "HYPOTHETICAL"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    EXTERNAL_VALIDATION_REQUIRED = "EXTERNAL_VALIDATION_REQUIRED"


class EnergyUnit(str, Enum):
    MWH = "MWh"


class PriceUnit(str, Enum):
    BRL_PER_MWH = "BRL/MWh"


class CurrencyUnit(str, Enum):
    BRL = "BRL"


class AssociationVerdict(str, Enum):
    """Veredito de reconciliacao evento x preco.

    Fechado em cinco valores, conforme especificacao secao 18.2.
    """

    ASSOCIATED = "ASSOCIATED"
    NO_MATCH = "NO_MATCH"
    INCOMPATIBLE = "INCOMPATIBLE"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"
    SYNTHETIC = "SYNTHETIC"


class Confidence(str, Enum):
    """Confianca derivada das evidencias.

    HIGH   — todas as evidencias obrigatorias PASS, sem WARN.
    MEDIUM — todas PASS, mas ao menos uma WARN.
    LOW    — alguma evidencia opcional FAIL.
    """

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class EvidenceType(str, Enum):
    """As cinco evidencias normativas (R1..R5)."""

    IDENTIFIER = "IDENTIFIER"
    PERIOD = "PERIOD"
    UNIT = "UNIT"
    SEMANTICS = "SEMANTICS"
    DATA = "DATA"


class EvidenceResult(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"


class PriceKind(str, Enum):
    """Natureza do preco de referencia.

    CMO e PLD sao grandezas distintas, de fontes distintas, com semantica distinta.
    O motor de reconciliacao so aceita o tipo declarado como esperado.
    """

    CMO = "CMO"
    PLD = "PLD"
    OTHER = "OTHER"


class RestrictionReason(str, Enum):
    """Codigos de razao de restricao publicados pela ONS."""

    REL = "REL"
    CNF = "CNF"
    ENE = "ENE"
    PAR = "PAR"
    UNKNOWN = "UNKNOWN"


class ExecutionType(str, Enum):
    INGESTION = "INGESTION"
    RECONCILIATION = "RECONCILIATION"
    CALCULATION = "CALCULATION"
    EXPORT = "EXPORT"


class ExecutionState(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ValidationSeverity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


class Role(str, Enum):
    """RBAC. Conforme especificacao secao 22.2."""

    VIEWER = "VIEWER"
    ANALYST = "ANALYST"
    AUDITOR = "AUDITOR"
    ADMIN = "ADMIN"


class IngestionMode(str, Enum):
    IDEMPOTENT = "IDEMPOTENT"
    REPROCESS = "REPROCESS"
    FORCE = "FORCE"


class IngestionState(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"
    DUPLICATE = "DUPLICATE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class SubsistemaCodigo(str, Enum):
    """Codigos oficiais de subsistema usados pela ONS.

    Esta e a chave de associacao. Nomes de subsistema variam entre conjuntos
    (ex.: 'Sudeste/Centro-Oeste' no constrained-off e 'SUDESTE' no CMO) e por isso
    nunca podem ser usados como chave.
    """

    N = "N"
    NE = "NE"
    S = "S"
    SE = "SE"
