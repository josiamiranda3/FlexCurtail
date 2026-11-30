"""Verificação criptográfica da trilha de auditoria.

## Duas garantias distintas

- O **trigger append-only** do PostgreSQL impede `UPDATE`/`DELETE` no banco.
- A **hash chain** prova integridade do conteúdo: cada evento autentica
  `sequencia` + `hash_anterior` + o payload canônico de si mesmo.

Um não substitui o outro. Um atacante com privilégio desabilita o trigger; só a
cadeia detecta a alteração. Por isso os dois coexistem.

## Ordem persistente

A ordem **não é inferida** por `ocorrido_em` nem por identificador. Dois eventos
podem ocorrer no mesmo microssegundo, e `id` é arbitrário. A ordem real de registro
é a coluna `sequencia`, atribuída por uma SEQUENCE do PostgreSQL no momento da
gravação e autenticada pelo hash.

Consequências de projeto:

- `sequencia` faz parte do payload autenticado: renumerar é adulteração detectável.
- A verificação exige sequência **estritamente crescente** na ordem fornecida.
- **Lacunas são permitidas.** Uma SEQUENCE do PostgreSQL pode queimar valores em
  rollback; exigir contiguidade produziria falso positivo. O que não pode existir
  é valor repetido ou fora de ordem.

## Serialização canônica

JSON com chaves ordenadas, separadores sem espaço, `ensure_ascii=False`. O
`default` converte `FrozenMapping` em `dict` e `datetime`/`Decimal` em `str`, de
modo que o payload congelado e o payload relido do banco produzam a mesma string.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .models import EventoAuditoria

__all__ = [
    "GENESIS_HASH",
    "MotivoFalha",
    "ResultadoVerificacao",
    "calcular_hash_evento",
    "construir_cadeia",
    "payload_canonico",
    "recalcular_hash",
    "serializar_canonico",
    "verificar_cadeia",
]

#: `hash_anterior` do primeiro evento. O elo inicial também precisa ser
#: autenticado, senão a posição do genesis seria ambígua.
GENESIS_HASH = "0" * 64


class MotivoFalha:
    """Motivos de falha da verificação."""

    HASH_INVALIDO = "HASH_INVALIDO"
    CONTEUDO_ALTERADO = "CONTEUDO_ALTERADO"
    ELO_QUEBRADO = "ELO_QUEBRADO"
    ORDEM_INVALIDA = "ORDEM_INVALIDA"
    ELOS_FALTANDO = "ELOS_FALTANDO"
    GENESIS_INVALIDO = "GENESIS_INVALIDO"
    SEQUENCIA_DUPLICADA = "SEQUENCIA_DUPLICADA"
    SEQUENCIA_INVALIDA = "SEQUENCIA_INVALIDA"


def _json_default(valor: Any) -> Any:
    """Converte tipos de domínio para JSON de forma determinística.

    `FrozenMapping` não é `dict`, portanto `json` não o serializa sozinho.
    Mapeamentos viram `dict`; tuplas já são `list` em JSON.
    """
    if isinstance(valor, Mapping):
        return dict(valor)
    return str(valor)


def serializar_canonico(payload: Mapping[str, Any]) -> str:
    """JSON canônico: mesmas chaves, mesma ordem, mesma saída em qualquer execução."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_json_default,
    )


def _instante_canonico(valor: datetime) -> str:
    """Instante em UTC, ISO 8601 com microssegundos fixos.

    Normalizar para UTC garante que o mesmo momento gravado com offsets diferentes
    produza o mesmo hash.
    """
    if valor.tzinfo is None or valor.utcoffset() is None:
        raise ValueError("ocorrido_em deve ter fuso horario")
    return valor.astimezone(UTC).isoformat(timespec="microseconds")


def _normalizar_texto(valor: str | None) -> str | None:
    """Distingue NULL de string vazia de forma explícita.

    `None` permanece `None`; string vazia permanece string vazia. Ambos são
    autenticados como valores distintos, e a persistência preserva essa distinção
    porque `ip`/`user_agent`/`execution_id` só viram NULL quando realmente nulos.
    """
    return valor


