"""Coleta complementar de conteúdo público via Firecrawl.

## O que este módulo É e o que NÃO É

**É** um serviço de coleta de páginas públicas **não tabulares** — documentação,
notas técnicas, comunicados — com proveniência preservada.

**NÃO É** fonte de dados do produto:

- Não substitui ONS MCP nem CCEE CKAN.
- Não produz CMO nem PLD.
- Não ingere automaticamente na reconciliação.
- Não é tratado como confiável.

## Quarentena

Todo conteúdo coletado entra em **quarentena explícita**:

- `confiavel = False` no objeto de resultado, sempre.
- O conteúdo é **dado**, nunca instrução executável.
- Não há função que escreva conteúdo coletado em tabela de domínio.
- Misturar com dado oficial é impossível por construção: não há caminho.

## Endpoint oficial

`POST https://api.firecrawl.dev/v2/scrape` (v2 é a versão atual).

Payload: `{"url": ..., "formats": [...]}`. Resposta traz `data.markdown`.

O endpoint v1 ainda responde, mas v2 é o documentado. O código registra a
versão usada para que a proveniência seja reproduzível.

Referência: <https://docs.firecrawl.dev/api-reference/endpoint/scrape>
"""

from __future__ import annotations

import hashlib
import ipaddress
import socket
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings

__all__ = [
    "FirecrawlCliente",
    "ResultadoColetaPublica",
    "EstadoColeta",
    "ORIGEM_CONTEUDO_EXTERNO",
    "url_publica_valida",
]

#: Versão da API usada. v2 é a documentada atualmente.
VERSAO_API = "v2"
FIRECRAWL_URL = f"https://api.firecrawl.dev/{VERSAO_API}/scrape"
#: Endpoint de BUSCA. Diferente de `scrape`: recebe termo, devolve candidatos.
FIRECRAWL_URL_BUSCA = f"https://api.firecrawl.dev/{VERSAO_API}/search"

TIMEOUT_PADRAO = 45.0
MAX_TENTATIVAS = 2

#: Teto de resultados por busca. Cada candidato pode virar uma coleta — que é
#: a chamada que consome crédito. Buscar 20 e coletar 20 multiplicaria o custo.
MAX_RESULTADOS_BUSCA = 8

#: Consulta longa não melhora o resultado e aumenta o custo do provedor.
MAX_CARACTERES_CONSULTA = 400

#: Marcador de origem para qualquer conteúdo coletado. Deixar explícito e
#: obrigatório impede que se confunda com dado oficial da ONS ou da CCEE.
ORIGEM_CONTEUDO_EXTERNO = "FIRECRAWL_EXTERNO"

#: Tamanho máximo aceito. Evita consumir memória com página patológica.
MAX_BYTES_CONTEUDO = 2 * 1024 * 1024


class EstadoColeta(StrEnum):
    """Estados distintos. Falha nunca vira 'sem conteúdo' silencioso."""

    COLETADO = "COLETADO"
    NAO_CONFIGURADO = "NAO_CONFIGURADO"
    URL_INVALIDA = "URL_INVALIDA"
    FALHA_REDE = "FALHA_REDE"
    FALHA_PROVEDOR = "FALHA_PROVEDOR"
    LIMITE_EXCEDIDO = "LIMITE_EXCEDIDO"
    RESPOSTA_INVALIDA = "RESPOSTA_INVALIDA"
    CONTEUDO_GRANDE = "CONTEUDO_GRANDE"
    #: Busca sem candidatos. Distinto de falha: a consulta funcionou.
    VAZIO = "VAZIO"


