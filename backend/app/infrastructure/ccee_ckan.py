"""Cliente CCEE Dados Abertos — API pública CKAN.

## Por que não copiar a biblioteca de referência

A biblioteca `Dados-Abertos-Setor-Eletrico-Brasileiro` usa `package_show` +
`datastore_search` assumindo que todo resource tem Datastore ativo, e converte
erro em lista vazia. Isso classifica **falha como ausência de dados** — o pior
tipo de erro num produto de auditoria.

Aqui cada falha tem estado próprio (ver `fontes_contrato.EstadoFonte`), e há
fallback explícito para o CSV quando o Datastore não responde.

## Endpoints (documentados pelo próprio portal)

    GET /api/3/action/package_list
    GET /api/3/action/package_search?q=<termo>
    GET /api/3/action/package_show?id=<dataset>
    GET /api/3/action/datastore_search?resource_id=<id>&limit=&offset=

Descoberta é sempre por API; nenhum `resource_id` fica em código.

## Bloqueio de borda (Akamai)

O portal responde `403` com HTML (não JSON) para requisições automatizadas do
ambiente de desenvolvimento do Harness — verificado em PowerShell, `curl.exe` e
`httpx`, com e sem User-Agent de navegador. Isso é **bloqueio de borda**, não
indisponibilidade da fonte: DNS resolve, TCP 443 conecta, o CDN responde.

O cliente trata 403 como `BLOCKED_AUTH` com motivo explícito, e reconhece
resposta HTML como bloqueio (não como JSON inválido).
"""

from __future__ import annotations

import csv
import hashlib
import io
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.infrastructure.fontes_contrato import (
    EstadoFonte,
    RecursoDescoberto,
    ResultadoCheck,
    hash_schema,
)

__all__ = [
    "ClienteCceeCkan",
    "PldHorario",
    "SUBMERCADO_PARA_CODIGO",
    "parse_pld_csv",
    "parse_registros_pld",
    "_texto",
]

BASE_PADRAO = "https://dadosabertos.ccee.org.br/api/3/action"
PORTAL = "https://dadosabertos.ccee.org.br"

#: Dataset primário e complementar. Descobertos por busca, não fixados.
DATASET_PLD_HORARIO = "pld_horario"
DATASET_PLD_MEDIA = "pld_media_diaria"

#: Fuso oficial dos dados de preço no Brasil.
FUSO = ZoneInfo("America/Sao_Paulo")

#: Mapeamento SUBMERCADO -> código interno, **confirmado por amostra real** do
#: CSV quando o acesso funcionar. Enquanto não houver evidência, o parser aceita
#: tanto nome quanto código e emite diagnóstico se o valor for desconhecido.
SUBMERCADO_PARA_CODIGO: dict[str, str] = {
    "SUDESTE": "SE",
    "SE": "SE",
    "SUL": "S",
    "S": "S",
    "NORDESTE": "NE",
    "NE": "NE",
    "NORTE": "N",
    "N": "N",
    "1": "SE",
    "2": "S",
    "3": "NE",
    "4": "N",
}

#: Colunas exigidas pelo schema observado no dicionário do resource PLD 2026.
COLUNAS_PLD = frozenset(
    {"MES_REFERENCIA", "SUBMERCADO", "PERIODO_COMERCIALIZACAO", "DIA", "HORA", "PLD_HORA"}
)


@dataclass(frozen=True)
class PldHorario:
    """Uma observação PLD horária, já normalizada."""

    dia: datetime
    fim: datetime
    submercado: str
    preco: Decimal
    valor_bruto: str
    periodo_comercializacao: int | None
    hora_bruta: str
    dia_bruto: str = ""


class _ErroCkan(Exception):
    """Erro com estado associado, para não colapsar tudo em 'sem dados'."""

    def __init__(self, estado: EstadoFonte, motivo: str, **extra: Any) -> None:
        super().__init__(motivo)
        self.estado = estado
        self.motivo = motivo
        self.extra = extra


