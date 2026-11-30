"""Extensão do cliente Gemini para function calling.

## Por que um método novo, e não outro cliente

O `GeminiCliente` já resolve autenticação, retry, circuit breaker, timeout,
extração de tokens e limpeza de segredo. Duplicar isso para o Copilot criaria
dois caminhos de configuração — e dois lugares onde a chave pode vazar.

A extensão adiciona `gerar_com_tools`, que usa **o mesmo** `_post`,
**o mesmo** circuit breaker e **o mesmo** tratamento de erro. A única diferença
é o payload: `tools` + histórico de turnos, e a leitura de `functionCall` na
resposta.

## Protocolo

A Gemini REST v1beta usa:

```
tools: [{ functionDeclarations: [{ name, description, parameters }] }]
```

Na resposta, o modelo devolve em vez de texto:

```
content.parts[0].functionCall = { name, args }
```

O turno seguinte precisa devolver o resultado como:

```
role: "function", parts: [{ functionResponse: { name, response: {...} } }]
```

O retorno usa `role: "user"` — a API aceita apenas `user` e `model`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from app.infrastructure.gemini import (
    GeminiCliente,
    _diagnosticar_resposta,
    _extrair_texto,
    _extrair_uso,
    _limpar_segredo,
    _strip_code_fence,
)

__all__ = ["ChamadaFerramenta", "RespostaComTools", "gerar_com_tools"]


@dataclass(frozen=True)
class ChamadaFerramenta:
    """Uma solicitação de ferramenta feita pelo modelo.

    ## Por que guardamos a PART original

    O Gemini 3 exige `thoughtSignature` de volta no turno seguinte. Ela
    acompanha a `functionCall`, mas **no nível da part** — irmã de
    `functionCall`, não dentro dele:

        {"functionCall": {...}, "thoughtSignature": "<opaca>"}

    Reconstruir a part apenas com `name`/`args` descarta a assinatura, e a
    API responde:

        HTTP 400 — Function call is missing a thought_signature

    Por isso guardamos `parte_original` e a reenviamos **verbatim**. A
    assinatura é opaca: não decodificamos, truncamos nem alteramos.
    """

    nome: str
    argumentos: dict[str, Any]
    #: `functionCall.id` quando presente (Gemini 3 envia; usado na correlação).
    id_chamada: str | None = None
    #: `thoughtSignature` da part. Obrigatória no Gemini 3.
    thought_signature: str | None = None
    #: A part COMPLETA recebida, reenviada sem reconstrução.
    parte_original: dict[str, Any] | None = None


@dataclass(frozen=True)
class RespostaComTools:
    """Resultado de um turno com tools.

    Ou há texto final (`texto`), ou há uma ou mais chamadas (`chamadas`).
    Nunca ambos — mas o código trata os dois para não depender da garantia.
    """

    estado: str
    detalhe: str = ""
    texto: str = ""
    chamadas: list[ChamadaFerramenta] = field(default_factory=list)
    tokens_entrada: int = 0
    tokens_saida: int = 0
    latencia_ms: int = 0
    http_status: int | None = None

    @property
    def ok(self) -> bool:
        return self.estado == "OK"


def gerar_com_tools(
    cliente: GeminiCliente,
    *,
    prompt_sistema: str,
    historico: list[dict[str, Any]],
    declaracoes: list[dict[str, Any]],
    max_tokens_saida: int | None = None,
) -> RespostaComTools:
    """Executa um turno com function calling.

    `historico` é a lista de turnos já formatados no protocolo da API
    (`role`/`parts`). O orquestrador monta os turnos `model` e `function`
    conforme executa as ferramentas.

    Reutiliza o transporte, o timeout, o circuit breaker e o tratamento de erro
    do cliente — não abre um segundo caminho de configuração.

    `max_tokens_saida` é o orçamento da RESPOSTA do turno. Não confundir com
    `MAX_TURNOS`/`MAX_FERRAMENTAS_POR_TURNO` do orquestrador: aqueles limitam
    quantas idas ao provedor e quantas ferramentas executar; este limita o
    tamanho do texto/JSON que o modelo devolve em cada ida.
    """
    if not cliente.configurado:
        return RespostaComTools(
            estado="NAO_CONFIGURADO",
            detalhe=(
                "FLEXCURTAIL_GEMINI_API_KEY ausente: nenhuma chamada foi feita. "
                "O motor de reconciliacao nao depende disto."
            ),
        )

    url = f"{cliente.base_url}/models/{cliente.modelo}:generateContent"

    corpo: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": prompt_sistema}]},
        "contents": historico,
        "tools": [{"functionDeclarations": declaracoes}],
        "generationConfig": {
            "temperature": cliente.temperatura,
            "maxOutputTokens": (
                max_tokens_saida
                if max_tokens_saida is not None
                else cliente.max_tokens_saida
            ),
        },
    }

    # Reaproveita o breaker do cliente.
    try:
        cliente._verificar_circuito()  # noqa: SLF001
    except Exception as exc:  # CircuitoAberto
        return RespostaComTools(estado="CIRCUITO_ABERTO", detalhe=str(exc))

    import time

    inicio = time.monotonic()
    status: int | None = None
    ultimo_erro = ""
    tentativas = int(cliente.max_tentativas or 1)

    for tentativa in range(1, tentativas + 1):
        try:
            if cliente._transporte is not None:  # noqa: SLF001
                resposta = cliente._transporte.post(  # noqa: SLF001
                    url,
                    headers={
                        "x-goog-api-key": cliente.api_key or "",
                        "Content-Type": "application/json",
                    },
                    json=corpo,
                    timeout=cliente.timeout,
                )
            else:
                import httpx

                with httpx.Client(timeout=cliente.timeout) as http:
                    resposta = http.post(
                        url,
                        headers={
                            "x-goog-api-key": cliente.api_key or "",
                            "Content-Type": "application/json",
                        },
                        json=corpo,
                    )
        except Exception as exc:  # noqa: BLE001
            ultimo_erro = _limpar_segredo(
                f"{type(exc).__name__}: {exc}", cliente.api_key or ""
            )
            if tentativa < tentativas:
                time.sleep(0.4 * tentativa)
                continue
            cliente._registrar_falha()  # noqa: SLF001
            return RespostaComTools(
                estado="FALHA_REDE",
                detalhe=ultimo_erro,
                latencia_ms=int((time.monotonic() - inicio) * 1000),
            )

        status = int(resposta.status_code)

        if status == 429:
            cliente._registrar_falha()  # noqa: SLF001
            return RespostaComTools(
                estado="QUOTA_EXCEDIDA",
                detalhe="Gemini respondeu 429: cota ou taxa excedida.",
                http_status=status,
                latencia_ms=int((time.monotonic() - inicio) * 1000),
            )

        if 500 <= status < 600:
            ultimo_erro = f"Gemini respondeu {status}"
            if tentativa < tentativas:
                time.sleep(0.6 * tentativa)
                continue
            cliente._registrar_falha()  # noqa: SLF001
            return RespostaComTools(
                estado="FALHA_PROVEDOR",
                detalhe=ultimo_erro,
                http_status=status,
                latencia_ms=int((time.monotonic() - inicio) * 1000),
            )

        if status >= 400:
            corpo_erro = _limpar_segredo(
                (resposta.text or "")[:300], cliente.api_key or ""
            )
            cliente._registrar_falha()  # noqa: SLF001
            return RespostaComTools(
                estado="FALHA_PROVEDOR",
                detalhe=f"Gemini respondeu {status}: {corpo_erro}",
                http_status=status,
                latencia_ms=int((time.monotonic() - inicio) * 1000),
            )

        try:
            dados = resposta.json()
        except ValueError:
            cliente._registrar_falha()  # noqa: SLF001
            return RespostaComTools(
                estado="RESPOSTA_INVALIDA",
                detalhe="resposta nao e JSON",
                http_status=status,
                latencia_ms=int((time.monotonic() - inicio) * 1000),
            )

        entrada, saida = _extrair_uso(dados)

        problema = _diagnosticar_resposta(dados)
        if problema:
            cliente._registrar_falha()  # noqa: SLF001
            return RespostaComTools(
                estado="RESPOSTA_INVALIDA",
                detalhe=problema,
                tokens_entrada=entrada,
                tokens_saida=saida,
                http_status=status,
                latencia_ms=int((time.monotonic() - inicio) * 1000),
            )

        chamadas = _extrair_chamadas(dados)
        texto = _strip_code_fence(_extrair_texto(dados))

        cliente._registrar_sucesso()  # noqa: SLF001
        return RespostaComTools(
            estado="OK",
            detalhe="",
            texto=texto,
            chamadas=chamadas,
            tokens_entrada=entrada,
            tokens_saida=saida,
            http_status=status,
            latencia_ms=int((time.monotonic() - inicio) * 1000),
        )

    cliente._registrar_falha()  # noqa: SLF001
    return RespostaComTools(
        estado="FALHA_PROVEDOR",
        detalhe=ultimo_erro or "esgotou tentativas",
        http_status=status,
        latencia_ms=int((time.monotonic() - inicio) * 1000),
    )


def _extrair_chamadas(dados: Any) -> list[ChamadaFerramenta]:
    """Extrai `functionCall` das partes do primeiro candidato.

    Um turno pode pedir várias ferramentas; devolvemos todas.
    """
    if not isinstance(dados, dict):
        return []
    candidatos = dados.get("candidates")
    if not isinstance(candidatos, list) or not candidatos:
        return []
    primeiro = candidatos[0]
    if not isinstance(primeiro, dict):
        return []
    conteudo = primeiro.get("content")
    if not isinstance(conteudo, dict):
        return []
    partes = conteudo.get("parts")
    if not isinstance(partes, list):
        return []

    saida: list[ChamadaFerramenta] = []
    for parte in partes:
        if not isinstance(parte, dict):
            continue
        chamada = parte.get("functionCall")
        if not isinstance(chamada, dict):
            continue
        nome = chamada.get("name")
        if not isinstance(nome, str) or not nome.strip():
            continue
        args = chamada.get("args")

        # `thoughtSignature` fica na PART, ao lado de `functionCall` — não
        # dentro dele. Ver docs oficiais (thought-signatures): a assinatura
        # acompanha a parte e deve voltar intacta no turno seguinte.
        assinatura = parte.get("thoughtSignature")
        id_chamada = chamada.get("id")

        saida.append(
            ChamadaFerramenta(
                nome=nome.strip(),
                argumentos=args if isinstance(args, dict) else {},
                id_chamada=id_chamada if isinstance(id_chamada, str) else None,
                thought_signature=(
                    assinatura if isinstance(assinatura, str) else None
                ),
                # Cópia rasa da part original: reenviamos exatamente o que
                # veio, para não perder campos que não conhecemos.
                parte_original=dict(parte),
            )
        )
    return saida


def turno_modelo(resposta: RespostaComTools) -> dict[str, Any]:
    """Formata o turno `model` que pediu ferramentas.

    ## Correção do thought_signature (29/11)

    A versão anterior reconstruía a part com apenas `name` e `args`:

        {"functionCall": {"name": ..., "args": ...}}

    Isso **descartava o `thoughtSignature`**, e a API rejeitava o turno
    seguinte com HTTP 400:

        Function call is missing a thought_signature in functionCall parts.

    A doc oficial é explícita: *"you must return the thought signatures from
    previous responses in your subsequent requests"*.

    Agora reenviamos a **part original inteira**, sem reconstrução. Isso
    preserva:

    - `functionCall` (`name`, `args`, `id`)
    - `thoughtSignature` (opaca — nunca tocada)
    - qualquer campo futuro que a API adicione

    ## Chamadas paralelas

    Em chamadas paralelas, **só a primeira part tem `thoughtSignature`**. As
    demais vêm sem. Reenviar a part original preserva isso naturalmente — não
    fabricamos assinatura para as outras.

    ## Fallback

    Se `parte_original` estiver ausente (resposta construída manualmente em
    teste), reconstruímos de `nome`/`args`. Nesse caso não há assinatura, e a
    API só aceitaria se o modelo não a exigir.
    """
    partes: list[dict[str, Any]] = []
    for c in resposta.chamadas:
        if c.parte_original is not None:
            # Reenvio VERBATIM: é o que preserva a assinatura.
            partes.append(dict(c.parte_original))
        else:
            partes.append(
                {"functionCall": {"name": c.nome, "args": c.argumentos}}
            )
    return {"role": "model", "parts": partes}


def turno_funcao(nome: str, resultado: dict[str, Any]) -> dict[str, Any]:
    """Formata o turno de RETORNO da ferramenta.

    ## Correção do protocolo (29/11) — validação real

    A versão anterior usava `role: "function"`. A API rejeitou com HTTP 400:

        Role 'function' is not supported. Please use a valid role: user, model.

    Eu havia afirmado que `role: "function"` era obrigatório. **Estava errado.**
    A Gemini REST v1beta aceita apenas `user` e `model`; o `functionResponse`
    vai dentro de um turno `user`.

    O formato correto é:

        {"role": "user", "parts": [{"functionResponse": {"name": ..., "response": ...}}]}

    O par `functionCall` (turno `model`) + `functionResponse` (turno `user`)
    é o que a API entende como ciclo de ferramenta.

    O nome em `functionResponse.name` deve ser **idêntico** ao do
    `functionCall.name`, senão a API não correlaciona a resposta com a chamada.
    """
    return {
        "role": "user",
        "parts": [
            {
                "functionResponse": {
                    "name": nome,
                    "response": resultado,
                }
            }
        ],
    }


def serializar_para_log(valor: Any) -> str:
    """JSON compacto para log — nunca inclui credencial."""
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":"), default=str)
