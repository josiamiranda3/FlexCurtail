"""Notificações operacionais via Resend.

## Princípios

1. **Nunca simular envio.** Sem `FLEXCURTAIL_RESEND_API_KEY`, o resultado é
   `configurada=False` — nunca "enviada=True".
2. **Nunca bloquear o núcleo.** A reconciliação não depende de e-mail. Falha de
   notificação é registrada, não propagada.
3. **Nunca vazar segredo.** A chave sai do `SecretStr` apenas no cabeçalho
   `Authorization`; nenhuma mensagem de erro a inclui.
4. **Nunca duplicar.** O mesmo evento operacional (chave de idempotência) envia
   uma vez só.

## Endpoint oficial

`POST https://api.resend.com/emails` com `Authorization: Bearer <chave>`.

Payload usado: `from`, `to`, `subject`, `text`, `html`, `headers`.

Referência: <https://resend.com/docs/api-reference/emails/send-email>

## Idempotência

O Resend usa idempotência por cabeçalho `Idempotency-Key`. Além disso, mantemos
um registro local em memória do processo para evitar chamadas repetidas na mesma
execução — e o cabeçalho garante a proteção do lado do provedor entre execuções.

A chave é derivada do **evento operacional**, não do conteúdo: assim um alerta
reemitido com texto ligeiramente diferente continua sendo o mesmo evento.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import httpx

from app.core.config import get_settings

__all__ = [
    "ResendCliente",
    "ResultadoEnvio",
    "EstadoEnvio",
    "TipoAlerta",
    "chave_idempotencia",
    "registro_de_envios",
    "limpar_registro_de_envios",
]

#: Logger do módulo.
#:
#: ## O que é registrado — e o que nunca é
#:
#: Registrado: estado do envio, código HTTP, id da mensagem, tentativas,
#: duração, tipo de alerta e a referência operacional.
#:
#: **Nunca** registrado: a API key, o corpo do e-mail, o endereço do
#: destinatário completo (só o domínio) e o token de webhook.
#:
#: Antes desta correção (29/11) o módulo não registrava nada: uma falha de
#: envio era silenciosa em produção.
_log = logging.getLogger(__name__)

#: Endpoint oficial de envio.
RESEND_URL = "https://api.resend.com/emails"

#: Timeout padrão. O Resend responde rápido; 10 s cobre picos sem travar o fluxo.
TIMEOUT_PADRAO = 10.0

#: Tentativas para erros transitórios (429 e 5xx).
MAX_TENTATIVAS = 3


class EstadoEnvio(StrEnum):
    """Resultado de uma tentativa. Estados distintos, sem colapsar em booleano."""

    ENVIADO = "ENVIADO"
    NAO_CONFIGURADO = "NAO_CONFIGURADO"
    FALHA_REDE = "FALHA_REDE"
    FALHA_PROVEDOR = "FALHA_PROVEDOR"
    LIMITE_EXCEDIDO = "LIMITE_EXCEDIDO"
    JA_ENVIADO = "JA_ENVIADO"
    PAYLOAD_INVALIDO = "PAYLOAD_INVALIDO"


class TipoAlerta(StrEnum):
    """Tipos de alerta operacional. Cada um tem assunto e corpo próprios."""

    FALHA_INGESTAO = "FALHA_INGESTAO"
    FALHA_PROCESSAMENTO = "FALHA_PROCESSAMENTO"
    RECONCILIACAO_CONCLUIDA = "RECONCILIACAO_CONCLUIDA"
    FONTE_INDISPONIVEL = "FONTE_INDISPONIVEL"
    AUDITORIA_SUSPEITA = "AUDITORIA_SUSPEITA"


@dataclass(frozen=True)
class ResultadoEnvio:
    """Resultado honesto de uma tentativa de notificação."""

    estado: EstadoEnvio
    detalhe: str
    id_mensagem: str | None = None
    chave_idempotencia: str = ""
    tentativas: int = 0
    http_status: int | None = None
    duracao_ms: int | None = None

    @property
    def configurada(self) -> bool:
        return self.estado is not EstadoEnvio.NAO_CONFIGURADO

    @property
    def enviada(self) -> bool:
        return self.estado is EstadoEnvio.ENVIADO


#: Registro em memória do processo: chave -> instante do envio bem-sucedido.
#: Protege contra reenvio dentro da mesma execução sem exigir tabela nova.
_REGISTRO: dict[str, float] = {}
_LOCK = threading.Lock()

#: Janela de deduplicação local (24 h). O `Idempotency-Key` do provedor cobre
#: janelas maiores entre reinícios.
JANELA_DEDUPE_SEGUNDOS = 24 * 60 * 60


def chave_idempotencia(
    tipo: TipoAlerta | str, referencia: str, *, contexto: str = ""
) -> str:
    """Chave estável para um evento operacional.

    Deriva de `(tipo, referência, contexto)` — **não** do corpo da mensagem.
    Reemitir o mesmo alerta com texto diferente deve continuar sendo o mesmo
    evento e não gerar segundo e-mail.
    """
    tipo_str = tipo.value if isinstance(tipo, TipoAlerta) else str(tipo)
    base = json.dumps(
        {"tipo": tipo_str, "ref": referencia, "ctx": contexto},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def registro_de_envios() -> dict[str, float]:
    """Cópia do registro (para diagnóstico e testes)."""
    with _LOCK:
        return dict(_REGISTRO)


def limpar_registro_de_envios() -> None:
    """Limpa o registro. Usado em testes; não existe caminho de produção."""
    with _LOCK:
        _REGISTRO.clear()


def _ja_enviado(chave: str) -> bool:
    """O evento já foi notificado dentro da janela?"""
    with _LOCK:
        instante = _REGISTRO.get(chave)
        if instante is None:
            return False
        if time.monotonic() - instante > JANELA_DEDUPE_SEGUNDOS:
            _REGISTRO.pop(chave, None)
            return False
        return True


def _marcar_enviado(chave: str) -> None:
    with _LOCK:
        _REGISTRO[chave] = time.monotonic()


def _limpar_segredo(texto: str, segredo: str) -> str:
    """Remove o segredo de qualquer texto antes de expor em mensagem."""
    if segredo and segredo in texto:
        return texto.replace(segredo, "***")
    return texto


def _dominio_de(email: str) -> str:
    """Devolve só o domínio do destinatário, para log.

    O endereço completo é dado pessoal; o domínio basta para diagnosticar
    ("o envio para gmail falhou"). Nunca levanta.
    """
    if not email or "@" not in email:
        return "(invalido)"
    return "@" + email.rsplit("@", 1)[-1].lower()


def _registrar(resultado: ResultadoEnvio, *, tipo: str, destinatario: str) -> None:
    """Registra o desfecho do envio no log, sem dado sensível.

    ## Níveis escolhidos

    - `ENVIADO` / `JA_ENVIADO` -> `INFO`
    - `NAO_CONFIGURADO` -> `WARNING` (é falha de configuração, não de rede)
    - `PAYLOAD_INVALIDO` -> `WARNING`
    - `LIMITE_EXCEDIDO` / `FALHA_REDE` / `FALHA_PROVEDOR` -> `ERROR`

    O `detalhe` já passou por `_limpar_segredo` no ponto de origem.
    """
    if resultado.estado in {EstadoEnvio.ENVIADO, EstadoEnvio.JA_ENVIADO}:
        nivel = logging.INFO
    elif resultado.estado in {
        EstadoEnvio.NAO_CONFIGURADO,
        EstadoEnvio.PAYLOAD_INVALIDO,
    }:
        nivel = logging.WARNING
    else:
        nivel = logging.ERROR

    _log.log(
        nivel,
        "resend envio: estado=%s tipo=%s destino=%s http=%s tentativas=%s "
        "duracao_ms=%s id=%s detalhe=%s",
        resultado.estado.value if hasattr(resultado.estado, "value") else resultado.estado,
        tipo,
        _dominio_de(destinatario),
        resultado.http_status,
        resultado.tentativas,
        resultado.duracao_ms,
        resultado.id_mensagem or "-",
        resultado.detalhe[:200] if resultado.detalhe else "-",
    )


@dataclass
class ResendCliente:
    """Cliente do Resend. Instanciável para testes com transporte injetado."""

    api_key: str | None = None
    remetente: str | None = None
    timeout: float = TIMEOUT_PADRAO
    max_tentativas: int = MAX_TENTATIVAS
    _transporte: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.api_key is None:
            s = get_settings()
            chave = s.resend_api_key
            self.api_key = chave.get_secret_value() if chave is not None else None
            if self.remetente is None:
                self.remetente = s.resend_from
        if self.remetente is None:
            self.remetente = "alertas@flexcurtail.local"

    @property
    def configurado(self) -> bool:
        return bool(self.api_key)

    # ------------------------------------------------------------------ envio
    def enviar(
        self,
        *,
        destinatario: str,
        assunto: str,
        corpo_texto: str,
        tipo: TipoAlerta | str = TipoAlerta.FALHA_PROCESSAMENTO,
        referencia: str = "",
        contexto: str = "",
        corpo_html: str | None = None,
        forcar: bool = False,
    ) -> ResultadoEnvio:
        """Envia um alerta e registra o desfecho no log.

        ## Por que existe este wrapper

        Antes (29/11) o envio nao deixava rastro: uma falha em producao era
        silenciosa. O nucleo tem **nove** pontos de retorno; instrumentar cada um
        seria fragil. Um wrapper garante que **todo** desfecho passe por
        `_registrar`, inclusive os adicionados no futuro.

        Nao altera o contrato: mesma assinatura, mesmo `ResultadoEnvio`.
        """
        resultado = self._enviar_nucleo(
            destinatario=destinatario,
            assunto=assunto,
            corpo_texto=corpo_texto,
            tipo=tipo,
            referencia=referencia,
            contexto=contexto,
            corpo_html=corpo_html,
            forcar=forcar,
        )
        _registrar(
            resultado,
            tipo=tipo.value if hasattr(tipo, "value") else str(tipo),
            destinatario=destinatario,
        )
        return resultado

    def _enviar_nucleo(
        self,
        *,
        destinatario: str,
        assunto: str,
        corpo_texto: str,
        tipo: TipoAlerta | str = TipoAlerta.FALHA_PROCESSAMENTO,
        referencia: str = "",
        contexto: str = "",
        corpo_html: str | None = None,
        forcar: bool = False,
    ) -> ResultadoEnvio:
        """Envia um alerta, respeitando idempotência.

        Args:
            forcar: ignora a deduplicação local. O `Idempotency-Key` do provedor
                continua sendo enviado — o Resend decide.
        """
        chave = chave_idempotencia(tipo, referencia, contexto=contexto)

        if not self.configurado:
            return ResultadoEnvio(
                estado=EstadoEnvio.NAO_CONFIGURADO,
                detalhe=(
                    "FLEXCURTAIL_RESEND_API_KEY ausente: nenhuma mensagem enviada. "
                    "O nucleo do produto nao depende de e-mail."
                ),
                chave_idempotencia=chave,
            )

        if not destinatario or "@" not in destinatario:
            return ResultadoEnvio(
                estado=EstadoEnvio.PAYLOAD_INVALIDO,
                detalhe=f"destinatario invalido: {destinatario!r}",
                chave_idempotencia=chave,
            )

        if not forcar and _ja_enviado(chave):
            return ResultadoEnvio(
                estado=EstadoEnvio.JA_ENVIADO,
                detalhe="este evento operacional ja foi notificado",
                chave_idempotencia=chave,
            )

        payload: dict[str, Any] = {
            "from": self.remetente,
            "to": [destinatario],
            "subject": assunto,
            "text": corpo_texto,
            "headers": {"Idempotency-Key": chave},
        }
        if corpo_html:
            payload["html"] = corpo_html

        inicio = time.monotonic()
        status: int | None = None
        ultimo_erro = ""

        for tentativa in range(1, self.max_tentativas + 1):
            try:
                if self._transporte is not None:
                    resposta = self._transporte.post(
                        RESEND_URL,
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                            "Idempotency-Key": chave,
                        },
                        json=payload,
                        timeout=self.timeout,
                    )
                else:
                    with httpx.Client(timeout=self.timeout) as cliente:
                        resposta = cliente.post(
                            RESEND_URL,
                            headers={
                                "Authorization": f"Bearer {self.api_key}",
                                "Content-Type": "application/json",
                                "Idempotency-Key": chave,
                            },
                            json=payload,
                        )
            except Exception as exc:  # noqa: BLE001
                ultimo_erro = _limpar_segredo(
                    f"{type(exc).__name__}: {exc}", self.api_key or ""
                )
                # Rede: backoff curto e retenta.
                if tentativa < self.max_tentativas:
                    time.sleep(0.3 * tentativa)
                    continue
                return ResultadoEnvio(
                    estado=EstadoEnvio.FALHA_REDE,
                    detalhe=ultimo_erro,
                    chave_idempotencia=chave,
                    tentativas=tentativa,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            status = int(resposta.status_code)

            # 429: respeita Retry-After e retenta.
            if status == 429:
                espera = 1.0
                try:
                    espera = float(resposta.headers.get("retry-after", "1") or 1)
                except (TypeError, ValueError):
                    espera = 1.0
                if tentativa < self.max_tentativas:
                    time.sleep(min(espera, 10.0))
                    continue
                return ResultadoEnvio(
                    estado=EstadoEnvio.LIMITE_EXCEDIDO,
                    detalhe=f"Resend respondeu 429 apos {tentativa} tentativas",
                    chave_idempotencia=chave,
                    tentativas=tentativa,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            # 5xx: retenta. 4xx (exceto 429): erro de payload, nao adianta repetir.
            if 500 <= status < 600:
                ultimo_erro = f"Resend respondeu {status}"
                if tentativa < self.max_tentativas:
                    time.sleep(0.5 * tentativa)
                    continue
                return ResultadoEnvio(
                    estado=EstadoEnvio.FALHA_PROVEDOR,
                    detalhe=ultimo_erro,
                    chave_idempotencia=chave,
                    tentativas=tentativa,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            if status >= 400:
                corpo = _limpar_segredo(
                    (resposta.text or "")[:300], self.api_key or ""
                )
                return ResultadoEnvio(
                    estado=EstadoEnvio.FALHA_PROVEDOR,
                    detalhe=f"Resend respondeu {status}: {corpo}",
                    chave_idempotencia=chave,
                    tentativas=tentativa,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            # Sucesso.
            id_msg: str | None = None
            try:
                corpo_ok = resposta.json()
                if isinstance(corpo_ok, dict):
                    id_msg = corpo_ok.get("id")
            except ValueError:
                id_msg = None

            _marcar_enviado(chave)
            return ResultadoEnvio(
                estado=EstadoEnvio.ENVIADO,
                detalhe="mensagem aceita pelo Resend",
                id_mensagem=id_msg,
                chave_idempotencia=chave,
                tentativas=tentativa,
                http_status=status,
                duracao_ms=int((time.monotonic() - inicio) * 1000),
            )

        return ResultadoEnvio(
            estado=EstadoEnvio.FALHA_PROVEDOR,
            detalhe=ultimo_erro or "esgotou tentativas",
            chave_idempotencia=chave,
            tentativas=self.max_tentativas,
            http_status=status,
            duracao_ms=int((time.monotonic() - inicio) * 1000),
        )

    # -------------------------------------------------------------- templates
    def montar_alerta(
        self,
        tipo: TipoAlerta,
        *,
        dados: dict[str, Any],
    ) -> tuple[str, str, str]:
        """Monta `(assunto, texto, html)` para um tipo de alerta.

        Texto simples é sempre gerado — funciona em qualquer cliente e evita
        dependência de renderização. O HTML é complementar.
        """
        quando = datetime.now(UTC).strftime("%d/%m/%Y %H:%M UTC")

        if tipo is TipoAlerta.FALHA_INGESTAO:
            assunto = f"[FlexCurtail] Falha de ingestao: {dados.get('dataset', '?')}"
            linhas = [
                ("Dataset", dados.get("dataset")),
                ("Execucao", dados.get("ingestion_id")),
                ("URL", dados.get("url")),
                ("Erro", dados.get("erro")),
            ]
            acao = "O artefato pode nao ter sido preservado. Verifique o historico."
        elif tipo is TipoAlerta.FALHA_PROCESSAMENTO:
            assunto = (
                f"[FlexCurtail] Falha de processamento: {dados.get('tipo', '?')}"
            )
            linhas = [
                ("Tipo", dados.get("tipo")),
                ("Execucao", dados.get("execucao_id")),
                ("Erro", dados.get("erro")),
            ]
            acao = "Verifique a execucao na plataforma."
        elif tipo is TipoAlerta.RECONCILIACAO_CONCLUIDA:
            n = dados.get("eventos_avaliados", 0)
            assunto = f"[FlexCurtail] Reconciliacao concluida: {n} eventos"
            linhas = [
                ("Execucao", dados.get("execucao_id")),
                ("Eventos avaliados", n),
                ("Associados", dados.get("associados")),
                ("Insuficientes", dados.get("insuficientes")),
                ("Duracao", dados.get("duracao")),
            ]
            acao = "Nenhuma acao necessaria."
        elif tipo is TipoAlerta.FONTE_INDISPONIVEL:
            assunto = f"[FlexCurtail] Fonte indisponivel: {dados.get('fonte', '?')}"
            linhas = [
                ("Fonte", dados.get("fonte")),
                ("Estado", dados.get("estado")),
                ("Motivo", dados.get("motivo")),
                ("Endpoint", dados.get("endpoint")),
            ]
            acao = "A reconciliacao continua com os dados ja persistidos."
        else:  # AUDITORIA_SUSPEITA
            assunto = "[FlexCurtail] Suspeita na cadeia de auditoria"
            linhas = [
                ("Verificacao", dados.get("verificacao")),
                ("Detalhe", dados.get("detalhe")),
            ]
            acao = "Investigue imediatamente. Nao execute operacoes destrutivas."

        corpo = "\n".join(
            [f"{rotulo}: {valor}" for rotulo, valor in linhas if valor is not None]
        )
        texto = (
            f"{assunto}\n\n{corpo}\nQuando: {quando}\n\n{acao}\n\n"
            "---\nFlexCurtail Reconciliation\nMensagem automatica."
        )
        html = (
            "<h2>" + assunto + "</h2><ul>"
            + "".join(
                f"<li><strong>{rotulo}:</strong> {valor}</li>"
                for rotulo, valor in linhas
                if valor is not None
            )
            + f"</ul><p>Quando: {quando}</p><p>{acao}</p>"
            "<hr><small>FlexCurtail Reconciliation &mdash; mensagem automatica.</small>"
        )
        return assunto, texto, html


def notificar(
    tipo: TipoAlerta,
    *,
    destinatario: str,
    dados: dict[str, Any],
    referencia: str,
    contexto: str = "",
    forcar: bool = False,
) -> ResultadoEnvio:
    """Atalho: monta e envia. Nunca levanta exceção."""
    cliente = ResendCliente()
    assunto, texto, html = cliente.montar_alerta(tipo, dados=dados)
    return cliente.enviar(
        destinatario=destinatario,
        assunto=assunto,
        corpo_texto=texto,
        corpo_html=html,
        tipo=tipo,
        referencia=referencia,
        contexto=contexto,
        forcar=forcar,
    )