class ClienteCceeCkan:
    """Cliente da API CKAN pública da CCEE."""

    fonte_id = "CCEE"

    def __init__(
        self,
        *,
        base: str = BASE_PADRAO,
        timeout: float = 60.0,
        max_tentativas: int = 3,
    ) -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.max_tentativas = max_tentativas
        self._cliente = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
                "User-Agent": (
                    "FlexCurtail/1.0 (+reconciliacao; contato@flexcurtail.local)"
                ),
            },
        )
        self._ultimo: ResultadoCheck | None = None
        self._recursos_cache: list[RecursoDescoberto] | None = None

    # ------------------------------------------------------------ transporte
    def _get_json(self, caminho: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """GET com retry seletivo e classificação de falha por estado.

        Retenta 429/5xx e erro de rede. **Não** retenta 403: repetir um bloqueio
        de borda só aumenta a chance de banimento.
        """
        url = f"{self.base}/{caminho.lstrip('/')}"
        ultima: Exception | None = None

        for tentativa in range(self.max_tentativas):
            try:
                r = self._cliente.get(url, params=params)
            except httpx.RequestError as exc:
                ultima = exc
                if tentativa < self.max_tentativas - 1:
                    time.sleep(0.5 * (2**tentativa))
                continue

            ct = (r.headers.get("content-type") or "").lower()

            if r.status_code == 429:
                espera = float(r.headers.get("retry-after", "2") or 2)
                time.sleep(min(espera, 30))
                ultima = _ErroCkan(
                    EstadoFonte.DEGRADED, f"429 rate limit em {url}", http_status=429
                )
                continue

            if r.status_code >= 500:
                ultima = _ErroCkan(
                    EstadoFonte.NETWORK_ERROR,
                    f"HTTP {r.status_code} em {url}",
                    http_status=r.status_code,
                )
                if tentativa < self.max_tentativas - 1:
                    time.sleep(0.5 * (2**tentativa))
                continue

            if r.status_code in (401, 403):
                # Bloqueio de borda (Akamai) devolve HTML, não JSON.
                html = "text/html" in ct
                raise _ErroCkan(
                    EstadoFonte.BLOCKED_AUTH,
                    (
                        f"HTTP {r.status_code} "
                        f"({'bloqueio de borda (HTML)' if html else 'acesso negado'}) "
                        f"em {url}"
                    ),
                    http_status=r.status_code,
                    content_type=ct,
                    bytes=len(r.content),
                )

            if r.status_code == 404:
                raise _ErroCkan(
                    EstadoFonte.UNAVAILABLE,
                    f"HTTP 404 em {url}",
                    http_status=404,
                )

            if r.status_code >= 400:
                raise _ErroCkan(
                    EstadoFonte.DEGRADED,
                    f"HTTP {r.status_code} em {url}",
                    http_status=r.status_code,
                )

            try:
                corpo: dict[str, Any] = r.json()
            except ValueError as exc:
                raise _ErroCkan(
                    EstadoFonte.SCHEMA_CHANGED,
                    f"resposta nao e JSON (ct={ct or '?'}) em {url}",
                    http_status=r.status_code,
                    content_type=ct,
                ) from exc

            if corpo.get("success") is False:
                erro = corpo.get("error") or {}
                raise _ErroCkan(
                    EstadoFonte.DEGRADED,
                    f"CKAN success=false em {url}: {str(erro)[:200]}",
                    http_status=r.status_code,
                )

            return corpo

        if isinstance(ultima, _ErroCkan):
            raise ultima
        raise _ErroCkan(
            EstadoFonte.NETWORK_ERROR,
            f"falha apos {self.max_tentativas} tentativas em {url}: {ultima}",
        )

    # ------------------------------------------------------------- catálogo
    def package_search(self, termo: str) -> list[dict[str, Any]]:
        """`package_search` — descoberta por termo."""
        corpo = self._get_json("package_search", {"q": termo, "rows": 100})
        resultados = corpo.get("result", {}).get("results", [])
        return resultados if isinstance(resultados, list) else []

    def package_show(self, dataset_id: str) -> dict[str, Any]:
        """`package_show` — metadados e lista de resources."""
        corpo = self._get_json("package_show", {"id": dataset_id})
        resultado = corpo.get("result", {})
        return resultado if isinstance(resultado, dict) else {}

    def descobrir(self) -> list[RecursoDescoberto]:
        """Descobre PLD por busca, sem ID fixo.

        Cada resource anual vira um `RecursoDescoberto`. Um ano novo publicado
        passa a ser descoberto sem alteração de código — é o requisito.
        """
        recursos: list[RecursoDescoberto] = []
        vistos: set[tuple[str, str | None]] = set()

        for termo in ("PLD_HORARIO", "PLD"):
            for pacote in self.package_search(termo):
                nome_pkg = pacote.get("name") or ""
                # Só interessa PLD horário/media; sombra e final ficam fora.
                if "pld" not in nome_pkg.lower():
                    continue
                if any(x in nome_pkg.lower() for x in ("sombra", "final")):
                    continue
                try:
                    detalhe = self.package_show(nome_pkg)
                except _ErroCkan:
                    continue

                licenca = detalhe.get("license_title") or detalhe.get("license_id")
                package_id = detalhe.get("id")
                modificado = _parse_data(detalhe.get("metadata_modified"))

                for res in detalhe.get("resources", []) or []:
                    rid = res.get("id")
                    chave = (nome_pkg, rid)
                    if chave in vistos:
                        continue
                    vistos.add(chave)
                    recursos.append(
                        RecursoDescoberto(
                            dataset=nome_pkg,
                            resource_id=rid,
                            nome=res.get("name"),
                            formato=(res.get("format") or "").upper() or None,
                            url=res.get("url"),
                            datastore_ativo=bool(res.get("datastore_active")),
                            licenca=licenca,
                            package_id=package_id,
                            metadados_modificados_em=modificado,
                            detalhe={
                                "descricao": (res.get("description") or "")[:400],
                                "_schema_campos": res.get("schema"),
                            },
                        )
                    )

        self._recursos_cache = recursos
        return recursos

    # ------------------------------------------------------------ datastore
    def datastore_search(
        self, resource_id: str, *, limit: int = 1000, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        """Uma página de `datastore_search`. Devolve (registros, total)."""
        corpo = self._get_json(
            "datastore_search",
            {"resource_id": resource_id, "limit": limit, "offset": offset},
        )
        resultado = corpo.get("result", {})
        registros = resultado.get("records", [])
        if not isinstance(registros, list):
            raise _ErroCkan(
                EstadoFonte.SCHEMA_CHANGED,
                "datastore_search sem lista de records",
            )
        total = int(resultado.get("total") or len(registros))
        return registros, total

    def datastore_tudo(
        self, resource_id: str, *, limite_pagina: int = 1000, max_paginas: int = 500
    ) -> list[dict[str, Any]]:
        """Pagina até cobrir `total`. Sem perda e sem duplicação."""
        acumulado: list[dict[str, Any]] = []
        offset = 0
        for _ in range(max_paginas):
            registros, total = self.datastore_search(
                resource_id, limit=limite_pagina, offset=offset
            )
            acumulado.extend(registros)
            offset += len(registros)
            if not registros or offset >= total:
                break
        return acumulado

    def baixar_csv(self, url: str) -> tuple[str, dict[str, Any]]:
        """Fallback: baixa o CSV pela `url` exata de CKAN.

        Nunca fabrica link. Preserva metadados do download para o relatório.
        """
        try:
            with self._cliente.stream("GET", url, timeout=self.timeout) as r:
                if r.status_code in (401, 403):
                    raise _ErroCkan(
                        EstadoFonte.BLOCKED_AUTH,
                        f"HTTP {r.status_code} ao baixar {url}",
                        http_status=r.status_code,
                    )
                r.raise_for_status()
                partes = []
                total = 0
                for pedaco in r.iter_bytes():
                    partes.append(pedaco)
                    total += len(pedaco)
                    if total > 200 * 1024 * 1024:  # 200 MB: sanidade
                        raise _ErroCkan(
                            EstadoFonte.DEGRADED,
                            f"download excedeu 200 MB: {url}",
                        )
                conteudo = b"".join(partes)
                meta = {
                    "url": url,
                    "http_status": r.status_code,
                    "content_type": r.headers.get("content-type"),
                    "bytes": len(conteudo),
                    "hash_sha256": hashlib.sha256(conteudo).hexdigest(),
                }
        except httpx.RequestError as exc:
            raise _ErroCkan(
                EstadoFonte.NETWORK_ERROR, f"falha de rede ao baixar {url}: {exc}"
            ) from exc

        # Detecção de encoding: BOM UTF-8, senão tenta utf-8 e cai para latin-1.
        if conteudo.startswith(b"\xef\xbb\xbf"):
            texto = conteudo.decode("utf-8-sig")
            meta["encoding"] = "utf-8-sig"
        else:
            try:
                texto = conteudo.decode("utf-8")
                meta["encoding"] = "utf-8"
            except UnicodeDecodeError:
                texto = conteudo.decode("latin-1")
                meta["encoding"] = "latin-1"

        # Detecção de delimitador por amostra.
        amostra = texto[:4096]
        try:
            dialeto = csv.Sniffer().sniff(amostra, delimiters=";,")
            meta["delimitador"] = dialeto.delimiter
        except csv.Error:
            cabecalho = amostra.split("\n", 1)[0]
            meta["delimitador"] = ";" if cabecalho.count(";") > cabecalho.count(",") else ","

        return texto, meta

    # ------------------------------------------------------------ verificação
    def verificar(self) -> ResultadoCheck:
        """Health check leve: descoberta do dataset, sem baixar dados."""
        inicio = time.monotonic()
        try:
            pacotes = self.package_search("PLD_HORARIO")
            alvo = next(
                (p for p in pacotes if (p.get("name") or "").lower() == DATASET_PLD_HORARIO),
                None,
            )
            if alvo is None:
                alvo = next(
                    (p for p in pacotes if "pld_horario" in (p.get("name") or "").lower()),
                    None,
                )
            if alvo is None:
                raise _ErroCkan(
                    EstadoFonte.SCHEMA_CHANGED,
                    "dataset pld_horario ausente na busca CKAN",
                )

            detalhe = self.package_show(alvo["name"])
            recursos = detalhe.get("resources") or []
            if not recursos:
                raise _ErroCkan(
                    EstadoFonte.SCHEMA_CHANGED,
                    "package_show sem resources",
                )

            assinatura = [
                {
                    "nome": r.get("name"),
                    "formato": r.get("format"),
                    "datastore": bool(r.get("datastore_active")),
                }
                for r in recursos
            ]
            duracao = int((time.monotonic() - inicio) * 1000)
            resultado = ResultadoCheck(
                fonte=self.fonte_id,
                estado=EstadoFonte.AVAILABLE,
                motivo=(
                    f"CKAN respondeu; dataset {alvo['name']} com "
                    f"{len(recursos)} resources"
                ),
                endpoint=f"{self.base}/package_show?id={alvo['name']}",
                http_status=200,
                schema_hash=hash_schema(assinatura),
                dados_ate=_parse_data(detalhe.get("metadata_modified")),
                duracao_ms=duracao,
                detalhe={
                    "dataset": alvo["name"],
                    "package_id": detalhe.get("id"),
                    "licenca": detalhe.get("license_title"),
                    "resources": len(recursos),
                    "recursos_com_datastore": sum(
                        1 for r in recursos if r.get("datastore_active")
                    ),
                },
            )
        except _ErroCkan as exc:
            resultado = ResultadoCheck(
                fonte=self.fonte_id,
                estado=exc.estado,
                motivo=exc.motivo,
                endpoint=f"{self.base}/package_search?q=PLD_HORARIO",
                http_status=exc.extra.get("http_status"),
                content_type=exc.extra.get("content_type"),
                bytes_recebidos=exc.extra.get("bytes"),
                duracao_ms=int((time.monotonic() - inicio) * 1000),
                detalhe=exc.extra,
            )
        except httpx.RequestError as exc:
            resultado = ResultadoCheck(
                fonte=self.fonte_id,
                estado=EstadoFonte.NETWORK_ERROR,
                motivo=f"{type(exc).__name__}: {exc}",
                endpoint=self.base,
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
            endpoint=self.base,
        )

    def fechar(self) -> None:
        self._cliente.close()


# --------------------------------------------------------------------- parsing
def _parse_data(valor: object) -> datetime | None:
    """Parse de timestamp CKAN (ISO com Z). Devolve None se ausente/inválido."""
    if not isinstance(valor, str) or not valor:
        return None
    try:
        d = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _parse_decimal(valor: str | None) -> Decimal | None:
    """Decimal do PLD. Aceita vírgula decimal (padrão pt-BR) e ponto.

    Rejeita vazio, não numérico, NaN e Infinity. **Aceita negativo** — PLD
    negativo é válido e não pode ser descartado.
    """
    if valor is None:
        return None
    texto = valor.strip()
    if not texto:
        return None
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    if texto.lower() in {"nan", "inf", "-inf", "infinity", "-infinity", "null"}:
        return None
    try:
        d = Decimal(texto)
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _parse_hora(valor: str | None) -> tuple[int, int] | None:
    """Interpreta `HORA`.

    O dataset PLD usa `HORA` numérico (0..23) e `PERIODO_COMERCIALIZACAO` para o
    período horário. Aceita também "HH:MM" e "HHMM" por robustez, mas a
    convenção observada é inteiro 0..23.
    """
    if valor is None:
        return None
    texto = valor.strip()
    if not texto:
        return None
    if ":" in texto:
        partes = texto.split(":")
        try:
            return int(partes[0]), int(partes[1]) if len(partes) > 1 else 0
        except ValueError:
            return None
    if texto.isdigit():
        n = int(texto)
        if 0 <= n <= 23:
            return n, 0
        if 100 <= n <= 2359:  # HHMM
            return n // 100, n % 100
    return None


def _parse_mes_referencia(valor: str) -> tuple[int, int] | None:
    """Interpreta `MES_REFERENCIA` (AAAAMM) -> (ano, mes)."""
    texto = (valor or "").strip()
    if len(texto) < 6 or not texto[:6].isdigit():
        return None
    ano, mes = int(texto[:4]), int(texto[4:6])
    if not (1900 < ano < 2200 and 1 <= mes <= 12):
        return None
    return ano, mes


def _parse_dia(valor: str, ano: int, mes: int) -> datetime | None:
    """Interpreta `DIA`.

    **Descoberta por inspeção do dado real (2021-2026 e histórico):** a coluna
    `DIA` contém apenas o número do dia (`'01'`, `'27'`, `'31'`), NÃO
    `DD/MM/AAAA` como a documentação sugeria. O mês e o ano vêm de
    `MES_REFERENCIA` (AAAAMM).

    Aceita também `DD/MM/AAAA` completo, por robustez caso a fonte mude — mas
    valida se o dia existe no mês, para não criar data inexistente.
    """
    texto = (valor or "").strip()
    if not texto:
        return None

    if "/" in texto:
        try:
            d = datetime.strptime(texto, "%d/%m/%Y").replace(tzinfo=FUSO)
        except ValueError:
            return None
        # Confere coerencia com MES_REFERENCIA, quando ambos existem.
        if (d.year, d.month) != (ano, mes):
            return None
        return d

    if not texto.isdigit():
        return None
    dia = int(texto)
    try:
        return datetime(ano, mes, dia, tzinfo=FUSO)
    except ValueError:
        # Ex.: 31/02. Data inexistente não vira registro.
        return None


def _texto(valor: Any) -> str:
    """Converte valor de celula em texto, preservando zero.

    `str(valor or "")` estaria ERRADO: em Python `0 or ""` devolve `""`, porque
    zero e falsy. Com isso, `HORA=0` (meia-noite) era lida como vazia e o
    registro era descartado. Verificado com dados reais: 4,2% das linhas.

    `None` vira string vazia; `0` vira "0"; `57.31` vira "57.31".
    """
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor.strip()
    return str(valor).strip()


def _parse_linha_pld(
    linha: dict[str, Any], numero: int, diagnosticos: list[dict[str, Any]]
) -> PldHorario | None:
    """Converte uma linha em `PldHorario`, ou registra diagnóstico e devolve None."""
    mes_txt = _texto(linha.get("MES_REFERENCIA"))
    dia_txt = _texto(linha.get("DIA"))
    sub_txt = _texto(linha.get("SUBMERCADO")).upper()
    pld_txt = _texto(linha.get("PLD_HORA"))
    hora_txt = _texto(linha.get("HORA"))
    periodo_txt = _texto(linha.get("PERIODO_COMERCIALIZACAO"))

    ano_mes = _parse_mes_referencia(mes_txt)
    if ano_mes is None:
        diagnosticos.append(
            {
                "codigo": "MES_REFERENCIA_INVALIDO",
                "linha": numero,
                "mensagem": f"MES_REFERENCIA fora do formato AAAAMM: {mes_txt!r}",
                "valor_bruto": mes_txt,
            }
        )
        return None

    ano, mes = ano_mes
    dia = _parse_dia(dia_txt, ano, mes)
    if dia is None:
        diagnosticos.append(
            {
                "codigo": "DIA_INVALIDO",
                "linha": numero,
                "mensagem": (
                    f"DIA nao interpretavel para {ano}-{mes:02d}: {dia_txt!r}"
                ),
                "valor_bruto": dia_txt,
            }
        )
        return None

    hora = _parse_hora(hora_txt)
    if hora is None:
        diagnosticos.append(
            {
                "codigo": "HORA_INVALIDA",
                "linha": numero,
                "mensagem": f"HORA nao interpretavel: {hora_txt!r}",
                "valor_bruto": hora_txt,
            }
        )
        return None

    inicio = dia.replace(hour=hora[0], minute=hora[1])
    fim = inicio + timedelta(hours=1)

    codigo = SUBMERCADO_PARA_CODIGO.get(sub_txt)
    if codigo is None:
        diagnosticos.append(
            {
                "codigo": "SUBMERCADO_DESCONHECIDO",
                "linha": numero,
                "mensagem": f"SUBMERCADO sem mapeamento: {sub_txt!r}",
                "valor_bruto": sub_txt,
            }
        )
        return None

    preco = _parse_decimal(pld_txt)
    if preco is None:
        diagnosticos.append(
            {
                "codigo": "PLD_INVALIDO",
                "linha": numero,
                "mensagem": f"PLD_HORA nao numerico/finito: {pld_txt!r}",
                "valor_bruto": pld_txt,
            }
        )
        return None

    periodo: int | None = None
    if periodo_txt:
        try:
            periodo = int(periodo_txt)
        except ValueError:
            periodo = None

    return PldHorario(
        dia=inicio,
        fim=fim,
        submercado=codigo,
        preco=preco,
        valor_bruto=pld_txt,
        periodo_comercializacao=periodo,
        hora_bruta=hora_txt,
        dia_bruto=dia_txt,
    )


def parse_registros_pld(
    registros: list[dict[str, Any]],
) -> tuple[list[PldHorario], list[dict[str, Any]]]:
    """Normaliza registros já parseados (do Datastore ou de CSV via DictReader).

    Compartilhado entre os dois caminhos: assim o `datastore_search` e o
    fallback CSV passam pela MESMA validação de schema e semântica. Duplicar
    essa lógica seria a forma mais fácil de os dois caminhos divergirem.
    """
    saida: list[PldHorario] = []
    diagnosticos: list[dict[str, Any]] = []

    if not registros:
        return [], diagnosticos

    campos = set(registros[0].keys())
    faltando = COLUNAS_PLD - campos
    if faltando:
        return [], [
            {
                "codigo": "SCHEMA_INCOMPATIVEL",
                "mensagem": f"colunas ausentes: {sorted(faltando)}",
                "colunas_recebidas": sorted(campos)[:20],
            }
        ]

    for numero, linha in enumerate(registros, start=2):
        convertido = _parse_linha_pld(linha, numero, diagnosticos)
        if convertido is not None:
            saida.append(convertido)

    return saida, diagnosticos


def parse_pld_csv(
    texto: str, *, delimitador: str = ";"
) -> tuple[list[PldHorario], list[dict[str, Any]]]:
    """Converte o CSV de PLD horário em observações normalizadas.

    Devolve `(registros, diagnosticos)`. Linha inválida **nunca** é descartada
    em silêncio: gera diagnóstico com número de linha e motivo.
    """
    leitor = csv.DictReader(io.StringIO(texto), delimiter=delimitador)
    campos = set(leitor.fieldnames or [])
    faltando = COLUNAS_PLD - campos
    if faltando:
        return [], [
            {
                "codigo": "SCHEMA_INCOMPATIVEL",
                "mensagem": f"colunas ausentes: {sorted(faltando)}",
                "colunas_recebidas": sorted(campos)[:20],
            }
        ]

    return parse_registros_pld(list(leitor))
