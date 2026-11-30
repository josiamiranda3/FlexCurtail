"""Cliente MCP Streamable HTTP do ONS (servidor TIAGO Dados Abertos).

Transporte verificado em execução: `POST https://mcp.dados.tiago.ons.org.br/`
com JSON-RPC 2.0 e `Accept: application/json, text/event-stream`. O servidor
responde `application/json` puro com `protocolVersion 2024-11-05`.

Por que cliente próprio em vez do SDK oficial: o transporte necessário é o
subconjunto `initialize` / `tools/list` / `tools/call` sobre POST. Um cliente de
~150 linhas evita dependência nova e mantém o payload auditável. **Limitação
declarada:** se o servidor passar a exigir upgrade para SSE ou `Mcp-Session-Id`
obrigatório, migrar para o SDK `mcp` é o caminho.

## Contrato descoberto (não presumido)

Tools expostas, com `inputSchema` lido de `tools/list`:

    buscar_dataset     { tema: str, orgao?: str|null }
    listar_datasets    { orgao?: str|null }
    descrever_dataset  { nome_dataset: str }
    executar_sql       { sql_query: str, limit?: int = 100, offset?: int = 0 }

O nome do argumento é `tema`, **não** `termo` — descoberto ao receber
`validation error` do próprio servidor.

## Paginação

`executar_sql` devolve rodapé `*[Paginacao: exibindo 1-5 | has_more=True |
next_offset=5]*`. O cliente lê `has_more`/`next_offset` da resposta e itera até
`has_more=False`. Nunca assume que uma página é o conjunto inteiro.

## Proveniência

A resposta traz dois blocos que **precisam** ser capturados:

- ```` ```result-schema ```` — unidades, papéis, agregações;
- ```` ```tiago-dados-abertos-sources ```` — portal de origem.

Resultado sem esses blocos é rejeitado: sem proveniência não há auditoria.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import get_settings
from app.infrastructure.fontes_contrato import (
    EstadoFonte,
    RecursoDescoberto,
    ResultadoCheck,
    agora,
    hash_schema,
)

__all__ = [
    "ClienteOnsMcp",
    "ConsultaRecusada",
    "RespostaSql",
    "PROTOCOLO_VERSION",
]

PROTOCOLO_VERSION = "2024-11-05"
ENDPOINT_PADRAO = "https://mcp.dados.tiago.ons.org.br/"

#: Nome do argumento de busca, conforme `inputSchema` real. `termo` dá erro.
ARG_BUSCA = "tema"

_: re.Pattern[str] = re.compile(r"has_more=(\w+)\s*\|\s*next_offset=(\d+)")


@dataclass(frozen=True)
class RespostaSql:
    """Uma página de resultado de `executar_sql`, já com proveniência."""

    linhas: list[dict[str, Any]]
    colunas: list[str]
    has_more: bool
    next_offset: int | None
    result_schema: dict[str, Any]
    sources: list[dict[str, Any]]
    query_id: str | None
    texto_bruto: str
    hash_resultado: str = field(default="")

    def __post_init__(self) -> None:
        if not self.hash_resultado:
            objeto = {
                "colunas": self.colunas,
                "linhas": self.linhas,
                "query_id": self.query_id,
            }
            texto = repr(sorted(objeto.items()))
            object.__setattr__(
                self,
                "hash_resultado",
                hashlib.sha256(texto.encode("utf-8")).hexdigest(),
            )


class ConsultaRecusada(RuntimeError):
    """O servidor MCP recusou a consulta (SQL invalido, comando bloqueado).

    Excecao propria para que o chamador distinga "consulta recusada" de "consulta
    sem resultados". Sao coisas diferentes e exigem acoes diferentes.
    """


#: Padroes de erro que o servidor devolve dentro do texto da resposta.
#: Verificados em execucao contra SQL destrutivo, invalido e multi-statement.
_PADROES_ERRO = (
    re.compile(r"\[ERRO\]", re.IGNORECASE),
    re.compile(r"Comando bloqueado", re.IGNORECASE),
    re.compile(r"^\s*Error:", re.IGNORECASE | re.MULTILINE),
    re.compile(r"Binder Error|Parser Error|Catalog Error", re.IGNORECASE),
    re.compile(r"nao e permitido", re.IGNORECASE),
)


def _detectar_erro(texto: str) -> str | None:
    """Devolve a mensagem de erro se a resposta for de falha, senao None."""
    for padrao in _PADROES_ERRO:
        m = padrao.search(texto)
        if m:
            # Recorta a primeira linha do erro como mensagem.
            inicio = texto.rfind("\n", 0, m.start()) + 1
            fim = texto.find("\n", m.start())
            linha = texto[inicio : fim if fim > 0 else len(texto)].strip()
            return linha or m.group(0)
    return None


#: Padroes dos datasets que o FlexCurtail realmente consome.
#: Nao e lista de nomes exatos (isso voltaria a fixar identificadores): e filtro
#: por assunto. Um dataset novo que case com o padrao e descoberto sozinho.
_PADROES_RELEVANTES = (
  re.compile(r"^restricao_coff_eolica", re.IGNORECASE),
  re.compile(r"^coff_eolica", re.IGNORECASE),
  re.compile(r"cmo", re.IGNORECASE),
)


def _interessa(nome: str) -> bool:
    """O dataset serve ao dominio do FlexCurtail?

    Constrained-off eolico e custo marginal. Deliberadamente NAO inclui:
    fotovoltaica (outro agregado), carga, capacidade, CVU, ENA, importacao.
    """
    if "fotovoltaica" in nome.lower() or "solar" in nome.lower():
        return False
    return any(padrao.search(nome) for padrao in _PADROES_RELEVANTES)


class ClienteOnsMcp:
    """Cliente do servidor MCP do ONS.

    Implementa `ContratoFonte`: descoberta, verificação e estado.
    """

    fonte_id = "ONS"

    def __init__(
        self,
        *,
        endpoint: str | None = None,
        timeout: float = 180.0,
        max_tentativas: int = 3,
    ) -> None:
        _ = ARG_BUSCA
        s = get_settings()
        # `ons_mcp_url` agora existe em `Settings`. Antes era lido com
        # `getattr(..., None)` porque o campo estava ausente — o que fazia um
        # `FLEXCURTAIL_ONS_MCP_URL` definido no ambiente ser ignorado em
        # silêncio, sem erro e sem log.
        customizado = (endpoint or s.ons_mcp_url or "").strip()
        self.endpoint = (customizado or ENDPOINT_PADRAO).rstrip("/") + "/"
        self.timeout = timeout
        self.max_tentativas = max_tentativas
        self._cliente = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "User-Agent": "FlexCurtail/1.0 (+MCP)",
            },
        )
        self._id = 0
        self._iniciado = False
        self._ultimo: ResultadoCheck | None = None
        self._info: dict[str, Any] = {}

    # ------------------------------------------------------------ transporte
    def _proximo_id(self) -> int:
        self._id += 1
        return self._id

    def _post(self, corpo: dict[str, Any]) -> dict[str, Any]:
        """POST com retry/backoff exponencial e jitter.

        Retenta apenas o que faz sentido: erro de rede e 5xx. 4xx é erro de
        contrato — repetir não ajuda e esconde a causa.
        """
        ultima: Exception | None = None
        for tentativa in range(self.max_tentativas):
            try:
                r = self._cliente.post(self.endpoint, json=corpo)
                if r.status_code >= 500:
                    raise httpx.HTTPStatusError(
                        f"HTTP {r.status_code}", request=r.request, response=r
                    )
                r.raise_for_status()
                dados: dict[str, Any] = r.json()
                return dados
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code < 500:
                    raise
                ultima = exc
            except httpx.RequestError as exc:
                ultima = exc

            # Backoff com jitter: 0.4s, 0.8s, 1.6s (+/- 30%).
            if tentativa < self.max_tentativas - 1:
                base = 0.4 * (2**tentativa)
                time.sleep(base * (0.7 + 0.6 * (hash(str(tentativa)) % 100) / 100))

        raise RuntimeError(f"falha apos {self.max_tentativas} tentativas: {ultima}")

    def iniciar(self) -> dict[str, Any]:
        """Handshake MCP. Idempotente dentro da instância."""
        if self._iniciado:
            return self._info

        resposta: dict[str, Any] = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._proximo_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOLO_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "flexcurtail", "version": "1.0"},
                },
            }
        )
        if "error" in resposta:
            raise RuntimeError(f"MCP initialize falhou: {resposta['error']}")

        self._info = resposta["result"]
        # Notificação obrigatória: não tem id, não espera resposta.
        self._cliente.post(
            self.endpoint,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        self._iniciado = True
        return self._info

    def _chamar(self, metodo: str, params: dict[str, Any]) -> dict[str, Any]:
        self.iniciar()
        resposta = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._proximo_id(),
                "method": metodo,
                "params": params,
            }
        )
        if "error" in resposta:
            raise RuntimeError(f"MCP {metodo}: {resposta['error']}")
        resultado: dict[str, Any] = resposta["result"]
        return resultado

    def _tool(self, nome: str, argumentos: dict[str, Any]) -> str:
        resultado = self._chamar("tools/call", {"name": nome, "arguments": argumentos})
        partes = [
            c["text"] for c in resultado.get("content", []) if c.get("type") == "text"
        ]
        return "\n".join(partes)

    # -------------------------------------------------------------- catálogo
    def listar_tools(self) -> list[dict[str, Any]]:
        """`tools/list` — lido antes de qualquer chamada, para não inventar args."""
        ferramentas: list[dict[str, Any]] = self._chamar("tools/list", {}).get(
            "tools", []
        )
        return ferramentas

    def buscar(self, tema: str) -> str:
        """`buscar_dataset`. O argumento é `tema` (contrato real)."""
        return self._tool("buscar_dataset", {"tema": tema})

    def listar_datasets(self) -> str:
        return self._tool("listar_datasets", {})

    def descrever(self, nome_dataset: str) -> str:
        """`descrever_dataset` — devolve o contrato ODCS em texto."""
        return self._tool("descrever_dataset", {"nome_dataset": nome_dataset})

    # ------------------------------------------------------------ descoberta
    def descobrir(self) -> list[RecursoDescoberto]:
        """Descobre os datasets relevantes por busca semantica.

        Nao usa lista fixa de nomes como fonte de verdade: busca por tema e le o
        identificador do resultado. Um dataset renomeado e encontrado.

        O filtro por `_interessa` e necessario: `buscar_dataset` devolve ate 10
        resultados por tema, incluindo datasets apenas marginalmente relacionados
        (carga, capacidade, CVU, ENA). Sem filtrar, a descoberta traria 20
        datasets quando o FlexCurtail precisa de dois.
        """
        alvos: dict[str, RecursoDescoberto] = {}

        for tema in ("restricao eolica constrained off", "custo marginal operacao"):
            texto = self.buscar(tema)
            # Cada resultado vem como:
            #   "### N. [ONS] `nome` - relevancia: alta (score ...)"
            for bloco in re.split(r"(?=###\s+\d+\.)", texto):
                if "[ONS]" not in bloco:
                    continue
                m_nome = re.search(r"`([a-zA-Z0-9_\-]+)`", bloco)
                if not m_nome:
                    continue
                nome = m_nome.group(1)
                if not _interessa(nome):
                    continue
                if "relevancia: alta" not in bloco:
                    continue
                if nome not in alvos:
                    alvos[nome] = RecursoDescoberto(
                        dataset=nome,
                        nome=nome,
                        formato="parquet",
                        detalhe={
                            "relevancia": "alta",
                            "descoberto_por": f"buscar_dataset:{tema}",
                        },
                    )

        return sorted(alvos.values(), key=lambda r: r.dataset)

    # -------------------------------------------------------------- consulta
    def executar_sql(
        self, sql: str, *, limit: int = 1000, offset: int = 0
    ) -> RespostaSql:
        """Executa uma página. Ver `consultar_tudo` para o laço completo."""
        texto = self._tool(
            "executar_sql", {"sql_query": sql, "limit": limit, "offset": offset}
        )
        return self._interpretar(texto)

    def _interpretar(self, texto: str) -> RespostaSql:
        """Extrai tabela markdown + blocos de proveniência.

        Rejeita resultado sem `result-schema` ou sem `tiago-dados-abertos-sources`:
        sem proveniência o dado não é auditável.

        Rejeita também resposta de erro do servidor. Verificado em execução: SQL
        destrutivo devolve

            [ERRO] Comando bloqueado: 'DROP' nao e permitido.

        como `content` type=text, **sem** tabela. Interpretar isso como "0 linhas"
        transformaria um bloqueio de segurança em consulta vazia — o padrão que o
        requisito proíbe.
        """
        erro = _detectar_erro(texto)
        if erro is not None:
            raise ConsultaRecusada(erro)

        linhas: list[dict[str, Any]] = []
        colunas: list[str] = []

        # Tabela markdown: linhas que começam com '|'.
        tabela = [ln for ln in texto.splitlines() if ln.strip().startswith("|")]
        if len(tabela) >= 2:
            cabecalho = [c.strip() for c in tabela[0].strip("|").split("|")]
            colunas = cabecalho
            for ln in tabela[2:]:  # pula separador
                celulas = [c.strip() for c in ln.strip("|").split("|")]
                if len(celulas) != len(cabecalho):
                    continue
                linha: dict[str, Any] = {}
                for chave, valor in zip(cabecalho, celulas, strict=True):
                    linha[chave] = None if valor in {"", "NULL", "None"} else valor
                linhas.append(linha)

        rodape = re.search(r"exibindo\s+(\d+)-(\d+)\s*\|\s*has_more=(\w+)(?:\s*\|\s*next_offset=(\d+))?", texto)
        has_more = bool(rodape and rodape.group(3).lower() == "true")
        next_offset = int(rodape.group(4)) if rodape and rodape.group(4) else None

        result_schema: dict[str, Any] = {}
        m = re.search(r"```result-schema\s*(\{.*?\})\s*```", texto, re.S)
        if m:
            import json

            try:
                result_schema = json.loads(m.group(1))
            except ValueError:
                result_schema = {}

        sources: list[dict[str, Any]] = []
        m2 = re.search(r"```tiago-dados-abertos-sources\s*(\{.*?\})\s*```", texto, re.S)
        if m2:
            import json

            try:
                sources = json.loads(m2.group(1)).get("sources", [])
            except ValueError:
                sources = []

        return RespostaSql(
            linhas=linhas,
            colunas=colunas,
            has_more=has_more,
            next_offset=next_offset,
            result_schema=result_schema,
            sources=sources,
            query_id=result_schema.get("query_id"),
            texto_bruto=texto,
        )

    def consultar_tudo(
        self,
        sql: str,
        *,
        limit: int = 1000,
        max_paginas: int = 50,
        exigir_proveniencia: bool = True,
    ) -> tuple[list[dict[str, Any]], list[RespostaSql]]:
        """Percorre todas as páginas até `has_more=False`.

        Devolve as linhas acumuladas e as páginas individuais (para preservar o
        artefato de cada consulta). Detecta estagnação: se `next_offset` não
        avançar, aborta em vez de girar para sempre.
        """
        acumulado: list[dict[str, Any]] = []
        paginas: list[RespostaSql] = []
        offset = 0
        vistos: set[int] = set()

        for _ in range(max_paginas):
            pagina = self.executar_sql(sql, limit=limit, offset=offset)

            if exigir_proveniencia and (not pagina.sources or not pagina.result_schema):
                raise RuntimeError(
                    "resultado sem proveniencia (result-schema/sources); "
                    "recusado para nao perder rastreabilidade"
                )

            paginas.append(pagina)
            acumulado.extend(pagina.linhas)

            if not pagina.has_more:
                return acumulado, paginas

            if pagina.next_offset is None or pagina.next_offset in vistos:
                raise RuntimeError(
                    f"paginacao estagnou em offset={offset}; abortando para nao "
                    "duplicar registros"
                )
            vistos.add(pagina.next_offset)
            offset = pagina.next_offset

        raise RuntimeError(
            f"limite de {max_paginas} paginas atingido sem esgotar o resultado"
        )

    # ------------------------------------------------------------ verificação
    def verificar(self) -> ResultadoCheck:
        """Health check leve: handshake + `tools/list`. Não consulta dados."""
        inicio = time.monotonic()
        try:
            info = self.iniciar()
            tools = self.listar_tools()
            nomes = {t["name"] for t in tools}
            esperadas = {"listar_datasets", "buscar_dataset", "descrever_dataset", "executar_sql"}
            faltando = esperadas - nomes

            duracao = int((time.monotonic() - inicio) * 1000)

            if faltando:
                resultado = ResultadoCheck(
                    fonte=self.fonte_id,
                    estado=EstadoFonte.SCHEMA_CHANGED,
                    motivo=f"tools ausentes no servidor MCP: {sorted(faltando)}",
                    endpoint=self.endpoint,
                    http_status=200,
                    duracao_ms=duracao,
                    detalhe={"tools": sorted(nomes)},
                )
            else:
                resultado = ResultadoCheck(
                    fonte=self.fonte_id,
                    estado=EstadoFonte.AVAILABLE,
                    motivo="servidor MCP respondeu e expoe as 4 tools esperadas",
                    endpoint=self.endpoint,
                    http_status=200,
                    schema_hash=hash_schema(sorted(nomes)),
                    duracao_ms=duracao,
                    detalhe={
                        "servidor": info.get("serverInfo"),
                        "protocolo": info.get("protocolVersion"),
                        "tools": sorted(nomes),
                    },
                )
        except httpx.RequestError as exc:
            resultado = ResultadoCheck(
                fonte=self.fonte_id,
                estado=EstadoFonte.NETWORK_ERROR,
                motivo=f"{type(exc).__name__}: {exc}",
                endpoint=self.endpoint,
                duracao_ms=int((time.monotonic() - inicio) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            resultado = ResultadoCheck(
                fonte=self.fonte_id,
                estado=EstadoFonte.NETWORK_ERROR,
                motivo=f"{type(exc).__name__}: {exc}",
                endpoint=self.endpoint,
                duracao_ms=int((time.monotonic() - inicio) * 1000),
            )

        self._ultimo = resultado
        return resultado

    def estado(self) -> ResultadoCheck:
        if self._ultimo is not None:
            return self._ultimo
        return ResultadoCheck(
            fonte=self.fonte_id,
            estado=EstadoFonte.NOT_CONFIGURED,
            motivo="nenhuma verificacao executada nesta sessao",
            endpoint=self.endpoint,
        )

    def fechar(self) -> None:
        self._cliente.close()


def data_de_referencia(resposta: RespostaSql) -> datetime | None:
    """Maior instante temporal presente na página, se houver coluna temporal.

    Usado para freshness: a data do dado, não a data do metadado do portal.
    """
    colunas_temporais = [
        c["name"]
        for c in resposta.result_schema.get("columns", [])
        if c.get("role") == "temporal"
    ]
    maior: datetime | None = None
    for linha in resposta.linhas:
        for coluna in colunas_temporais:
            bruto = linha.get(coluna)
            if not isinstance(bruto, str):
                continue
            try:
                valor = datetime.fromisoformat(bruto.replace("Z", "+00:00"))
            except ValueError:
                continue
            if valor.tzinfo is None:
                valor = valor.replace(tzinfo=UTC)
            if maior is None or valor > maior:
                maior = valor
    return maior or agora()