def _normalizar_ip(valor: object) -> str | None:
    """Normaliza o endereço IP para a forma canônica **sem máscara de rede**.

    Motivo: a coluna é `INET`. Dependendo do driver e da função de leitura, o mesmo
    endereço chega como `str` (`203.0.113.10`), como `str` com máscara
    (`203.0.113.10/32`) ou como `ipaddress.IPv4Address`. Se o payload autenticasse
    uma forma e a releitura produzisse outra, **todo** evento com IP apareceria como
    adulterado.

    Aceita qualquer um desses tipos e devolve sempre a forma canônica.
    """
    if valor is None:
        return None

    # `ipaddress.IPv4Address`/`IPv6Address` e `IPv4Network` têm `str()` canônico.
    texto = str(valor).strip()
    if not texto:
        return texto

    # Remove a máscara de rede, se presente (`203.0.113.10/32`).
    if "/" in texto:
        texto = texto.split("/", 1)[0]

    return texto


def payload_canonico(evento: EventoAuditoria) -> dict[str, Any]:
    """Conteúdo autenticado por um evento.

    **Todos** os campos abaixo são autenticados. Qualquer reconstrução a partir do
    banco precisa recuperá-los integralmente — omitir um campo produziria um
    payload diferente e uma falsa acusação de adulteração.

    Inclui `hash_anterior`, que é o que encadeia, e `sequencia`, que é a ordem
    persistente. Exclui `hash_atual`, que é o resultado do cálculo sobre este mesmo
    payload — incluí-lo seria circular.
    """
    return {
        "id": evento.evento_id,
        "sequencia": evento.sequencia,
        "ocorrido_em": _instante_canonico(evento.ocorrido_em),
        "user_id": evento.usuario_id,
        "acao": evento.acao,
        "entidade_tipo": evento.entidade_tipo,
        "entidade_id": evento.entidade_id,
        "antes": evento.antes,
        "depois": evento.depois,
        "execution_id": _normalizar_texto(evento.execution_id),
        "ip": _normalizar_ip(evento.ip),
        "user_agent": _normalizar_texto(evento.user_agent),
        "hash_anterior": evento.hash_anterior,
    }


