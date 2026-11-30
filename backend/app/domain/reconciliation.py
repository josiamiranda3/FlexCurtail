"""Motor de reconciliacao evento x preco.

Deterministico, sem heuristica probabilistica. Avalia cinco evidencias obrigatorias
(R1..R5) e produz um dos cinco vereditos de `AssociationVerdict`.

Regras normativas (especificacao secao 18.4):

  R1 IDENTIFIER  mesmo `subsistema_codigo` — comparacao por CODIGO, nunca por nome.
  R2 PERIOD     mesmo intervalo exato [inicio, fim). Sobreposicao parcial nao e match.
  R3 UNIT       energia em MWh e preco em BRL/MWh.
  R4 SEMANTICS  o tipo de preco declarado coincide com o esperado (CMO != PLD).
  R5 DATA       energia e preco presentes, finitos e energia > 0.

Proibicoes explicitas, cada uma coberta por teste:
  - Nunca associar por proximidade temporal.
  - Nunca associar quando o subsistema coincide apenas por nome.
  - Nunca escolher "o preco mais proximo" entre varios candidatos.
  - Nunca produzir ASSOCIATED com qualquer evidencia obrigatoria em FAIL.
  - Um preco PLD nunca satisfaz um evento cuja referencia esperada e CMO.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from .enums import (
    AssociationVerdict,
    Confidence,
    DataOrigin,
    EnergyUnit,
    EvidenceResult,
    EvidenceType,
    PriceKind,
    PriceUnit,
)
from .models import (
    AssociacaoEventoPreco,
    EvidenciaAssociacao,
    ObservacaoPreco,
    RegistroEvento,
)

__all__ = [
    "ResultadoReconciliacao",
    "ResumoReconciliacao",
    "avaliar_evidencias",
    "reconciliar_evento",
]

_ZERO = Decimal("0")

#: Ordem canonica das evidencias. Tambem e a ordem de persistencia.
ORDEM_EVIDENCIAS: tuple[EvidenceType, ...] = (
    EvidenceType.IDENTIFIER,
    EvidenceType.PERIOD,
    EvidenceType.UNIT,
    EvidenceType.SEMANTICS,
    EvidenceType.DATA,
)


@dataclass(frozen=True)
class ResultadoReconciliacao:
    """Saida do motor: veredito, confianca, evidencias e justificativa."""

    veredito: AssociationVerdict
    confianca: Confidence
    evidencias: tuple[EvidenciaAssociacao, ...]
    justificativa: str
    observacao: ObservacaoPreco | None = None
    ambiguidade: bool = False

    @property
    def associacao_valida(self) -> bool:
        return self.veredito is AssociationVerdict.ASSOCIATED

    @property
    def evidencias_bloqueantes(self) -> tuple[EvidenciaAssociacao, ...]:
        return tuple(e for e in self.evidencias if e.bloqueia_associacao)

    def para_entidade(
        self,
        *,
        evento: RegistroEvento,
        associacao_id: str,
        execution_id: str | None = None,
        regra_versao: str = "2026.1",
    ) -> AssociacaoEventoPreco:
        """Materializa a entidade de dominio preservando a justificativa.

        Quando nao ha observacao de preco (NO_MATCH, INSUFFICIENT_INFORMATION,
        SYNTHETIC), `observacao_id` e `None` — nunca string vazia, que violaria a
        chave estrangeira e mascararia a ausencia.
        """
        return AssociacaoEventoPreco(
            associacao_id=associacao_id,
            evento_id=evento.evento_id,
            observacao_id=(
                self.observacao.observacao_id if self.observacao is not None else None
            ),
            regra="R1-R5",
            origem=evento.origem,
            veredito=self.veredito,
            confianca=self.confianca,
            regra_versao=regra_versao,
            justificativa=self.justificativa,
            evidencias=self.evidencias,
            execution_id=execution_id,
        )


def _evidencia(
    tipo: EvidenceType,
    resultado: EvidenceResult,
    mensagem: str,
    *,
    ordem: int,
    campo_evento: str | None = None,
    valor_evento: object | None = None,
    campo_preco: str | None = None,
    valor_preco: object | None = None,
    obrigatoria: bool = True,
) -> EvidenciaAssociacao:
    return EvidenciaAssociacao(
        tipo=tipo,
        resultado=resultado,
        obrigatoria=obrigatoria,
        mensagem=mensagem,
        campo_evento=campo_evento,
        valor_evento=None if valor_evento is None else str(valor_evento),
        campo_preco=campo_preco,
        valor_preco=None if valor_preco is None else str(valor_preco),
        ordem=ordem,
    )


def _avaliar_identificador(
    evento: RegistroEvento, preco: ObservacaoPreco
) -> EvidenciaAssociacao:
    """R1 — compatibilidade de identificador, por codigo de subsistema."""
    if evento.subsistema_codigo is None or preco.subsistema_codigo is None:
        return _evidencia(
            EvidenceType.IDENTIFIER,
            EvidenceResult.FAIL,
            "Subsistema ausente em um dos lados; não é possível verificar identificador.",
            ordem=0,
        )
    igual = evento.subsistema_codigo == preco.subsistema_codigo
    return _evidencia(
        EvidenceType.IDENTIFIER,
        EvidenceResult.PASS if igual else EvidenceResult.FAIL,
        (
            f"Subsistema idêntico ({evento.subsistema_codigo.value} = "
            f"{preco.subsistema_codigo.value})."
            if igual
            else (
                f"Subsistema divergente (evento {evento.subsistema_codigo.value}, "
                f"preço {preco.subsistema_codigo.value})."
            )
        ),
        ordem=0,
        campo_evento="subsistema_codigo",
        valor_evento=evento.subsistema_codigo.value,
        campo_preco="subsistema_codigo",
        valor_preco=preco.subsistema_codigo.value,
    )


def _avaliar_periodo(
    evento: RegistroEvento, preco: ObservacaoPreco
) -> EvidenciaAssociacao:
    """R2 — compatibilidade de periodo: igualdade exata do intervalo."""
    igual = evento.inicio == preco.inicio and evento.fim == preco.fim
    return _evidencia(
        EvidenceType.PERIOD,
        EvidenceResult.PASS if igual else EvidenceResult.FAIL,
        (
            f"Instante idêntico ({evento.inicio.isoformat()})."
            if igual
            else (
                f"Intervalo não coincide (evento {evento.inicio.isoformat()} → "
                f"{evento.fim.isoformat()}, preço {preco.inicio.isoformat()} → "
                f"{preco.fim.isoformat()}). Sobreposição parcial não é associação."
            )
        ),
        ordem=1,
        campo_evento="inicio",
        valor_evento=evento.inicio.isoformat(),
        campo_preco="inicio",
        valor_preco=preco.inicio.isoformat(),
    )


def _avaliar_unidade(
    evento: RegistroEvento, preco: ObservacaoPreco
) -> EvidenciaAssociacao:
    """R3 — compatibilidade de unidade."""
    ok = (
        evento.unidade_energia is EnergyUnit.MWH
        and preco.unidade_preco is PriceUnit.BRL_PER_MWH
    )
    return _evidencia(
        EvidenceType.UNIT,
        EvidenceResult.PASS if ok else EvidenceResult.FAIL,
        (
            "Unidade compatível (MWh × R$/MWh = R$)."
            if ok
            else (
                f"Unidade incompatível (energia {evento.unidade_energia.value}, "
                f"preço {preco.unidade_preco.value})."
            )
        ),
        ordem=2,
        campo_evento="unidade_energia",
        valor_evento=evento.unidade_energia.value,
        campo_preco="unidade_preco",
        valor_preco=preco.unidade_preco.value,
    )


def _avaliar_semantica(
    evento: RegistroEvento,
    preco: ObservacaoPreco,
    tipo_preco_esperado: PriceKind,
) -> EvidenciaAssociacao:
    """R4 — compatibilidade semantica do tipo de preco.

    CMO e PLD sao grandezas distintas. Um preco PLD nunca satisfaz um evento cuja
    referencia esperada e CMO.
    """
    ok = preco.tipo_preco is tipo_preco_esperado
    if ok:
        mensagem = f"Tipo de preço declarado como {tipo_preco_esperado.value}, conforme esperado."
    else:
        mensagem = (
            f"Tipo de preço incompatível: esperado {tipo_preco_esperado.value}, "
            f"recebido {preco.tipo_preco.value}. "
            f"{preco.tipo_preco.value} não é {tipo_preco_esperado.value}."
        )
    return _evidencia(
        EvidenceType.SEMANTICS,
        EvidenceResult.PASS if ok else EvidenceResult.FAIL,
        mensagem,
        ordem=3,
        campo_preco="tipo_preco",
        valor_preco=preco.tipo_preco.value,
    )


def _avaliar_dados(
    evento: RegistroEvento, preco: ObservacaoPreco
) -> EvidenciaAssociacao:
    """R5 — integridade dos dados minimos para o calculo."""
    faltas: list[str] = []
    avisos: list[str] = []

    if evento.energia_restringida is None:
        faltas.append("energia restringida ausente no evento")
    elif not evento.energia_restringida.is_finite():
        faltas.append("energia restringida não é finita")
    elif evento.energia_restringida <= _ZERO:
        faltas.append("energia restringida deve ser maior que zero")

    if preco.preco is None:
        faltas.append("preço ausente na observação")
    elif not preco.preco.is_finite():
        faltas.append("preço não é finito")
    elif preco.preco < _ZERO:
        avisos.append(
            f"preço negativo ({preco.preco}) — valor válido, requer atenção"
        )

    if faltas:
        return _evidencia(
            EvidenceType.DATA,
            EvidenceResult.FAIL,
            "Dados insuficientes: " + "; ".join(faltas) + ".",
            ordem=4,
        )

    if avisos:
        return _evidencia(
            EvidenceType.DATA,
            EvidenceResult.WARN,
            "Dados completos, com atenção: " + "; ".join(avisos) + ".",
            ordem=4,
        )

    return _evidencia(
        EvidenceType.DATA,
        EvidenceResult.PASS,
        "Energia > 0 e preço presente e finito.",
        ordem=4,
    )


def avaliar_evidencias(
    evento: RegistroEvento,
    preco: ObservacaoPreco,
    *,
    tipo_preco_esperado: PriceKind = PriceKind.CMO,
) -> tuple[EvidenciaAssociacao, ...]:
    """Avalia as cinco evidencias para um par (evento, preço)."""
    return (
        _avaliar_identificador(evento, preco),
        _avaliar_periodo(evento, preco),
        _avaliar_unidade(evento, preco),
        _avaliar_semantica(evento, preco, tipo_preco_esperado),
        _avaliar_dados(evento, preco),
    )


def _derivar_confianca(evidencias: Sequence[EvidenciaAssociacao]) -> Confidence:
    obrigatorias = [e for e in evidencias if e.obrigatoria]
    if any(e.resultado is EvidenceResult.FAIL for e in obrigatorias):
        return Confidence.LOW
    if any(e.resultado is EvidenceResult.WARN for e in obrigatorias):
        return Confidence.MEDIUM
    return Confidence.HIGH


def _justificativa(
    veredito: AssociationVerdict,
    evidencias: Sequence[EvidenciaAssociacao],
    *,
    ambiguidade: bool,
) -> str:
    """Frase unica, legivel e causal. A UI exibe exatamente este texto."""
    if veredito is AssociationVerdict.SYNTHETIC:
        return (
            "Registro sintético: dados sintéticos nunca são associados a dados reais."
        )
    if veredito is AssociationVerdict.INSUFFICIENT_INFORMATION:
        faltas = [
            e.mensagem
            for e in evidencias
            if e.resultado is EvidenceResult.FAIL
            and e.tipo in (EvidenceType.IDENTIFIER, EvidenceType.DATA)
        ]
        detalhe = " ".join(faltas) if faltas else "Campo obrigatório ausente."
        return f"Informação insuficiente para decidir. {detalhe}"
    if veredito is AssociationVerdict.NO_MATCH:
        return (
            "Nenhuma observação de preço compatível para este subsistema e intervalo."
        )
    if veredito is AssociationVerdict.INCOMPATIBLE:
        if ambiguidade:
            return (
                "Ambiguidade: mais de uma observação de preço compatível para o mesmo "
                "intervalo e subsistema. A associação não é determinística."
            )
        falhas = [e for e in evidencias if e.resultado is EvidenceResult.FAIL]
        causas = "; ".join(e.mensagem for e in falhas)
        return f"Associação rejeitada porque: {causas}"
    return "Todas as evidências obrigatórias são compatíveis."


def reconciliar_evento(
    evento: RegistroEvento,
    candidatos: Sequence[ObservacaoPreco],
    *,
    tipo_preco_esperado: PriceKind = PriceKind.CMO,
) -> ResultadoReconciliacao:
    """Reconcilia um evento contra os candidatos disponiveis.

    O chamador e responsavel por pre-filtrar candidatos por subsistema e intervalo
    quando quiser eficiencia. O motor NAO relaxa as regras para acomodar candidatos
    fora do intervalo: candidato fora do intervalo produz FAIL em R2.
    """
    # 1. Isolamento real/sintetico tem precedencia sobre tudo.
    if evento.origem is DataOrigin.SYNTHETIC or any(
        c.origem is DataOrigin.SYNTHETIC for c in candidatos
    ):
        evidencias: tuple[EvidenciaAssociacao, ...] = (
            _evidencia(
                EvidenceType.DATA,
                EvidenceResult.FAIL,
                "Registro sintético não é associado a dados reais.",
                ordem=4,
                obrigatoria=True,
            ),
        )
        return ResultadoReconciliacao(
            veredito=AssociationVerdict.SYNTHETIC,
            confianca=Confidence.LOW,
            evidencias=evidencias,
            justificativa=_justificativa(
                AssociationVerdict.SYNTHETIC, evidencias, ambiguidade=False
            ),
            observacao=None,
        )

    # 2. Sem candidato nenhum: ou faltam dados, ou nao ha correspondencia.
    if not candidatos:
        if evento.subsistema_codigo is None or evento.energia_restringida is None:
            # Cada evidencia so falha pelo motivo que realmente ocorre.
            # IDENTIFIER falha apenas se o subsistema estiver ausente.
            # DATA registra a ausencia de energia (e de preco, quando aplicavel).
            evidencias_lista: list[EvidenciaAssociacao] = []

            if evento.subsistema_codigo is None:
                evidencias_lista.append(
                    _evidencia(
                        EvidenceType.IDENTIFIER,
                        EvidenceResult.FAIL,
                        "Subsistema ausente no evento; identificador não verificável.",
                        ordem=0,
                        campo_evento="subsistema_codigo",
                        valor_evento=None,
                    )
                )
            else:
                evidencias_lista.append(
                    _evidencia(
                        EvidenceType.IDENTIFIER,
                        EvidenceResult.PASS,
                        f"Subsistema presente no evento "
                        f"({evento.subsistema_codigo.value}); "
                        f"sem candidato de preço para o intervalo.",
                        ordem=0,
                        campo_evento="subsistema_codigo",
                        valor_evento=evento.subsistema_codigo.value,
                    )
                )

            if evento.energia_restringida is None:
                evidencias_lista.append(
                    _evidencia(
                        EvidenceType.DATA,
                        EvidenceResult.FAIL,
                        "Energia restringida ausente no evento.",
                        ordem=4,
                        campo_evento="energia_restringida",
                    )
                )
            else:
                evidencias_lista.append(
                    _evidencia(
                        EvidenceType.DATA,
                        EvidenceResult.PASS,
                        "Energia restringida presente no evento; "
                        "sem preço para compor o cálculo.",
                        ordem=4,
                        campo_evento="energia_restringida",
                        valor_evento=evento.energia_restringida,
                    )
                )

            evidencias = tuple(evidencias_lista)
            return ResultadoReconciliacao(
                veredito=AssociationVerdict.INSUFFICIENT_INFORMATION,
                confianca=Confidence.LOW,
                evidencias=evidencias,
                justificativa=_justificativa(
                    AssociationVerdict.INSUFFICIENT_INFORMATION,
                    evidencias,
                    ambiguidade=False,
                ),
            )
        return ResultadoReconciliacao(
            veredito=AssociationVerdict.NO_MATCH,
            confianca=Confidence.LOW,
            evidencias=(),
            justificativa=_justificativa(
                AssociationVerdict.NO_MATCH, (), ambiguidade=False
            ),
        )

    # 3. Avalia cada candidato. Candidatos incompativeis nao sao silenciados.
    avaliacoes = [
        (candidato, avaliar_evidencias(evento, candidato, tipo_preco_esperado=tipo_preco_esperado))
        for candidato in candidatos
    ]

    compativeis = [
        (candidato, evidencias)
        for candidato, evidencias in avaliacoes
        if not any(e.bloqueia_associacao for e in evidencias)
    ]

    # 4. Ambiguidade: mais de um candidato integramente compativel.
    if len(compativeis) > 1:
        escolhido, evidencias = compativeis[0]
        evidencias_ambiguas = tuple(evidencias) + (
            _evidencia(
                EvidenceType.DATA,
                EvidenceResult.FAIL,
                f"{len(compativeis)} observações compatíveis para o mesmo intervalo; "
                "a associação não é determinística.",
                ordem=5,
            ),
        )
        return ResultadoReconciliacao(
            veredito=AssociationVerdict.INCOMPATIBLE,
            confianca=Confidence.LOW,
            evidencias=evidencias_ambiguas,
            justificativa=_justificativa(
                AssociationVerdict.INCOMPATIBLE, evidencias_ambiguas, ambiguidade=True
            ),
            observacao=escolhido,
            ambiguidade=True,
        )

    # 5. Existem dados minimos para decidir?
    if evento.subsistema_codigo is None:
        evidencias = avaliacoes[0][1]
        return ResultadoReconciliacao(
            veredito=AssociationVerdict.INSUFFICIENT_INFORMATION,
            confianca=Confidence.LOW,
            evidencias=evidencias,
            justificativa=_justificativa(
                AssociationVerdict.INSUFFICIENT_INFORMATION, evidencias, ambiguidade=False
            ),
        )

    # 6. Um unico candidato compativel: associacao valida.
    if compativeis:
        candidato, evidencias = compativeis[0]
        confianca = _derivar_confianca(evidencias)
        return ResultadoReconciliacao(
            veredito=AssociationVerdict.ASSOCIATED,
            confianca=confianca,
            evidencias=tuple(evidencias),
            justificativa=_justificativa(
                AssociationVerdict.ASSOCIATED, evidencias, ambiguidade=False
            ),
            observacao=candidato,
        )

    # 7. Candidato existe, mas nenhum compativel.
    #
    # Distincao semantica obrigatoria:
    #   INSUFFICIENT_INFORMATION — nao e possivel decidir porque falta dado
    #                              (energia/preco ausentes, nao finitos ou energia <= 0,
    #                               ou subsistema do evento ausente).
    #   INCOMPATIBLE             — os dados existem dos dois lados, mas conflitam
    #                              (subsistema divergente, intervalo divergente,
    #                               unidade divergente, tipo de preco divergente).
    candidato, evidencias = avaliacoes[0]
    falhas = [e for e in evidencias if e.resultado is EvidenceResult.FAIL]
    falta_dado = any(e.tipo is EvidenceType.DATA for e in falhas) or (
        evento.subsistema_codigo is None
        and any(e.tipo is EvidenceType.IDENTIFIER for e in falhas)
    )
    veredito = (
        AssociationVerdict.INSUFFICIENT_INFORMATION
        if falta_dado
        else AssociationVerdict.INCOMPATIBLE
    )
    confianca = _derivar_confianca(evidencias)
    return ResultadoReconciliacao(
        veredito=veredito,
        confianca=confianca,
        evidencias=tuple(evidencias),
        justificativa=_justificativa(veredito, evidencias, ambiguidade=False),
        observacao=candidato,
    )


@dataclass(frozen=True)
class ResumoReconciliacao:
    """Contagem por veredito, para a tela de resumo."""

    total: int = 0
    associados: int = 0
    sem_correspondencia: int = 0
    incompativeis: int = 0
    insuficientes: int = 0
    sinteticos: int = 0
    por_veredito: dict[str, int] = field(default_factory=dict)

    @classmethod
    def de_resultados(
        cls, resultados: Sequence[ResultadoReconciliacao]
    ) -> ResumoReconciliacao:
        contagem: dict[str, int] = {}
        for r in resultados:
            chave = r.veredito.value
            contagem[chave] = contagem.get(chave, 0) + 1
        return cls(
            total=len(resultados),
            associados=contagem.get(AssociationVerdict.ASSOCIATED.value, 0),
            sem_correspondencia=contagem.get(AssociationVerdict.NO_MATCH.value, 0),
            incompativeis=contagem.get(AssociationVerdict.INCOMPATIBLE.value, 0),
            insuficientes=contagem.get(
                AssociationVerdict.INSUFFICIENT_INFORMATION.value, 0
            ),
            sinteticos=contagem.get(AssociationVerdict.SYNTHETIC.value, 0),
            por_veredito=contagem,
        )
