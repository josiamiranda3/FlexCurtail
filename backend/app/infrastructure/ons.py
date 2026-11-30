"""Conector ONS — CKAN + arquivos estruturados em S3.

Verificado em 2025-11: o portal expõe catálogo CKAN e os arquivos mensais em
`ons-aws-prod-opendata.s3.amazonaws.com`. CSV com separador `;`, UTF-8.

Nenhum endpoint é inventado: as URLs seguem o padrão público confirmado, e o
conector falha alto (com diagnóstico) se o formato mudar.

Idempotência: o artefato é identificado por SHA-256. Reingestão do mesmo hash não
duplica registros.
"""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.core.config import get_settings

__all__ = [
    "ArtefatoBaixado",
    "DatasetONS",
    "baixar_artefato",
    "interpretar_eventos",
    "interpretar_precos",
    "url_eventos",
    "url_precos",
]

#: Granularidade dos conjuntos ONS usados. Semi-horária = 30 minutos.
GRANULARIDADE_MINUTOS = 30


@dataclass(frozen=True)
class DatasetONS:
    """Identificação de um conjunto do ONS."""

    nome: str
    prefixo_s3: str
    padrao_arquivo: str
    descricao: str


EVENTOS_EOLICA = DatasetONS(
    nome="restricao_coff_eolica_usi",
    prefixo_s3="restricao_coff_eolica_tm",
    padrao_arquivo="RESTRICAO_COFF_EOLICA_{ano}_{mes:02d}.csv",
    descricao="Restrição de operação por constrained-off de usinas eólicas",
)

#: O CMO é publicado em arquivo **ANUAL**, não mensal. Verificado em 2025-11
#: listando `dataset/cmo_tm/`: existem CMO_SEMIHORARIO_<ano>.csv, não por mês.
#: Assumir granularidade mensal aqui produzia 404 silencioso.
PRECOS_CMO = DatasetONS(
    nome="cmo-semi-horario",
    prefixo_s3="cmo_tm",
    padrao_arquivo="CMO_SEMIHORARIO_{ano}.csv",
    descricao="Custo Marginal de Operação semi-horário por subsistema",
)


def url_eventos(ano: int, mes: int) -> str:
    s = get_settings()
    arquivo = EVENTOS_EOLICA.padrao_arquivo.format(ano=ano, mes=mes)
    return f"{s.onss_s3_base}/{EVENTOS_EOLICA.prefixo_s3}/{arquivo}"


def url_precos(ano: int, *_: object) -> str:
    """URL do CMO anual. O mês é aceito por compatibilidade e ignorado."""
    s = get_settings()
    arquivo = PRECOS_CMO.padrao_arquivo.format(ano=ano)
    return f"{s.onss_s3_base}/{PRECOS_CMO.prefixo_s3}/{arquivo}"


@dataclass(frozen=True)
class ArtefatoBaixado:
    """Conteúdo original preservado, com proveniência."""

    nome_arquivo: str
    url_origem: str
    conteudo: bytes
    hash_sha256: str
    tamanho_bytes: int
    content_type: str
    coletado_em: datetime

    @property
    def texto(self) -> str:
        return self.conteudo.decode("utf-8", errors="replace")


def baixar_artefato(url: str, *, timeout: int | None = None) -> ArtefatoBaixado:
    """Baixa e calcula o hash durante a leitura.

    Falha com mensagem clara em erro HTTP ou timeout — nunca devolve conteúdo
    parcial como se fosse completo.
    """
    s = get_settings()
    limite = timeout or s.ingestao_timeout_segundos
    try:
        with httpx.Client(timeout=limite, follow_redirects=True) as cliente:
            resposta = cliente.get(url)
            resposta.raise_for_status()
            conteudo = resposta.content
            return ArtefatoBaixado(
                nome_arquivo=url.rsplit("/", 1)[-1],
                url_origem=url,
                conteudo=conteudo,
                hash_sha256=hashlib.sha256(conteudo).hexdigest(),
                tamanho_bytes=len(conteudo),
                content_type=resposta.headers.get("content-type", "text/csv"),
                coletado_em=datetime.now(UTC),
            )
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(
            f"ONS respondeu {exc.response.status_code} para {url}"
        ) from exc
    except httpx.RequestError as exc:
        raise RuntimeError(f"falha de rede ao acessar {url}: {exc}") from exc


