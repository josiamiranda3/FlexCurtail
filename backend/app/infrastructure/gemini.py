"""Adaptador da Gemini API.

## Separação de responsabilidades

Este módulo **só fala HTTP**. Ele não lê banco, não monta contexto e não decide
o que analisar. Recebe `(prompt, schema)` e devolve texto ou erro tipado.

Quem monta o contexto é `application/analise_gemini.py`; quem expõe é o router.
Essa divisão é o que permite testar o adaptador sem banco e a orquestração sem
rede.

## Estados, não exceções

Toda falha vira um `ResultadoChamada` com `estado`. Nenhuma exceção de rede
escapa — a camada de cima nunca precisa de `try/except` para falar com a IA,
e a indisponibilidade do provedor não pode derrubar nada.

## Segurança da chave

A chave vai no cabeçalho `x-goog-api-key`, nunca na URL (URL vaza em log de
proxy e em histórico). Nenhuma mensagem de erro inclui a chave: há
`_limpar_segredo`, o mesmo padrão usado nos adaptadores Resend/Devin.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from app.core.config import get_settings

__all__ = [
    "EstadoChamada",
    "ResultadoChamada",
    "GeminiCliente",
    "CircuitoAberto",
]

EstadoChamada = Literal[
    "OK",
    "NAO_CONFIGURADO",
    "FALHA_REDE",
    "FALHA_PROVEDOR",
    "QUOTA_EXCEDIDA",
    "RESPOSTA_INVALIDA",
    "CIRCUITO_ABERTO",
]


def _limpar_segredo(texto: str, segredo: str) -> str:
    """Remove a chave de qualquer texto antes de expor em log/mensagem."""
    if segredo and segredo in texto:
        return texto.replace(segredo, "***")
    return texto


@dataclass(frozen=True)
class ResultadoChamada:
    """Resultado de uma chamada. Estado explícito, nunca booleano."""

    estado: EstadoChamada
    detalhe: str = ""
    texto: str = ""
    tokens_entrada: int = 0
    tokens_saida: int = 0
    latencia_ms: int = 0
    http_status: int | None = None

    @property
    def ok(self) -> bool:
        return self.estado == "OK"


class CircuitoAberto(Exception):
    """Circuit breaker disparado: o provedor está falhando de forma repetida."""


@dataclass
class GeminiCliente:
    """Cliente HTTP da Gemini API.

    `_transporte` permite injetar um dublê nos testes. Sem ele, cria um
    `httpx.Client` por chamada — conexão nova, sem pool compartilhado entre
    requisições de análise (que são esporádicas).
    """

    api_key: str | None = None
    modelo: str | None = None
    base_url: str | None = None
    timeout: float | None = None
    max_tentativas: int | None = None
    temperatura: float | None = None
    max_tokens_saida: int | None = None

    #: Dublê de transporte para teste (precisa expor `.post(url, **kw)`).
    _transporte: Any = field(default=None, repr=False)
    #: Estado do circuit breaker, compartilhado entre instâncias do processo.
    _estado_circuito: dict[str, Any] = field(
        default_factory=dict, repr=False
    )

    def __post_init__(self) -> None:
        s = get_settings()
        if self.api_key is None:
            chave = s.gemini_api_key
            self.api_key = chave.get_secret_value() if chave is not None else None
        if self.modelo is None:
            self.modelo = s.gemini_modelo
        if self.base_url is None:
            self.base_url = s.gemini_base_url.rstrip("/")
        if self.timeout is None:
            self.timeout = s.gemini_timeout_s
        if self.max_tentativas is None:
            self.max_tentativas = s.gemini_max_tentativas
        if self.temperatura is None:
            self.temperatura = s.gemini_temperatura
        if self.max_tokens_saida is None:
            self.max_tokens_saida = s.gemini_max_tokens_saida

    @property
    def configurado(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    # -------------------------------------------------------------- circuito
    def _circuito(self) -> dict[str, Any]:
        """Estado do breaker: falhas consecutivas e instante de abertura."""
        return self._estado_circuito

    def _verificar_circuito(self) -> None:
        estado = self._circuito()
        aberto_em = estado.get("aberto_em")
        if aberto_em is None:
            return
        s = get_settings()
        decorrido = time.monotonic() - float(aberto_em)
        if decorrido < s.gemini_circuito_espera_s:
            faltam = round(s.gemini_circuito_espera_s - decorrido)
            raise CircuitoAberto(
                f"circuito aberto após {estado.get('falhas', 0)} falhas; "
                f"tenta novamente em ~{faltam}s"
            )
        # Janela passou: meio-aberto, permite uma tentativa.
        estado["aberto_em"] = None
        estado["falhas"] = 0

    def _registrar_falha(self) -> None:
        s = get_settings()
        estado = self._circuito()
        estado["falhas"] = int(estado.get("falhas", 0)) + 1
        if estado["falhas"] >= s.gemini_circuito_limite:
            estado["aberto_em"] = time.monotonic()

    def _registrar_sucesso(self) -> None:
        estado = self._circuito()
        estado["falhas"] = 0
        estado["aberto_em"] = None

    # ----------------------------------------------------------------- chamada
    def gerar(
        self,
        *,
        prompt_sistema: str,
        prompt_usuario: str,
        json_schema: dict[str, Any] | None = None,
        max_tokens_saida: int | None = None,
    ) -> ResultadoChamada:
        """Executa uma geração.

        `json_schema` ativa `responseMimeType: application/json` com
        `responseSchema`, o que faz o provedor devolver JSON aderente ao
        contrato — em vez de torcer para o modelo respeitar o formato.
        """
        if not self.configurado:
            return ResultadoChamada(
                estado="NAO_CONFIGURADO",
                detalhe=(
                    "FLEXCURTAIL_GEMINI_API_KEY ausente: nenhuma chamada foi "
                    "feita. O motor de reconciliacao nao depende disto."
                ),
            )

        try:
            self._verificar_circuito()
        except CircuitoAberto as exc:
            return ResultadoChamada(estado="CIRCUITO_ABERTO", detalhe=str(exc))

        url = f"{self.base_url}/models/{self.modelo}:generateContent"

        corpo: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": prompt_sistema}]},
            "contents": [{"role": "user", "parts": [{"text": prompt_usuario}]}],
            "generationConfig": {
                "temperature": self.temperatura,
                "maxOutputTokens": (
                max_tokens_saida
                if max_tokens_saida is not None
                else self.max_tokens_saida
            ),
            },
        }
        if json_schema is not None:
            corpo["generationConfig"]["responseMimeType"] = "application/json"
            corpo["generationConfig"]["responseSchema"] = json_schema

        inicio = time.monotonic()
        status: int | None = None
        ultimo_erro = ""

        for tentativa in range(1, int(self.max_tentativas or 1) + 1):
            try:
                if self._transporte is not None:
                    resposta = self._transporte.post(
                        url,
                        headers={
                            "x-goog-api-key": self.api_key or "",
                            "Content-Type": "application/json",
                        },
                        json=corpo,
                        timeout=self.timeout,
                    )
                else:
                    with httpx.Client(timeout=self.timeout) as cliente:
                        resposta = cliente.post(
                            url,
                            headers={
                                "x-goog-api-key": self.api_key or "",
                                "Content-Type": "application/json",
                            },
                            json=corpo,
                        )
            except Exception as exc:  # noqa: BLE001
                ultimo_erro = _limpar_segredo(
                    f"{type(exc).__name__}: {exc}", self.api_key or ""
                )
                if tentativa < int(self.max_tentativas or 1):
                    time.sleep(0.4 * tentativa)
                    continue
                self._registrar_falha()
                return ResultadoChamada(
                    estado="FALHA_REDE",
                    detalhe=ultimo_erro,
                    latencia_ms=int((time.monotonic() - inicio) * 1000),
                )

            status = int(resposta.status_code)

            if status == 429:
                self._registrar_falha()
                return ResultadoChamada(
                    estado="QUOTA_EXCEDIDA",
                    detalhe=(
                        "Gemini respondeu 429: cota ou taxa excedida. "
                        "Verifique o plano e os limites do projeto."
                    ),
                    http_status=status,
                    latencia_ms=int((time.monotonic() - inicio) * 1000),
                )

            if 500 <= status < 600:
                ultimo_erro = f"Gemini respondeu {status}"
                if tentativa < int(self.max_tentativas or 1):
                    time.sleep(0.6 * tentativa)
                    continue
                self._registrar_falha()
                return ResultadoChamada(
                    estado="FALHA_PROVEDOR",
                    detalhe=ultimo_erro,
                    http_status=status,
                    latencia_ms=int((time.monotonic() - inicio) * 1000),
                )

            if status >= 400:
                corpo_erro = _limpar_segredo(
                    (resposta.text or "")[:300], self.api_key or ""
                )
                self._registrar_falha()
                return ResultadoChamada(
                    estado="FALHA_PROVEDOR",
                    detalhe=f"Gemini respondeu {status}: {corpo_erro}",
                    http_status=status,
                    latencia_ms=int((time.monotonic() - inicio) * 1000),
                )

            # ---- sucesso: diagnosticar, extrair texto e uso
            try:
                dados = resposta.json()
            except ValueError:
                self._registrar_falha()
                return ResultadoChamada(
                    estado="RESPOSTA_INVALIDA",
                    detalhe="resposta nao e JSON",
                    http_status=status,
                    latencia_ms=int((time.monotonic() - inicio) * 1000),
                )

            # Bloqueio, truncamento ou ausência de candidato: diagnosticar
            # ANTES de extrair, para não confundir causa com sintoma.
            #
            # Os tokens são extraídos MESMO na falha: numa resposta truncada por
            # MAX_TOKENS, saber quanto foi consumido é o dado que orienta a
            # correção. Descartá-los (como antes) deixava o diagnóstico cego —
            # a segunda validação real gravou 0/0 justamente por isso.
            entrada, saida = _extrair_uso(dados)

            problema = _diagnosticar_resposta(dados)
            if problema:
                self._registrar_falha()
                return ResultadoChamada(
                    estado="RESPOSTA_INVALIDA",
                    detalhe=problema,
                    tokens_entrada=entrada,
                    tokens_saida=saida,
                    http_status=status,
                    latencia_ms=int((time.monotonic() - inicio) * 1000),
                )

            texto = _extrair_texto(dados)
            if not texto:
                self._registrar_falha()
                return ResultadoChamada(
                    estado="RESPOSTA_INVALIDA",
                    detalhe="resposta sem texto em candidates[0].content.parts",
                    tokens_entrada=entrada,
                    tokens_saida=saida,
                    http_status=status,
                    latencia_ms=int((time.monotonic() - inicio) * 1000),
                )

            # O modelo pode embrulhar o JSON em cerca markdown mesmo com
            # responseMimeType=application/json. Desembrulhar aqui evita
            # classificar como inválido algo aproveitável.
            texto = _strip_code_fence(texto)

            self._registrar_sucesso()
            return ResultadoChamada(
                estado="OK",
                detalhe="",
                texto=texto,
                tokens_entrada=entrada,
                tokens_saida=saida,
                latencia_ms=int((time.monotonic() - inicio) * 1000),
                http_status=status,
            )

        self._registrar_falha()
        return ResultadoChamada(
            estado="FALHA_PROVEDOR",
            detalhe=ultimo_erro or "esgotou tentativas",
            http_status=status,
            latencia_ms=int((time.monotonic() - inicio) * 1000),
        )


CERCA = "`" * 3


def _strip_code_fence(texto: str) -> str:
    """Remove cerca markdown que envolve o JSON.

    O modelo às vezes devolve o JSON embrulhado em cerca de código, mesmo com
    `responseMimeType: application/json`. A cerca não é corrupção — é formato.
    Sem removê-la, `json.loads` falha e classificamos como resposta inválida
    algo que era perfeitamente aproveitável.

    Mesmo mecanismo do SignalMesh (`stripCodeFence`).
    """
    s = texto.strip()
    if not s.startswith(CERCA):
        return s

    linhas = s.splitlines()
    if linhas and linhas[0].strip().startswith(CERCA):
        linhas = linhas[1:]
    if linhas and linhas[-1].strip().startswith(CERCA):
        linhas = linhas[:-1]
    return "\n".join(linhas).strip()


#: `finishReason` que significam resposta INCOMPLETA, não inválida.
_MOTIVOS_INCOMPLETOS = {
    "MAX_TOKENS": "a resposta excedeu o limite de tokens e foi truncada",
    "SAFETY": "a resposta foi bloqueada por políticas de segurança",
    "RECITATION": "a resposta foi bloqueada por recitação de conteúdo",
    "PROHIBITED_CONTENT": "a resposta foi bloqueada por conteúdo proibido",
}


def _diagnosticar_resposta(dados: Any) -> str | None:
    """Motivo pelo qual a resposta NÃO pode ser usada, ou None se pode.

    Roda ANTES da extração de texto. Distingue três situações que antes caíam
    todas no mesmo "resposta inválida":

      - requisição bloqueada (`promptFeedback.blockReason`);
      - resposta truncada ou filtrada (`finishReason` != STOP);
      - resposta sem candidatos.

    A distinção importa: truncamento por MAX_TOKENS pede limite maior, bloqueio
    de segurança pede ajuste de conteúdo, e ausência de candidato é falha do
    provedor. Tratar os três como "JSON inválido" esconde a causa.
    """
    if not isinstance(dados, dict):
        return "resposta do provedor nao e objeto JSON"

    feedback = dados.get("promptFeedback")
    if isinstance(feedback, dict):
        bloqueio = feedback.get("blockReason")
        if bloqueio:
            return f"requisicao bloqueada pelo provedor ({bloqueio})"

    candidatos = dados.get("candidates")
    if not isinstance(candidatos, list) or not candidatos:
        return "resposta sem candidatos"

    primeiro = candidatos[0]
    if not isinstance(primeiro, dict):
        return "candidato em formato inesperado"

    motivo = primeiro.get("finishReason")
    if isinstance(motivo, str) and motivo and motivo != "STOP":
        explicacao = _MOTIVOS_INCOMPLETOS.get(motivo, f"motivo {motivo}")
        return f"resposta incompleta: {explicacao}"

    return None


def _extrair_texto(dados: Any) -> str:
    """Concatena as partes de texto do primeiro candidato.

    FILTRA `part.thought`: o gemini-2.5 é um modelo de raciocínio e pode emitir
    partes marcadas como pensamento interno. Elas não fazem parte da resposta e,
    se concatenadas, misturam prosa ao JSON — o parse falha.

    O SignalMesh já fazia esse filtro. Sua ausência aqui é a explicação mais
    provável para a primeira chamada real ter devolvido 36 tokens de saída sem
    JSON válido.
    """
    if not isinstance(dados, dict):
        return ""
    candidatos = dados.get("candidates")
    if not isinstance(candidatos, list) or not candidatos:
        return ""
    primeiro = candidatos[0]
    if not isinstance(primeiro, dict):
        return ""
    conteudo = primeiro.get("content")
    if not isinstance(conteudo, dict):
        return ""
    partes = conteudo.get("parts")
    if not isinstance(partes, list):
        return ""

    pedacos: list[str] = []
    for parte in partes:
        if not isinstance(parte, dict):
            continue
        # Parte de raciocínio interno: não é resposta.
        if parte.get("thought") is True:
            continue
        texto = parte.get("text")
        if isinstance(texto, str):
            pedacos.append(texto)
    return "".join(pedacos).strip()


def _extrair_uso(dados: Any) -> tuple[int, int]:
    """(tokens_entrada, tokens_saida) de `usageMetadata`."""
    if not isinstance(dados, dict):
        return 0, 0
    uso = dados.get("usageMetadata")
    if not isinstance(uso, dict):
        return 0, 0
    entrada = uso.get("promptTokenCount", 0)
    saida = uso.get("candidatesTokenCount", 0)
    try:
        return int(entrada), int(saida)
    except (TypeError, ValueError):
        return 0, 0


def dumps_compacto(valor: Any) -> str:
    """Serializa para JSON compacto — economiza tokens de entrada."""
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":"), default=str)
