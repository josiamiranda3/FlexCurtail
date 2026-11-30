"""Router de Relatórios Inteligentes.

Endpoints separados do `operacao.py` — relatório é documento, não recurso de
domínio. O router de operação já concentra 20 rotas.

Todos exigem sessão. O `usuario_id` vem SEMPRE do token, nunca do corpo: um
usuário não consulta relatório de outro nem sabendo o id.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.deps import Sessao, UsuarioAtual
from app.api.schemas_relatorios import (
    ListaRelatoriosOut,
    RelatorioIn,
    RelatorioOut,
    TipoRelatorio,
)
from app.application.relatorios_pdf import nome_arquivo, renderizar_pdf
from app.application.relatorios_servico import ServicoRelatorios
from app.core.errors import NaoProcessavel

router = APIRouter()


def _parse_data(valor: str | None, campo: str) -> datetime | None:
    """ISO 8601 com fuso obrigatório. Formato inválido vira 422."""
    if valor is None or not valor.strip():
        return None
    try:
        lido = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        raise NaoProcessavel(
            f"campo '{campo}' nao esta em ISO 8601: {valor!r}"
        ) from None
    if lido.tzinfo is None:
        raise NaoProcessavel(
            f"campo '{campo}' precisa de fuso horario (ex.: 2025-09-01T00:00:00Z)"
        )
    return lido


@router.post(
    "/reports",
    response_model=RelatorioOut,
    summary="Gerar relatório",
)
def gerar_relatorio(
    corpo: RelatorioIn,
    session: Sessao,
    usuario: UsuarioAtual,
) -> RelatorioOut:
    """Gera um relatório e o persiste.

    A interpretação por IA é opcional. Sem chave configurada, ou com o provedor
    indisponível, o relatório é gerado com os indicadores determinísticos e a
    ausência da seção interpretativa fica explícita em `estado`.

    ## Correção C (29/11) — o relatório não era persistido

    O serviço insere o `Report` e faz `flush()`, mas **quem confirma a
    transação é a rota** — contrato documentado em `dependencia_sessao`:

        "A rota faz `commit()` quando a operação é mutável."

    A rota não chamava `commit()`. A dependência, ao encerrar, executa
    `rollback()`; o relatório era inserido e descartado. Sintomas:

    - `GET /reports/{id}` → 404 (o registro não existia)
    - `GET /reports/{id}/export` → 404, sem PDF
    - `GET /reports` → histórico sempre vazio

    O `flush()` do serviço não é suficiente: ele envia o `INSERT` à transação
    e obtém o id, mas nada é durável antes do `commit()`.

    **Onde ficou a responsabilidade:** o `commit()` está aqui, não no serviço.
    Isso mantém o padrão do projeto (serviço opera na sessão, rota delimita a
    transação) e permite que uma falha posterior na mesma requisição desfaça
    tudo — a dependência faz `rollback()` no `finally`.
    """
    de = _parse_data(corpo.de, "de")
    ate = _parse_data(corpo.ate, "ate")
    if de is not None and ate is not None and de >= ate:
        raise NaoProcessavel("inicio deve ser anterior ao fim")

    servico = ServicoRelatorios(session)
    relatorio = servico.gerar(
        usuario_id=usuario.id,
        tipo=corpo.tipo,
        de=de,
        ate=ate,
        subsistema=corpo.subsistema,
        incluir_ia=corpo.incluir_ia,
    )
    # Sem isto o `rollback()` da dependência descarta o relatório recém-criado.
    session.commit()
    return relatorio


@router.get(
    "/reports",
    response_model=ListaRelatoriosOut,
    summary="Listar relatórios",
)
def listar_relatorios(
    session: Sessao,
    usuario: UsuarioAtual,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    tipo: Annotated[TipoRelatorio | None, Query()] = None,
) -> ListaRelatoriosOut:
    """Relatórios do próprio usuário, mais recentes primeiro."""
    servico = ServicoRelatorios(session)
    itens, total = servico.listar(
        usuario_id=usuario.id, page=page, page_size=page_size, tipo=tipo
    )
    total_paginas = (total + page_size - 1) // page_size if page_size else 0
    return ListaRelatoriosOut(
        items=itens,
        page=page,
        pageSize=page_size,
        total=total,
        totalPages=total_paginas,
        hasNext=page < total_paginas,
    )


@router.get(
    "/reports/{relatorio_id}",
    response_model=RelatorioOut,
    summary="Obter relatório",
)
def obter_relatorio(
    relatorio_id: str,
    session: Sessao,
    usuario: UsuarioAtual,
) -> RelatorioOut:
    """Relatório congelado no instante da geração.

    Não reflete alterações posteriores do banco — é registro datado, não
    consulta.
    """
    return ServicoRelatorios(session).obter(
        usuario_id=usuario.id, relatorio_id=relatorio_id
    )


@router.get(
    "/reports/{relatorio_id}/export",
    summary="Exportar relatório em PDF",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "Documento PDF do relatório.",
        }
    },
)
def exportar_relatorio(
    relatorio_id: str,
    session: Sessao,
    usuario: UsuarioAtual,
    formato: Annotated[str, Query(pattern="^(pdf)$")] = "pdf",
) -> Response:
    """Exporta o relatório em PDF profissional.

    O PDF carrega cabeçalho, rodapé com identificação e período, seções com
    KPIs, tabelas, gráficos de barra, fontes, limitações e notas metodológicas.
    """
    relatorio = ServicoRelatorios(session).obter(
        usuario_id=usuario.id, relatorio_id=relatorio_id
    )
    pdf = renderizar_pdf(relatorio)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{nome_arquivo(relatorio)}"',
            # Expõe o nome ao JS; sem isso o navegador não consegue lê-lo em CORS.
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