def _decimal_ou_none(valor: str | None) -> Decimal | None:
    if valor is None:
        return None
    texto = valor.strip()
    if not texto:
        return None
    try:
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        return None


def _int_ou_none(valor: str | None) -> int | None:
    if valor is None or not valor.strip():
        return None
    try:
        return int(float(valor.strip()))
    except ValueError:
        return None


MOTIVOS_VALIDOS = {"REL", "CNF", "ENE", "PAR"}


def interpretar_eventos(texto: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Converte CSV do ONS em registros normalizados.

    Devolve `(registros, diagnosticos)`. Linhas inválidas vão para diagnóstico com
    número de linha e motivo — nunca são descartadas em silêncio.
    """
    registros: list[dict[str, Any]] = []
    diagnosticos: list[dict[str, Any]] = []

    leitor = csv.DictReader(io.StringIO(texto), delimiter=";")
    if leitor.fieldnames is None:
        return [], [{"codigo": "CABECALHO_AUSENTE", "mensagem": "CSV sem cabecalho"}]

    obrigatorios = {"id_ons", "din_instante", "id_subsistema", "val_geracao"}
    faltando = obrigatorios - set(leitor.fieldnames)
    if faltando:
        return [], [
            {
                "codigo": "ESQUEMA_INCOMPATIVEL",
                "mensagem": f"colunas ausentes: {sorted(faltando)}",
            }
        ]

    for numero, linha in enumerate(leitor, start=2):
        ons_id = (linha.get("id_ons") or "").strip()
        instante_txt = (linha.get("din_instante") or "").strip()
        subsistema = (linha.get("id_subsistema") or "").strip()

        if not ons_id or not instante_txt or not subsistema:
            diagnosticos.append(
                {
                    "codigo": "MISSING_REQUIRED",
                    "linha": numero,
                    "mensagem": "id_ons, din_instante ou id_subsistema ausente",
                    "campo": "id_ons" if not ons_id else "din_instante",
                }
            )
            continue

        try:
            inicio = datetime.fromisoformat(instante_txt).replace(tzinfo=UTC)
        except ValueError:
            diagnosticos.append(
                {
                    "codigo": "DATA_INVALIDA",
                    "linha": numero,
                    "mensagem": f"din_instante invalido: {instante_txt}",
                    "campo": "din_instante",
                    "valor_bruto": instante_txt,
                }
            )
            continue

        motivo = (linha.get("cod_razaorestricao") or "").strip().upper()
        if motivo and motivo not in MOTIVOS_VALIDOS:
            diagnosticos.append(
                {
                    "codigo": "MOTIVO_DESCONHECIDO",
                    "linha": numero,
                    "mensagem": f"cod_razaorestricao desconhecido: {motivo}",
                    "campo": "cod_razaorestricao",
                    "valor_bruto": motivo,
                }
            )

        registros.append(
            {
                "ons_id": ons_id,
                "ceg": (linha.get("ceg") or "").strip() or None,
                "usina_nome": (linha.get("nom_usina") or "").strip() or None,
                "subsistema_codigo": subsistema,
                "subsistema_nome": (linha.get("nom_subsistema") or "").strip() or None,
                "estado_sigla": (linha.get("id_estado") or "").strip() or None,
                "inicio": inicio,
                "fim": inicio + timedelta(minutes=GRANULARIDADE_MINUTOS),
                "duracao_horas": Decimal(GRANULARIDADE_MINUTOS) / Decimal(60),
                "potencia_geracao_mwmed": _decimal_ou_none(linha.get("val_geracao")),
                "potencia_limitada_mwmed": _decimal_ou_none(
                    linha.get("val_geracaolimitada")
                ),
                "potencia_disponibilidade_mwmed": _decimal_ou_none(
                    linha.get("val_disponibilidade")
                ),
                "potencia_referencia_mwmed": _decimal_ou_none(
                    linha.get("val_geracaoreferencia")
                ),
                "potencia_referencia_final_mwmed": _decimal_ou_none(
                    linha.get("val_geracaoreferenciafinal")
                ),
                "gnra_fonte_mwh": _decimal_ou_none(
                    linha.get("val_geracaonaorealizadaapurada")
                ),
                "motivo": motivo if motivo in MOTIVOS_VALIDOS else "UNKNOWN",
                "origem_restricao": (linha.get("cod_origemrestricao") or "").strip()
                or None,
                "descricao_restricao": (linha.get("dsc_restricao") or "").strip()
                or None,
                "ponto_conexao_id": (linha.get("id_pontoconexao") or "").strip()
                or None,
                "agente_operador": (linha.get("nom_agenteoperador") or "").strip()
                or None,
                "minutos_rel": _int_ou_none(linha.get("num_minutos_rel")),
                "minutos_cnf": _int_ou_none(linha.get("num_minutos_cnf")),
                "minutos_ene": _int_ou_none(linha.get("num_minutos_ene")),
                "minutos_total": _int_ou_none(linha.get("num_minutos_restricao")),
            }
        )

    return registros, diagnosticos


#: Colunas candidatas para o preço no CSV do CMO (a ONS já mudou o nome antes).
_COLUNAS_PRECO = ("val_cmo", "val_cmo_rs_mwh", "val_cmo_medio")


def interpretar_precos(
    texto: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Converte CSV de CMO em observações de preço.

    O valor chega como texto no CSV; é convertido com `Decimal`. Valores não
    numéricos geram diagnóstico e são ignorados — nunca viram zero.
    """
    registros: list[dict[str, Any]] = []
    diagnosticos: list[dict[str, Any]] = []

    leitor = csv.DictReader(io.StringIO(texto), delimiter=";")
    if leitor.fieldnames is None:
        return [], [{"codigo": "CABECALHO_AUSENTE", "mensagem": "CSV sem cabecalho"}]

    coluna_preco = next(
        (c for c in _COLUNAS_PRECO if c in leitor.fieldnames), None
    )
    if coluna_preco is None:
        return [], [
            {
                "codigo": "ESQUEMA_INCOMPATIVEL",
                "mensagem": (
                    "coluna de preco ausente; esperado um de "
                    f"{list(_COLUNAS_PRECO)}, recebido {leitor.fieldnames}"
                ),
            }
        ]

    for numero, linha in enumerate(leitor, start=2):
        subsistema = (linha.get("id_subsistema") or "").strip()
        instante_txt = (linha.get("din_instante") or "").strip()
        if not subsistema or not instante_txt:
            diagnosticos.append(
                {
                    "codigo": "MISSING_REQUIRED",
                    "linha": numero,
                    "mensagem": "id_subsistema ou din_instante ausente",
                }
            )
            continue

        try:
            inicio = datetime.fromisoformat(instante_txt).replace(tzinfo=UTC)
        except ValueError:
            diagnosticos.append(
                {
                    "codigo": "DATA_INVALIDA",
                    "linha": numero,
                    "mensagem": f"din_instante invalido: {instante_txt}",
                }
            )
            continue

        bruto = linha.get(coluna_preco)
        preco = _decimal_ou_none(bruto)
        if bruto is not None and bruto.strip() and preco is None:
            diagnosticos.append(
                {
                    "codigo": "PRICE_PARSE_ERROR",
                    "linha": numero,
                    "mensagem": f"preco nao numerico: {bruto}",
                    "campo": coluna_preco,
                    "valor_bruto": bruto,
                }
            )
            continue

        registros.append(
            {
                "subsistema_codigo": subsistema,
                "inicio": inicio,
                "fim": inicio + timedelta(minutes=GRANULARIDADE_MINUTOS),
                "duracao_horas": Decimal(GRANULARIDADE_MINUTOS) / Decimal(60),
                "preco": preco,
                "valor_bruto": bruto.strip() if bruto else None,
            }
        )

    return registros, diagnosticos