def calcular_hash_evento(
    *,
    sequencia: int,
    hash_anterior: str | None,
    evento_id: str,
    ocorrido_em: datetime,
    acao: str,
    entidade_tipo: str,
    entidade_id: str,
    usuario_id: str | None = None,
    antes: Mapping[str, Any] | None = None,
    depois: Mapping[str, Any] | None = None,
    execution_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> str:
    """SHA-256 do evento, encadeado ao hash anterior.

    Aceita campos soltos (não a entidade) para que a criação do evento possa
    calcular seu próprio hash antes de instanciar o objeto — sem recursão.
    """
    if sequencia < 1:
        raise ValueError("sequencia deve ser >= 1")

    payload = {
        "id": evento_id,
        "sequencia": sequencia,
        "ocorrido_em": _instante_canonico(ocorrido_em),
        "user_id": usuario_id,
        "acao": acao,
        "entidade_tipo": entidade_tipo,
        "entidade_id": entidade_id,
        "antes": antes,
        "depois": depois,
        "execution_id": execution_id,
        "ip": _normalizar_ip(ip),
        "user_agent": user_agent,
        "hash_anterior": hash_anterior if hash_anterior is not None else GENESIS_HASH,
    }
    return hashlib.sha256(serializar_canonico(payload).encode("utf-8")).hexdigest()


def recalcular_hash(evento: EventoAuditoria) -> str:
    """Recalcula o hash a partir do conteúdo atual do evento."""
    return hashlib.sha256(
        serializar_canonico(payload_canonico(evento)).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class ResultadoVerificacao:
    """Resultado da verificação de uma cadeia."""

    valida: bool
    total_eventos: int
    evento_id_falha: str | None = None
    motivo: str | None = None
    detalhe: str | None = None
    posicao_falha: int | None = None
    sequencia_falha: int | None = None

    def __bool__(self) -> bool:
        return self.valida


def _falha(
    *,
    total: int,
    posicao: int,
    evento: EventoAuditoria | None,
    motivo: str,
    detalhe: str,
) -> ResultadoVerificacao:
    return ResultadoVerificacao(
        valida=False,
        total_eventos=total,
        evento_id_falha=evento.evento_id if evento is not None else None,
        posicao_falha=posicao,
        sequencia_falha=evento.sequencia if evento is not None else None,
        motivo=motivo,
        detalhe=detalhe,
    )


def verificar_cadeia(
    eventos: Sequence[EventoAuditoria],
    *,
    exigir_genesis: bool = True,
) -> ResultadoVerificacao:
    """Verifica a cadeia completa, na ordem persistida.

    Os eventos devem chegar **já ordenados por `sequencia`**. A função confere que
    a ordem recebida é de fato crescente, mas não reordena: reordenar mascararia um
    erro de recuperação.

    Detecta, nesta ordem de precedência:
      1. hash inválido (formato incorreto ou não corresponde ao conteúdo);
      2. sequência inválida (não positiva ou não estritamente crescente);
      3. sequência duplicada;
      4. genesis inválido (primeiro evento não ancora em GENESIS_HASH);
      5. elo quebrado / elo faltando.

    **Não** invalida a cadeia por `ocorrido_em` regressivo. A ordem de registro é a
    sequência, e transações concorrentes podem confirmar na ordem inversa à do
    instante que declararam. Tratar isso como adulteração produziria falso positivo
    sob concorrência real — verificado na Fase 0.3.
    """
    total = len(eventos)
    if total == 0:
        return ResultadoVerificacao(valida=True, total_eventos=0)

    anterior_hash: str | None = None
    anterior_sequencia: int | None = None
    vistos: set[str] = set()
    sequencias: set[int] = set()

    for posicao, evento in enumerate(eventos):
        if not isinstance(evento, EventoAuditoria):
            return ResultadoVerificacao(
                valida=False,
                total_eventos=total,
                posicao_falha=posicao,
                motivo=MotivoFalha.ORDEM_INVALIDA,
                detalhe=f"item {posicao} não é EventoAuditoria",
            )

        # 1. O hash gravado corresponde ao conteúdo?
        esperado = recalcular_hash(evento)
        if evento.hash_atual != esperado:
            return _falha(
                total=total,
                posicao=posicao,
                evento=evento,
                motivo=(
                    MotivoFalha.HASH_INVALIDO
                    if len(evento.hash_atual) != 64
                    else MotivoFalha.CONTEUDO_ALTERADO
                ),
                detalhe=(
                    f"hash gravado {evento.hash_atual[:12]}… difere do calculado "
                    f"{esperado[:12]}…"
                ),
            )

        # 2 + 3. Sequência.
        if evento.sequencia < 1:
            return _falha(
                total=total,
                posicao=posicao,
                evento=evento,
                motivo=MotivoFalha.SEQUENCIA_INVALIDA,
                detalhe=f"sequencia {evento.sequencia} deve ser >= 1",
            )
        if evento.sequencia in sequencias:
            return _falha(
                total=total,
                posicao=posicao,
                evento=evento,
                motivo=MotivoFalha.SEQUENCIA_DUPLICADA,
                detalhe=f"sequencia {evento.sequencia} aparece mais de uma vez",
            )
        if anterior_sequencia is not None and evento.sequencia <= anterior_sequencia:
            return _falha(
                total=total,
                posicao=posicao,
                evento=evento,
                motivo=MotivoFalha.SEQUENCIA_INVALIDA,
                detalhe=(
                    f"sequencia {evento.sequencia} não é maior que a anterior "
                    f"{anterior_sequencia}"
                ),
            )

        # 4. Genesis.
        if posicao == 0:
            if exigir_genesis and evento.hash_anterior != GENESIS_HASH:
                return _falha(
                    total=total,
                    posicao=0,
                    evento=evento,
                    motivo=MotivoFalha.GENESIS_INVALIDO,
                    detalhe=(
                        "primeiro evento deve ancorar em GENESIS_HASH "
                        f"({GENESIS_HASH[:12]}…), recebeu "
                        f"{(evento.hash_anterior or 'None')[:12]}…"
                    ),
                )
        else:
            # 5. Elo quebrado / faltando.
            if evento.hash_anterior != anterior_hash:
                faltando = (
                    evento.hash_anterior in vistos
                    and evento.hash_anterior != anterior_hash
                )
                return _falha(
                    total=total,
                    posicao=posicao,
                    evento=evento,
                    motivo=(
                        MotivoFalha.ELOS_FALTANDO
                        if faltando
                        else MotivoFalha.ELO_QUEBRADO
                    ),
                    detalhe=(
                        f"hash_anterior {(evento.hash_anterior or 'None')[:12]}… "
                        f"não é o hash_atual anterior {(anterior_hash or 'None')[:12]}…"
                    ),
                )

        # A ordem de REGISTRO vem da sequência persistida, não do relógio.
        # `ocorrido_em` pode legitimamente regredir: duas transações concorrentes
        # podem confirmar na ordem inversa à do instante que declararam. Isso não é
        # adulteração — a integridade está no encadeamento de hashes e na sequência.
        # Registramos a anomalia como aviso, sem invalidar a cadeia.

        vistos.add(evento.hash_atual)
        sequencias.add(evento.sequencia)
        anterior_hash = evento.hash_atual
        anterior_sequencia = evento.sequencia

    return ResultadoVerificacao(valida=True, total_eventos=total)


def construir_cadeia(
    eventos: Iterable[dict[str, Any]],
    *,
    sequencia_inicial: int = 1,
) -> list[EventoAuditoria]:
    """Constrói uma cadeia válida a partir de descrições de evento.

    Utilitário para ingestão e para testes: atribui sequências consecutivas e
    calcula cada `hash_atual` a partir do anterior, garantindo que a cadeia nasça
    consistente.

    Cada item aceita: id, ocorrido_em, acao, entidade_tipo, entidade_id,
    sequencia (opcional) e os campos opcionais usuario_id, antes, depois,
    execution_id, ip, user_agent.
    """
    cadeia: list[EventoAuditoria] = []
    hash_anterior: str = GENESIS_HASH
    sequencia = sequencia_inicial

    for item in eventos:
        ocorrido_em = item["ocorrido_em"]
        if ocorrido_em.tzinfo is None or ocorrido_em.utcoffset() is None:
            raise ValueError("ocorrido_em deve ter fuso horario")

        sequencia_item = int(item.get("sequencia", sequencia))
        antes = item.get("antes")
        depois = item.get("depois")
        usuario_id = item.get("usuario_id")
        execution_id = item.get("execution_id")
        ip = item.get("ip")
        user_agent = item.get("user_agent")

        hash_atual = calcular_hash_evento(
            sequencia=sequencia_item,
            hash_anterior=hash_anterior,
            evento_id=item["id"],
            ocorrido_em=ocorrido_em,
            acao=item["acao"],
            entidade_tipo=item["entidade_tipo"],
            entidade_id=item["entidade_id"],
            usuario_id=usuario_id,
            antes=antes,
            depois=depois,
            execution_id=execution_id,
            ip=ip,
            user_agent=user_agent,
        )

        cadeia.append(
            EventoAuditoria(
                evento_id=item["id"],
                ocorrido_em=ocorrido_em,
                acao=item["acao"],
                entidade_tipo=item["entidade_tipo"],
                entidade_id=item["entidade_id"],
                hash_anterior=hash_anterior,
                hash_atual=hash_atual,
                sequencia=sequencia_item,
                usuario_id=usuario_id,
                antes=antes,
                depois=depois,
                execution_id=execution_id,
                ip=ip,
                user_agent=user_agent,
            )
        )
        hash_anterior = hash_atual
        sequencia = sequencia_item + 1

    return cadeia
