"""Renderização de relatórios em PDF.

## Por que ReportLab e não HTML→PDF

`weasyprint` exige GTK no Windows; `xhtml2pdf` arrasta dependências pesadas.
ReportLab é puro Python, leve (instalado com Pillow) e desenha layout em
coordenadas — o que dá controle preciso sobre paginação, cabeçalho repetido e
quebra de tabela, que é justamente o que um relatório profissional exige.

## Identidade visual

As cores vêm da paleta do FlexCurtail usada na landing e no produto:

- ciano `#1fd9c8` — validado / destaque
- esmeralda `#3ddc84` — operacional
- ardosia `#9aa8c4` — texto secundário
- fundo escuro `#0d1420` com texto claro `#f2f5fa`

O PDF usa fundo claro (impressão) mas mantém os acentos de cor, para que o
documento seja reconhecível como FlexCurtail sem gastar tinta.

## Rastreabilidade obrigatória

Toda página carrega rodapé com: identificação do relatório, período de
referência, data de geração e número da página. Um relatório sem essas
informações não é auditável.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from app.api.schemas_relatorios import RelatorioOut, SecaoRelatorio

__all__ = ["renderizar_pdf"]

# --- Paleta FlexCurtail
CIANO = colors.HexColor("#1fd9c8")
ESMERALDA = colors.HexColor("#3ddc84")
ARDOSIA = colors.HexColor("#5a6a85")
GRAFITE = colors.HexColor("#1a2332")
CLARO = colors.HexColor("#f5f7fa")
BORDA = colors.HexColor("#d8dfe8")
AMBAR = colors.HexColor("#c77d00")

PAGE_W, PAGE_H = A4
MARGEM = 18 * mm


def _estilos() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle(
            "titulo",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=19,
            leading=23,
            textColor=GRAFITE,
            alignment=TA_LEFT,
            spaceAfter=2,
        ),
        "subtitulo": ParagraphStyle(
            "subtitulo",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            textColor=ARDOSIA,
            spaceAfter=10,
        ),
        "secao": ParagraphStyle(
            "secao",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11.5,
            leading=15,
            textColor=GRAFITE,
            spaceBefore=12,
            spaceAfter=5,
        ),
        "corpo": ParagraphStyle(
            "corpo",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.8,
            leading=12.4,
            textColor=GRAFITE,
            spaceAfter=5,
        ),
        "kpi_valor": ParagraphStyle(
            "kpi_valor",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=18,
            textColor=GRAFITE,
            alignment=TA_LEFT,
        ),
        "kpi_rotulo": ParagraphStyle(
            "kpi_rotulo",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=6.8,
            leading=9,
            textColor=ARDOSIA,
        ),
        "celula": ParagraphStyle(
            "celula",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.6,
            leading=9.6,
            textColor=GRAFITE,
        ),
        "celula_cab": ParagraphStyle(
            "celula_cab",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.4,
            leading=9.2,
            textColor=colors.white,
        ),
        "rodape": ParagraphStyle(
            "rodape",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=6.8,
            leading=8.6,
            textColor=ARDOSIA,
        ),
        "nota": ParagraphStyle(
            "nota",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.4,
            leading=9.8,
            textColor=ARDOSIA,
            leftIndent=6,
            spaceAfter=4,
        ),
    }


def _escapar(texto: str) -> str:
    """Escapa para o subset de XML que o Paragraph aceita."""
    return (
        str(texto)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _tabela_kpis(kpis: list[Any], est: dict[str, ParagraphStyle]) -> Table:
    """Cartões de KPI em grade de até 4 colunas."""
    celulas: list[list[Any]] = []
    linha: list[Any] = []
    for k in kpis:
        unidade = f" {_escapar(k.unidade)}" if k.unidade else ""
        bloco = [
            Paragraph(f"{_escapar(k.valor)}{unidade}", est["kpi_valor"]),
            Paragraph(_escapar(k.rotulo), est["kpi_rotulo"]),
        ]
        if k.detalhe:
            bloco.append(Paragraph(_escapar(k.detalhe), est["kpi_rotulo"]))
        linha.append(bloco)
        if len(linha) == 4:
            celulas.append(linha)
            linha = []
    if linha:
        while len(linha) < 4:
            linha.append("")
        celulas.append(linha)

    largura = (PAGE_W - 2 * MARGEM) / 4
    t = Table(celulas, colWidths=[largura] * 4)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CLARO),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDA),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDA),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("LINEBEFORE", (0, 0), (0, -1), 2.2, CIANO),
            ]
        )
    )
    return t


def _tabela_dados(
    secao: SecaoRelatorio, est: dict[str, ParagraphStyle]
) -> Table | None:
    if not secao.linhas or not secao.colunas:
        return None

    cabecalho = [Paragraph(_escapar(c), est["celula_cab"]) for c in secao.colunas]
    corpo: list[list[Any]] = [cabecalho]
    for linha in secao.linhas:
        corpo.append(
            [Paragraph(_escapar(c), est["celula"]) for c in linha.celulas]
        )

    n_cols = len(secao.colunas)
    largura_total = PAGE_W - 2 * MARGEM
    # Primeira coluna mais larga quando há rótulo textual.
    pesos = [2.2] + [1] * (n_cols - 1) if n_cols >= 3 else [1] * n_cols
    soma = sum(pesos)
    larguras = [largura_total * p / soma for p in pesos]

    t = Table(corpo, colWidths=larguras, repeatRows=1)
    estilo: list[Any] = [
        ("BACKGROUND", (0, 0), (-1, 0), GRAFITE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDA),
    ]
    for i in range(1, len(corpo)):
        if i % 2 == 0:
            estilo.append(("BACKGROUND", (0, i), (-1, i), CLARO))
    # Realce de linha crítica.
    for i, linha in enumerate(secao.linhas, start=1):
        if linha.destaque:
            estilo.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff4e5")))
            estilo.append(("LINEBEFORE", (0, i), (0, i), 2, AMBAR))
    t.setStyle(TableStyle(estilo))
    return t


def _grafico_barras(
    rotulo: str,
    valores: list[float],
    categorias: list[str],
    largura: float,
) -> Table | None:
    """Gráfico de barras horizontais desenhado como tabela.

    Sem matplotlib: as barras são células coloridas com largura proporcional.
    Isso mantém a dependência leve e garante que o gráfico acompanhe a paginação
    do documento.
    """
    if not valores:
        return None
    total = max(valores) or 1

    linhas: list[list[Any]] = []
    for valor, categoria in zip(valores, categorias, strict=False):
        fracao = max(0.02, float(valor) / float(total))
        barra = Table([[""]], colWidths=[(largura - 150) * fracao], rowHeights=[9])
        barra.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), CIANO),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        linhas.append(
            [
                Paragraph(_escapar(categoria)[:34], _ESTILOS["celula"]),
                barra,
                Paragraph(f"{valor:,.0f}".replace(",", "."), _ESTILOS["celula"]),
            ]
        )

    if not linhas:
        return None

    t = Table(
        linhas,
        colWidths=[110, largura - 160, 50],
        hAlign="LEFT",
    )
    t.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LINEBELOW", (0, 0), (-1, -1), 0.3, BORDA),
            ]
        )
    )
    return t


_ESTILOS = _estilos()


def _rodape_factory(relatorio: RelatorioOut) -> Any:
    """Cria a função de rodapé com os dados do relatório capturados."""

    def desenhar(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setStrokeColor(BORDA)
        canvas.setLineWidth(0.5)
        y = MARGEM - 4 * mm
        canvas.line(MARGEM, y + 10, PAGE_W - MARGEM, y + 10)

        canvas.setFont("Helvetica", 6.8)
        canvas.setFillColor(ARDOSIA)
        canvas.drawString(
            MARGEM,
            y,
            f"{relatorio.id} · {relatorio.titulo[:70]}",
        )
        canvas.drawRightString(
            PAGE_W - MARGEM,
            y,
            f"Página {doc.page}",
        )
        canvas.setFont("Helvetica", 6.2)
        canvas.drawString(
            MARGEM,
            y - 7,
            (
                f"Período: {relatorio.periodo_de[:10]} a "
                f"{relatorio.periodo_ate[:10]} · "
                f"Gerado: {relatorio.gerado_em[:19].replace('T', ' ')} UTC · "
                f"Template {relatorio.versao_template}"
            ),
        )
        canvas.restoreState()

    return desenhar


def renderizar_pdf(relatorio: RelatorioOut) -> bytes:
    """Renderiza o relatório em PDF. Devolve os bytes."""
    buffer = io.BytesIO()
    est = _ESTILOS
    largura_util = PAGE_W - 2 * MARGEM

    doc = BaseDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGEM,
        rightMargin=MARGEM,
        topMargin=MARGEM,
        bottomMargin=MARGEM,
        title=relatorio.titulo,
        author="FlexCurtail",
        subject=f"Relatório {relatorio.tipo}",
        creator="FlexCurtail · Energy Intelligence",
    )

    frame = Frame(
        MARGEM,
        MARGEM,
        largura_util,
        PAGE_H - 2 * MARGEM - 8 * mm,
        id="corpo",
        showBoundary=0,
    )
    doc.addPageTemplates(
        [
            PageTemplate(
                id="pagina",
                frames=[frame],
                onPage=_rodape_factory(relatorio),
            )
        ]
    )

    fluxo: list[Any] = []

    # ---------------------------------------------------------------- capa
    fluxo.append(Paragraph(_escapar(relatorio.titulo), est["titulo"]))

    meta = (
        f"<b>{_escapar(relatorio.tipo)}</b> · "
        f"Período {relatorio.periodo_de[:10]} a {relatorio.periodo_ate[:10]}"
    )
    if relatorio.subsistema:
        meta += f" · Subsistema {_escapar(relatorio.subsistema)}"
    fluxo.append(Paragraph(meta, est["subtitulo"]))

    # Faixa de estado: deixa explícito se há IA.
    if relatorio.interpretacao is not None:
        faixa_txt = (
            "<b>Relatório completo</b> — indicadores determinísticos e seção "
            "interpretativa assistida por IA."
        )
        faixa_cor = ESMERALDA
    elif relatorio.estado.estado == "SEM_DADOS":
        faixa_txt = (
            "<b>Sem dados</b> — o período informado não possui associações."
        )
        faixa_cor = AMBAR
    else:
        faixa_txt = (
            "<b>Gerado sem interpretação por IA</b> — os indicadores "
            "determinísticos são completos e verificáveis. A ausência da seção "
            "interpretativa está registrada abaixo."
        )
        faixa_cor = AMBAR

    faixa = Table(
        [[Paragraph(faixa_txt, est["corpo"])]],
        colWidths=[largura_util],
    )
    faixa.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CLARO),
                ("LINEBEFORE", (0, 0), (0, -1), 3, faixa_cor),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    fluxo.append(faixa)
    fluxo.append(Spacer(1, 6))

    if relatorio.estado.detalhe:
        fluxo.append(Paragraph(_escapar(relatorio.estado.detalhe), est["nota"]))
        fluxo.append(Spacer(1, 4))

    # ------------------------------------------------------------- seções
    for secao in relatorio.secoes:
        bloco: list[Any] = [Paragraph(_escapar(secao.titulo), est["secao"])]
        if secao.texto:
            bloco.append(Paragraph(_escapar(secao.texto), est["corpo"]))
        if secao.natureza == "INTERPRETATIVA":
            aviso = Paragraph(
                "Seção interpretativa: produzida por modelo de linguagem a "
                "partir dos indicadores acima. Não contém números novos e não "
                "altera nenhum resultado determinístico.",
                est["nota"],
            )
            bloco.append(aviso)

        fluxo.append(KeepTogether(bloco))

        if secao.kpis:
            fluxo.append(_tabela_kpis(secao.kpis, est))
            fluxo.append(Spacer(1, 6))

        tabela = _tabela_dados(secao, est)
        if tabela is not None:
            fluxo.append(tabela)
            fluxo.append(Spacer(1, 6))

        for serie in secao.series:
            grafico = _grafico_barras(
                serie.rotulo, serie.valores, serie.categorias, largura_util
            )
            if grafico is not None:
                fluxo.append(
                    Paragraph(_escapar(serie.rotulo), est["kpi_rotulo"])
                )
                fluxo.append(grafico)
                fluxo.append(Spacer(1, 6))

    # ----------------------------------------------------- fontes e notas
    if relatorio.fontes:
        fluxo.append(Paragraph("Fontes de dados", est["secao"]))
        corpo: list[list[Any]] = [
            [
                Paragraph("Tabela", est["celula_cab"]),
                Paragraph("Descrição", est["celula_cab"]),
                Paragraph("Registros", est["celula_cab"]),
            ]
        ]
        for f in relatorio.fontes:
            corpo.append(
                [
                    Paragraph(_escapar(f.tabela), est["celula"]),
                    Paragraph(_escapar(f.descricao), est["celula"]),
                    Paragraph(f"{f.registros:,}".replace(",", "."), est["celula"]),
                ]
            )
        t = Table(
            corpo,
            colWidths=[largura_util * 0.22, largura_util * 0.60, largura_util * 0.18],
            repeatRows=1,
        )
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), GRAFITE),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDA),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        fluxo.append(t)
        fluxo.append(Spacer(1, 6))

    if relatorio.limitacoes_dados:
        fluxo.append(Paragraph("Limitações dos dados", est["secao"]))
        for lim in relatorio.limitacoes_dados:
            fluxo.append(Paragraph(f"• {_escapar(lim)}", est["nota"]))
        fluxo.append(Spacer(1, 4))

    if relatorio.notas:
        fluxo.append(Paragraph("Notas metodológicas", est["secao"]))
        for nota in relatorio.notas:
            fluxo.append(
                Paragraph(
                    f"<b>{_escapar(nota.titulo)}.</b> {_escapar(nota.texto)}",
                    est["nota"],
                )
            )

    # -------------------------------------------------- bloco de encerramento
    fluxo.append(Spacer(1, 10))
    encerramento = Table(
        [
            [
                Paragraph(
                    f"<b>Identificação:</b> {_escapar(relatorio.id)}<br/>"
                    f"<b>Gerado em:</b> "
                    f"{relatorio.gerado_em[:19].replace('T', ' ')} UTC<br/>"
                    f"<b>Template:</b> {_escapar(relatorio.versao_template)}<br/>"
                    f"<b>Assinatura:</b> {_escapar(relatorio.assinatura[:32])}…",
                    est["rodape"],
                )
            ]
        ],
        colWidths=[largura_util],
    )
    encerramento.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CLARO),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDA),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    fluxo.append(encerramento)

    doc.build(fluxo)
    pdf = buffer.getvalue()
    buffer.close()
    return pdf


def nome_arquivo(relatorio: RelatorioOut) -> str:
    """Nome de download determinístico."""
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    tipo = relatorio.tipo.lower()
    return f"flexcurtail-{tipo}-{stamp}-{relatorio.id[-8:]}.pdf"
