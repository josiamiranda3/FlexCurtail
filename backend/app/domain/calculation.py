"""Motor de calculo deterministico do FlexCurtail.

Preserva integralmente a API e o comportamento aritmetico da fundacao original
(`calcular_valor_referencia`, `calcular_valor_alocado`, `resultado_insuficiente`)
e acrescenta as formulas normativas da especificacao (secao 18.3):

    duracao_horas      = (fim - inicio) em horas, Decimal
    energia_mwh        = sum(potencia_mwmed_i * duracao_horas_i)
    gnra_fonte_mwh     = val_geracaonaorealizadaapurada   (autoritativo)
    gnra_calculada_mwh = max(val_geracaoreferencia - val_geracao, 0)
    valor_referencia   = quantize(energia_mwh * preco_brl_mwh, 0.01, ROUND_HALF_UP)
    valor_alocado      = quantize(valor_referencia * percentual / 100, 0.01, ROUND_HALF_UP)

Regras inviolaveis:
  - Nenhum `float` em caminho financeiro ou energetico. Apenas `Decimal`.
  - A GNRA autoritativa nunca e substituida pela calculada.
  - A duracao e sempre derivada do intervalo real, nunca presumida.
  - Toda execucao carrega memoria reproduzivel e hash verificavel.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, getcontext
from typing import Any

from .enums import CalculationStatus, DataOrigin
from .immutability import congelar
from .temporal import duracao_horas as _duracao_horas_exata

__all__ = [
    "RULES_VERSION",
    "QUANTUM",
    "ResultadoCalculo",
    "LeituraPotencia",
    "calcular_duracao_horas",
    "calcular_energia_mwh",
    "calcular_gnra_mwh",
    "calcular_valor_referencia",
    "calcular_valor_alocado",
    "resultado_insuficiente",
    "hash_memoria",
]

#: Precisao de contexto. Preservada da fundacao original.
getcontext().prec = 28

#: Quantum do resultado monetario. Preservado da fundacao original.
QUANTUM = Decimal("0.01")

#: Versao das regras. Toda execucao grava esta versao.
RULES_VERSION = "2026.1"

_CEM = Decimal("100")
_ZERO = Decimal("0")

LIMITACAO_VALOR_REFERENCIA = (
    "A valoração de referência não representa prejuízo, ressarcimento ou "
    "compensação oficial."
)
LIMITACAO_CENARIO = (
    "Cenário paramétrico; não representa elegibilidade regulatória, "
    "ressarcimento ou compensação oficial."
)


def _coerce_decimal(value: object, field_name: str) -> Decimal:
    """Converte para Decimal sem passar por float.

    Aceita Decimal, int, str. Rejeita bool, float (perda de precisao) e nao-finitos.
    """
    if value is None:
        raise ValueError(f"campo obrigatorio ausente: {field_name}")
    if isinstance(value, bool):
        raise ValueError(f"valor invalido para {field_name}")
    if isinstance(value, Decimal):
        resultado = value
    elif isinstance(value, int):
        resultado = Decimal(value)
    elif isinstance(value, str):
        try:
            resultado = Decimal(value)
        except Exception as exc:  # noqa: BLE001 - normalizado para erro de dominio
            raise ValueError(f"valor invalido para {field_name}") from exc
    elif isinstance(value, float):
        # Um float ja perdeu precisao antes de chegar aqui. Falhar alto e correto.
        raise ValueError(
            f"{field_name} nao aceita float; use Decimal ou string decimal"
        )
    else:
        try:
            resultado = Decimal(str(value))
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"valor invalido para {field_name}") from exc

    if not resultado.is_finite():
        raise ValueError(f"{field_name} deve ser finito")
    return resultado


def _require_decimal(value: object, field_name: str) -> Decimal:
    """Alias de compatibilidade com a fundacao original."""
    return _coerce_decimal(value, field_name)


def calcular_duracao_horas(inicio: datetime, fim: datetime) -> Decimal:
    """Duracao em horas como Decimal, derivada do intervalo real.

    Nao presume 30 minutos: um intervalo de 15 min retorna 0.25, um de 60 min
    retorna 1. Isso mantem o motor correto se a granularidade da fonte mudar.

    Implementacao em `temporal.duracao_horas`: deriva de dias/segundos/microssegundos
    inteiros do `timedelta`, normaliza para UTC e NUNCA chama `total_seconds()`,
    portanto nao introduz float.
    """
    return _duracao_horas_exata(inicio, fim)


@dataclass(frozen=True)
class LeituraPotencia:
    """Uma leitura de potencia media (MWmed) sobre um intervalo.

    A energia do intervalo e `potencia_mwmed * duracao_horas`.
    """

    potencia_mwmed: Decimal
    inicio: datetime
    fim: datetime

    def __post_init__(self) -> None:
        if not self.potencia_mwmed.is_finite():
            raise ValueError("potencia_mwmed deve ser finita")
        if self.potencia_mwmed < 0:
            raise ValueError("potencia_mwmed nao pode ser negativa")

    @property
    def duracao_horas(self) -> Decimal:
        return calcular_duracao_horas(self.inicio, self.fim)

    @property
    def energia_mwh(self) -> Decimal:
        return self.potencia_mwmed * self.duracao_horas


def calcular_energia_mwh(leituras: Iterable[LeituraPotencia]) -> Decimal:
    """Energia total em MWh: soma das integrais retangulares por intervalo.

    Retorna `Decimal("0")` para sequencia vazia — ausencia de leituras e um
    resultado valido de soma, distinto de dado ausente (que e `None` no evento).
    """
    total = _ZERO
    for leitura in leituras:
        if not isinstance(leitura, LeituraPotencia):
            raise ValueError("cada leitura deve ser LeituraPotencia")
        total += leitura.energia_mwh
    return total


def calcular_gnra_mwh(
    potencia_referencia_mwmed: object,
    potencia_geracao_mwmed: object,
    duracao_horas: object,
) -> Decimal | None:
    """GNRA reconstruida: max(referencia - geracao, 0) convertida para MWh.

    ATENCAO: este valor e apenas diagnostico. A GNRA autoritativa e a publicada
    pela ONS (`val_geracaonaorealizadaapurada`) e nunca deve ser substituida por
    esta reconstrucao. Use para detectar divergencia, nao para relatar.

    Validacao padronizada com o restante do motor (`_coerce_decimal`):
      - aceita `Decimal`, `int` e `str`;
      - rejeita `float` (perda de precisao silenciosa);
      - rejeita `NaN` e `+-Infinity`;
      - `None` em qualquer potencia significa dado ausente -> retorna `None`;
      - duracao deve ser finita e estritamente positiva.
    """
    # Ausencia de entrada nao e erro: e resultado indeterminado.
    if potencia_referencia_mwmed is None or potencia_geracao_mwmed is None:
        return None
    if duracao_horas is None:
        raise ValueError("campo obrigatorio ausente: duracao_horas")

    referencia = _coerce_decimal(potencia_referencia_mwmed, "potencia_referencia_mwmed")
    geracao = _coerce_decimal(potencia_geracao_mwmed, "potencia_geracao_mwmed")
    duracao = _coerce_decimal(duracao_horas, "duracao_horas")

    if duracao <= _ZERO:
        raise ValueError("duracao_horas deve ser positiva")

    diferenca = referencia - geracao
    if diferenca < _ZERO:
        diferenca = _ZERO
    return diferenca * duracao


@dataclass(frozen=True)
class ResultadoCalculo:
    """Resultado do motor com memoria reproduzivel.

    Preservado da fundacao. `memoria` e o dicionario canonico que sustenta a
    rastreabilidade; `hash_memoria` permite provar que nao foi alterado.

    A memoria e congelada na construcao (`immutability.congelar`): sem isso,
    qualquer chamador poderia mutar o dicionario depois de o hash ser calculado e
    o hash deixaria de provar integridade.
    """

    valor_referencia: Decimal | None
    valor_alocado: Decimal | None
    status: CalculationStatus
    memoria: dict[str, Any] = field(default_factory=dict)
    versao_regras: str = RULES_VERSION

    def __post_init__(self) -> None:
        if self.status is CalculationStatus.CALCULATED and self.valor_referencia is None:
            raise ValueError("CALCULATED exige valor_referencia")
        if self.status is CalculationStatus.INSUFFICIENT_DATA and self.valor_referencia is not None:
            raise ValueError("INSUFFICIENT_DATA nao pode ter valor_referencia")

        object.__setattr__(self, "memoria", congelar(self.memoria))

    @property
    def hash_memoria(self) -> str:
        return hash_memoria(self.memoria)


def hash_memoria(memoria: dict[str, Any]) -> str:
    """SHA-256 do JSON canonico da memoria de calculo.

    Dois calculos com as mesmas entradas produzem o mesmo hash em qualquer
    processo, maquina ou execucao. E isso que torna o determinismo verificavel.
    """
    canonico = json.dumps(
        memoria,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def calcular_valor_referencia(
    energia_mwh: object,
    preco_brl_mwh: object,
    *,
    origem: DataOrigin,
    fonte_evento: str,
    versao_fonte_evento: str,
    fonte_preco: str,
    versao_fonte_preco: str,
    evento_id: str,
    associacao_id: str | None = None,
) -> ResultadoCalculo:
    """valor_referencia = quantize(energia_mwh * preco_brl_mwh, 0.01, HALF_UP).

    CORRECAO C1: preco negativo e aceito. Um CMO negativo produz valor de
    referencia negativo — o que e matematicamente correto e deve permanecer
    visivel, nao ser truncado em zero.

    Energia negativa continua sendo erro de dominio.
    """
    energia = _require_decimal(energia_mwh, "energia_mwh")
    preco = _require_decimal(preco_brl_mwh, "preco_brl_mwh")

    if energia < _ZERO:
        raise ValueError("energia nao pode ser negativa")

    valor = (energia * preco).quantize(QUANTUM, rounding=ROUND_HALF_UP)

    limitacoes = [LIMITACAO_VALOR_REFERENCIA]
    if preco < _ZERO:
        limitacoes.append(
            "Preço de referência negativo (CMO negativo é valor válido); "
            "o valor de referência resultante também é negativo."
        )

    memoria = {
        "evento_id": evento_id,
        "associacao_id": associacao_id,
        "formula": "valor_referencia = energia_mwh * preco_brl_mwh",
        "entradas": {"energia_mwh": str(energia), "preco_brl_mwh": str(preco)},
        "intermediarios": {
            "produto_bruto": str(energia * preco),
            "quantum": str(QUANTUM),
            "arredondamento": "ROUND_HALF_UP",
        },
        "unidades": {"energia": "MWh", "preco": "BRL/MWh", "resultado": "BRL"},
        "fontes": {
            "evento": {"id": fonte_evento, "versao": versao_fonte_evento},
            "preco": {"id": fonte_preco, "versao": versao_fonte_preco},
        },
        "origem": origem.value,
        "status": CalculationStatus.CALCULATED.value,
        "versao_regras": RULES_VERSION,
        "resultado": str(valor),
        "limitacoes": limitacoes,
    }
    return ResultadoCalculo(
        valor_referencia=valor,
        valor_alocado=None,
        status=CalculationStatus.CALCULATED,
        memoria=memoria,
    )


def calcular_valor_alocado(
    resultado: ResultadoCalculo,
    percentual_alocado: object,
    *,
    premissa_id: str,
    origem: DataOrigin,
) -> ResultadoCalculo:
    """valor_alocado = quantize(valor_referencia * percentual / 100, 0.01, HALF_UP).

    O percentual e premissa explicita do usuario. O motor nunca o infere e nunca o
    interpreta como elegibilidade regulatoria.
    """
    if resultado.valor_referencia is None:
        raise ValueError("informacao insuficiente: valor_referencia ausente")

    percentual = _require_decimal(percentual_alocado, "percentual_alocado")
    if not (_ZERO <= percentual <= _CEM):
        raise ValueError("percentual_alocado deve estar entre 0 e 100")

    valor = (resultado.valor_referencia * percentual / _CEM).quantize(
        QUANTUM, rounding=ROUND_HALF_UP
    )

    memoria = dict(resultado.memoria)
    memoria["premissa_id"] = premissa_id
    memoria["percentual_alocado"] = str(percentual)
    memoria["formula"] = "valor_alocado = valor_referencia * percentual_alocado / 100"
    memoria["valores_intermediarios"] = {
        "valor_referencia": str(resultado.valor_referencia)
    }
    memoria["resultado"] = str(valor)
    memoria["status"] = CalculationStatus.HYPOTHETICAL.value
    memoria["versao_regras"] = resultado.versao_regras
    memoria["limitacoes"] = list(memoria.get("limitacoes", [])) + [LIMITACAO_CENARIO]

    return ResultadoCalculo(
        valor_referencia=resultado.valor_referencia,
        valor_alocado=valor,
        status=CalculationStatus.HYPOTHETICAL,
        memoria=memoria,
        versao_regras=resultado.versao_regras,
    )


def resultado_insuficiente(
    evento_id: str,
    motivo: str,
    *,
    origem: DataOrigin,
) -> ResultadoCalculo:
    """Resultado explicito para dados ausentes.

    O sistema nunca preenche lacuna com zero, media ou interpolacao.
    """
    memoria = {
        "evento_id": evento_id,
        "status": CalculationStatus.INSUFFICIENT_DATA.value,
        "motivo": motivo,
        "origem": origem.value,
        "versao_regras": RULES_VERSION,
        "limitacoes": ["Cálculo não realizado por insuficiência de dados."],
    }
    return ResultadoCalculo(
        valor_referencia=None,
        valor_alocado=None,
        status=CalculationStatus.INSUFFICIENT_DATA,
        memoria=memoria,
    )


def memoria_de_serie(
    leituras: Sequence[LeituraPotencia],
    energia_mwh: Decimal,
    evento_id: str,
) -> dict[str, Any]:
    """Memoria de calculo da energia agregada a partir de varias leituras.

    Documenta cada intervalo individualmente para que a soma seja auditavel.
    """
    return {
        "evento_id": evento_id,
        "formula": "energia_mwh = sum(potencia_mwmed_i * duracao_horas_i)",
        "intervalos": [
            {
                "potencia_mwmed": str(leitura.potencia_mwmed),
                "inicio": leitura.inicio.isoformat(),
                "fim": leitura.fim.isoformat(),
                "duracao_horas": str(leitura.duracao_horas),
                "energia_mwh": str(leitura.energia_mwh),
            }
            for leitura in leituras
        ],
        "quantidade_intervalos": len(leituras),
        "energia_total_mwh": str(energia_mwh),
        "unidades": {"potencia": "MWmed", "duracao": "h", "energia": "MWh"},
        "versao_regras": RULES_VERSION,
    }