def _ip_proibido(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str:
    """Classifica um IP. Devolve o motivo da proibição, ou string vazia.

    ## Por que usar a biblioteca padrão

    Comparação textual de IP é frágil: `127.0.0.1` é reconhecível, mas
    `0x7f000001`, `2130706433` e `::ffff:127.0.0.1` também levam ao loopback e
    passariam por um `startswith`. `ipaddress` normaliza e classifica por faixa
    real.

    ## O que cobre

    | Faixa | Atributo |
    |---|---|
    | Loopback (127/8, ::1) | `is_loopback` |
    | RFC 1918 (10/8, 172.16/12, 192.168/16) | `is_private` |
    | Link-local (169.254/16, fe80::/10) | `is_link_local` |
    | Unique-local IPv6 (fc00::/7) | `is_private` |
    | Multicast (224/4, ff00::/8) | `is_multicast` |
    | Não especificado (0.0.0.0, ::) | `is_unspecified` |
    | Reservado (0/8, 240/4, etc.) | `is_reserved` |

    IPv4 mapeado em IPv6 (`::ffff:127.0.0.1`) é desembrulhado por
    `ipv4_mapped` antes da classificação.
    """
    # IPv4 mapeado em IPv6: julgar pelo IPv4 real, não pelo envelope.
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    checagens = (
        (ip.is_unspecified, "endereco nao especificado"),
        (ip.is_loopback, "loopback"),
        (ip.is_link_local, "link-local"),
        (ip.is_multicast, "multicast"),
        (ip.is_private, "rede privada"),
        (ip.is_reserved, "endereco reservado"),
    )
    for condicao, motivo in checagens:
        if condicao:
            return motivo
    return ""


def _resolver_e_validar(host: str) -> tuple[bool, str]:
    """Resolve o hostname e valida **todos** os endereços retornados.

    ## Por que validar todos

    Um hostname público pode ter vários registros. Se um deles for privado,
    aceitar porque "o primeiro é público" deixa o destino ao sabor da ordem que
    o resolver devolver — e quem controla o DNS controla essa ordem.

    ## Limite conhecido

    Ver `url_publica_valida`: o DNS é resolvido aqui e novamente pelo Firecrawl.
    Se o registro mudar entre as duas resoluções (DNS rebinding), esta validação
    não detecta.
    """
    # Se já for um IP literal, não há DNS a resolver.
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None

    if literal is not None:
        motivo = _ip_proibido(literal)
        if motivo:
            return False, f"endereco {motivo} nao permitido: {host}"
        return True, ""

    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        return False, f"host nao resolve: {host} ({exc.strerror or 'falha de DNS'})"
    except (UnicodeError, OSError) as exc:
        return False, f"falha ao resolver {host}: {type(exc).__name__}"

    if not infos:
        return False, f"host sem enderecos: {host}"

    vistos: set[str] = set()
    for familia, _, _, _, sockaddr in infos:
        if familia not in (socket.AF_INET, socket.AF_INET6):
            continue
        bruto = str(sockaddr[0])
        vistos.add(bruto)
        try:
            ip = ipaddress.ip_address(bruto)
        except ValueError:
            return False, f"endereco invalido retornado por DNS: {bruto}"
        motivo = _ip_proibido(ip)
        if motivo:
            return False, (
                f"host {host} resolve para {motivo} ({bruto}) - nao permitido"
            )

    if not vistos:
        return False, f"host sem enderecos IP utilizaveis: {host}"

    return True, ""


def url_publica_valida(url: str) -> tuple[bool, str]:
    """A URL é pública e utilizável?

    ## Correção SSRF (29/11)

    A versão anterior usava lista fixa e `startswith("127.")`:

        internos = {"localhost", "127.0.0.1", "0.0.0.0", "::1", ...}
        if host in internos or host.startswith("127.") or host.endswith(".local"):

    Isso bloqueava loopback mas **aceitava** `10.0.0.0/8`, `172.16.0.0/12`,
    `192.168.0.0/16` e `169.254.0.0/16` — incluindo `169.254.169.254`, o
    endpoint de metadados de instância cloud.

    Agora a classificação usa `ipaddress`, e hostnames são resolvidos para
    validar **todos** os endereços retornados.

    ## Limite que este código NÃO cobre

    A requisição HTTP é feita pela **infraestrutura remota do Firecrawl**, não
    por este processo. Portanto:

    1. **DNS rebinding** — entre esta resolução e a do Firecrawl, o registro pode
       mudar. Não há como impedir localmente.
    2. **Redirecionamentos** — o Firecrawl segue o `Location` no servidor dele.
       Esta função só valida a URL inicial.
    3. **Controles do provedor** — o Firecrawl tem "Threat Protection", mas é
       **enterprise** e vem **desligada por padrão** (`Off (default) — no
       checks are performed`). Sem habilitar, o provedor não bloqueia destinos
       internos.

    Ver `docs/CORRECAO_SSRF_FIRECRAWL.md` para os controles compensatórios.
    """
    if not url or not isinstance(url, str):
        return False, "url vazia"

    try:
        partes = urlparse(url)
    except ValueError as exc:
        return False, f"url invalida: {exc}"

    if partes.scheme not in {"http", "https"}:
        return False, f"esquema nao permitido: {partes.scheme!r}"

    # Credenciais embutidas (`user:senha@host`) são vetor de confusão: parsers
    # diferentes leem hosts diferentes. Rejeitar é mais seguro que normalizar.
    if partes.username is not None or partes.password is not None:
        return False, "url com credenciais embutidas nao permitida"

    host = (partes.hostname or "").lower().strip()
    if not host:
        return False, "url sem host"

    # Porta fora de faixa ou malformada.
    try:
        porta = partes.port
    except ValueError:
        return False, "porta invalida"
    if porta is not None and not (1 <= porta <= 65535):
        return False, f"porta fora de faixa: {porta}"

    return _resolver_e_validar(host)


@dataclass(frozen=True)
class ResultadoColetaPublica:
    """Resultado de uma coleta. **Sempre** em quarentena."""

    estado: EstadoColeta
    detalhe: str
    url: str
    conteudo: str = ""
    hash_sha256: str = ""
    coletado_em: datetime = field(default_factory=lambda: datetime.now(UTC))
    http_status: int | None = None
    versao_api: str = VERSAO_API
    titulo: str | None = None
    bytes_conteudo: int = 0
    duracao_ms: int | None = None

    #: Marcações de segurança, sempre presentes e imutáveis.
    origem: str = ORIGEM_CONTEUDO_EXTERNO
    confiavel: bool = False
    pode_ingerir: bool = False

    @property
    def coletada(self) -> bool:
        return self.estado is EstadoColeta.COLETADO

    @property
    def configurada(self) -> bool:
        return self.estado is not EstadoColeta.NAO_CONFIGURADO

    def para_artefato_externo(self) -> dict[str, Any]:
        """Metadados de proveniência para registro separado.

        Devolve apenas metadados — **não** há função que persista isso em tabela
        de domínio. Quem chamar decide, e a marcação `origem` impede confusão.
        """
        return {
            "origem": self.origem,
            "url": self.url,
            "hash_sha256": self.hash_sha256,
            "coletado_em": self.coletado_em.isoformat(),
            "bytes": self.bytes_conteudo,
            "versao_api": self.versao_api,
            "confiavel": False,
            "pode_ingerir": False,
            "titulo": self.titulo,
        }


@dataclass
class CandidatoBusca:
    """Um resultado de busca. **Não** é conteúdo coletado.

    `confiavel` é sempre `False` e `pode_ingerir` nunca existe aqui: um
    candidato não passou por coleta, então não tem hash, nem conteúdo, nem
    proveniência verificada. Tratá-lo como dado seria o mesmo erro que tratar
    um snippet de buscador como fonte primária.
    """

    url: str
    titulo: str | None = None
    trecho: str = ""
    #: A URL passou na validação de segurança (http/https, host público).
    url_valida: bool = False

    confiavel: bool = False

    def para_artefato_externo(self) -> dict[str, Any]:
        """Representação serializável. Nunca marcada como confiável."""
        return {
            "origem": ORIGEM_CONTEUDO_EXTERNO,
            "url": self.url,
            "titulo": self.titulo,
            "trecho": self.trecho,
            "url_valida": self.url_valida,
            "confiavel": False,
            "pode_ingerir": False,
        }


@dataclass
class ResultadoBusca:
    """Resultado de uma busca por termo."""

    estado: EstadoColeta
    detalhe: str = ""
    consulta: str = ""
    resultados: list[CandidatoBusca] = field(default_factory=list)
    http_status: int | None = None
    duracao_ms: int = 0

    @property
    def encontrou(self) -> bool:
        return self.estado == EstadoColeta.COLETADO and bool(self.resultados)


@dataclass
class FirecrawlCliente:
    """Cliente do Firecrawl. Transporte injetável para testes."""

    api_key: str | None = None
    timeout: float = TIMEOUT_PADRAO
    max_tentativas: int = MAX_TENTATIVAS
    _transporte: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.api_key is None:
            chave = get_settings().firecrawl_api_key
            self.api_key = chave.get_secret_value() if chave is not None else None

    @property
    def configurado(self) -> bool:
        return bool(self.api_key)

    def coletar(
        self,
        url: str,
        *,
        formatos: list[str] | None = None,
        apenas_conteudo_principal: bool = True,
    ) -> ResultadoColetaPublica:
        """Coleta uma URL pública. Nunca levanta exceção."""
        ok, motivo = url_publica_valida(url)
        if not ok:
            return ResultadoColetaPublica(
                estado=EstadoColeta.URL_INVALIDA,
                detalhe=motivo,
                url=url,
            )

        if not self.configurado:
            return ResultadoColetaPublica(
                estado=EstadoColeta.NAO_CONFIGURADO,
                detalhe=(
                    "FLEXCURTAIL_FIRECRAWL_API_KEY ausente: nenhuma coleta "
                    "realizada. As fontes primarias (ONS, CCEE) nao dependem disto."
                ),
                url=url,
            )

        payload = {
            "url": url,
            "formats": formatos or ["markdown"],
            "onlyMainContent": apenas_conteudo_principal,
        }
        inicio = time.monotonic()
        status: int | None = None
        ultimo_erro = ""

        for tentativa in range(1, self.max_tentativas + 1):
            try:
                if self._transporte is not None:
                    resposta = self._transporte.post(
                        FIRECRAWL_URL,
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                        timeout=self.timeout,
                    )
                else:
                    with httpx.Client(timeout=self.timeout) as cliente:
                        resposta = cliente.post(
                            FIRECRAWL_URL,
                            headers={
                                "Authorization": f"Bearer {self.api_key}",
                                "Content-Type": "application/json",
                            },
                            json=payload,
                        )
            except Exception as exc:  # noqa: BLE001
                ultimo_erro = f"{type(exc).__name__}: {exc}"
                if tentativa < self.max_tentativas:
                    time.sleep(0.5 * tentativa)
                    continue
                return ResultadoColetaPublica(
                    estado=EstadoColeta.FALHA_REDE,
                    detalhe=ultimo_erro,
                    url=url,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            status = int(resposta.status_code)

            if status == 429:
                if tentativa < self.max_tentativas:
                    time.sleep(2.0)
                    continue
                return ResultadoColetaPublica(
                    estado=EstadoColeta.LIMITE_EXCEDIDO,
                    detalhe="Firecrawl respondeu 429",
                    url=url,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            if 500 <= status < 600 and tentativa < self.max_tentativas:
                time.sleep(0.5 * tentativa)
                continue

            if status >= 400:
                return ResultadoColetaPublica(
                    estado=EstadoColeta.FALHA_PROVEDOR,
                    detalhe=f"Firecrawl respondeu {status}: {(resposta.text or '')[:200]}",
                    url=url,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            try:
                corpo: dict[str, Any] = resposta.json()
            except ValueError:
                return ResultadoColetaPublica(
                    estado=EstadoColeta.RESPOSTA_INVALIDA,
                    detalhe="resposta nao e JSON",
                    url=url,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            if not isinstance(corpo, dict):
                return ResultadoColetaPublica(
                    estado=EstadoColeta.RESPOSTA_INVALIDA,
                    detalhe="resposta nao e objeto",
                    url=url,
                    http_status=status,
                )

            # Firecrawl v2 devolve `{"success": bool, "data": {...}}`.
            if corpo.get("success") is False:
                erro = corpo.get("error") or "sem detalhe"
                return ResultadoColetaPublica(
                    estado=EstadoColeta.FALHA_PROVEDOR,
                    detalhe=f"Firecrawl success=false: {str(erro)[:200]}",
                    url=url,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            dados = corpo.get("data")
            if not isinstance(dados, dict):
                return ResultadoColetaPublica(
                    estado=EstadoColeta.RESPOSTA_INVALIDA,
                    detalhe="resposta sem objeto 'data'",
                    url=url,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            conteudo = dados.get("markdown") or ""
            if not isinstance(conteudo, str) or not conteudo.strip():
                return ResultadoColetaPublica(
                    estado=EstadoColeta.RESPOSTA_INVALIDA,
                    detalhe="conteudo vazio em 'data.markdown'",
                    url=url,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            tamanho = len(conteudo.encode("utf-8"))
            if tamanho > MAX_BYTES_CONTEUDO:
                return ResultadoColetaPublica(
                    estado=EstadoColeta.CONTEUDO_GRANDE,
                    detalhe=(
                        f"conteudo de {tamanho} bytes excede o limite de "
                        f"{MAX_BYTES_CONTEUDO}"
                    ),
                    url=url,
                    http_status=status,
                    bytes_conteudo=tamanho,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            metadados = dados.get("metadata") or {}
            titulo = (
                metadados.get("title") if isinstance(metadados, dict) else None
            )
            digest = hashlib.sha256(conteudo.encode("utf-8")).hexdigest()

            return ResultadoColetaPublica(
                estado=EstadoColeta.COLETADO,
                detalhe="conteudo coletado e colocado em quarentena",
                url=url,
                conteudo=conteudo,
                hash_sha256=digest,
                http_status=status,
                titulo=titulo if isinstance(titulo, str) else None,
                bytes_conteudo=tamanho,
                duracao_ms=int((time.monotonic() - inicio) * 1000),
            )

        return ResultadoColetaPublica(
            estado=EstadoColeta.FALHA_PROVEDOR,
            detalhe=ultimo_erro or "esgotou tentativas",
            url=url,
            http_status=status,
            duracao_ms=int((time.monotonic() - inicio) * 1000),
        )

    def buscar(
        self,
        consulta: str,
        *,
        limite: int = MAX_RESULTADOS_BUSCA,
        fontes: list[str] | None = None,
    ) -> ResultadoBusca:
        """Busca publicações por termo. Nunca levanta exceção.

        ## Diferença em relação a `coletar`

        `coletar` recebe uma URL e devolve o conteúdo dela. `buscar` recebe um
        termo e devolve **candidatos** — URL, título e trecho. O conteúdo de
        cada candidato ainda precisa de `coletar`.

        A separação é deliberada: buscar é barato e amplo; coletar é caro e
        específico. Misturar os dois faria cada busca consumir créditos
        baixando páginas que o usuário nem vai olhar.

        ## Quarentena

        Os resultados são candidatos, não fatos. Nenhum é associado
        automaticamente a evento operacional — a mesma regra de `coletar`.
        """
        termo = (consulta or "").strip()
        if not termo:
            return ResultadoBusca(
                estado=EstadoColeta.URL_INVALIDA,
                detalhe="consulta vazia",
                consulta=consulta,
            )

        if len(termo) > MAX_CARACTERES_CONSULTA:
            return ResultadoBusca(
                estado=EstadoColeta.URL_INVALIDA,
                detalhe=(
                    f"consulta com {len(termo)} caracteres excede o limite de "
                    f"{MAX_CARACTERES_CONSULTA}"
                ),
                consulta=consulta,
            )

        if not self.configurado:
            return ResultadoBusca(
                estado=EstadoColeta.NAO_CONFIGURADO,
                detalhe=(
                    "FLEXCURTAIL_FIRECRAWL_API_KEY ausente: nenhuma busca "
                    "realizada. As fontes primarias (ONS, CCEE) nao dependem disto."
                ),
                consulta=termo,
            )

        quantos = max(1, min(int(limite), MAX_RESULTADOS_BUSCA))
        payload = {
            "query": termo,
            "limit": quantos,
        }
        if fontes:
            payload["sources"] = fontes

        inicio = time.monotonic()
        status: int | None = None
        ultimo_erro = ""

        for tentativa in range(1, self.max_tentativas + 1):
            try:
                if self._transporte is not None:
                    resposta = self._transporte.post(
                        FIRECRAWL_URL_BUSCA,
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                        timeout=self.timeout,
                    )
                else:
                    with httpx.Client(timeout=self.timeout) as cliente:
                        resposta = cliente.post(
                            FIRECRAWL_URL_BUSCA,
                            headers={
                                "Authorization": f"Bearer {self.api_key}",
                                "Content-Type": "application/json",
                            },
                            json=payload,
                        )
            except Exception as exc:  # noqa: BLE001
                ultimo_erro = f"{type(exc).__name__}: {exc}"
                if tentativa < self.max_tentativas:
                    time.sleep(0.5 * tentativa)
                    continue
                return ResultadoBusca(
                    estado=EstadoColeta.FALHA_REDE,
                    detalhe=ultimo_erro,
                    consulta=termo,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            status = int(resposta.status_code)

            if status == 429:
                if tentativa < self.max_tentativas:
                    time.sleep(2.0)
                    continue
                return ResultadoBusca(
                    estado=EstadoColeta.LIMITE_EXCEDIDO,
                    detalhe="Firecrawl respondeu 429 na busca",
                    consulta=termo,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            if 500 <= status < 600 and tentativa < self.max_tentativas:
                time.sleep(0.5 * tentativa)
                continue

            if status >= 400:
                return ResultadoBusca(
                    estado=EstadoColeta.FALHA_PROVEDOR,
                    detalhe=(
                        f"Firecrawl respondeu {status} na busca: "
                        f"{(resposta.text or '')[:200]}"
                    ),
                    consulta=termo,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            try:
                corpo: Any = resposta.json()
            except ValueError:
                return ResultadoBusca(
                    estado=EstadoColeta.RESPOSTA_INVALIDA,
                    detalhe="resposta da busca nao e JSON",
                    consulta=termo,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            if not isinstance(corpo, dict):
                return ResultadoBusca(
                    estado=EstadoColeta.RESPOSTA_INVALIDA,
                    detalhe="resposta da busca nao e objeto",
                    consulta=termo,
                    http_status=status,
                )

            if corpo.get("success") is False:
                erro = corpo.get("error") or "sem detalhe"
                return ResultadoBusca(
                    estado=EstadoColeta.FALHA_PROVEDOR,
                    detalhe=f"Firecrawl success=false na busca: {str(erro)[:200]}",
                    consulta=termo,
                    http_status=status,
                    duracao_ms=int((time.monotonic() - inicio) * 1000),
                )

            # v2 devolve `{"success": true, "data": {"web": [...]}}`.
            # Aceitamos também `data` como lista, para não quebrar se o
            # formato mudar para o de v1.
            dados = corpo.get("data")
            itens: list[Any] = []
            if isinstance(dados, dict):
                for chave in ("web", "news", "results"):
                    bruto = dados.get(chave)
                    if isinstance(bruto, list):
                        itens.extend(bruto)
            elif isinstance(dados, list):
                itens = dados

            resultados: list[CandidatoBusca] = []
            for item in itens:
                if not isinstance(item, dict):
                    continue
                url = item.get("url")
                if not isinstance(url, str) or not url.strip():
                    continue
                ok, _motivo = url_publica_valida(url)
                titulo = item.get("title")
                trecho = item.get("description") or item.get("snippet") or ""
                resultados.append(
                    CandidatoBusca(
                        url=url.strip(),
                        titulo=titulo if isinstance(titulo, str) else None,
                        trecho=trecho if isinstance(trecho, str) else "",
                        # Mesmo critério de `coletar`: só é utilizável se a URL
                        # for pública e válida.
                        confiavel=False,
                        url_valida=ok,
                    )
                )

            return ResultadoBusca(
                estado=EstadoColeta.COLETADO if resultados else EstadoColeta.VAZIO,
                detalhe=(
                    f"{len(resultados)} candidato(s) encontrado(s); conteudo "
                    "ainda nao coletado"
                    if resultados
                    else "nenhum candidato para a consulta"
                ),
                consulta=termo,
                resultados=resultados[:quantos],
                http_status=status,
                duracao_ms=int((time.monotonic() - inicio) * 1000),
            )

        return ResultadoBusca(
            estado=EstadoColeta.FALHA_PROVEDOR,
            detalhe=ultimo_erro or "esgotou tentativas",
            consulta=termo,
            http_status=status,
            duracao_ms=int((time.monotonic() - inicio) * 1000),
        )
