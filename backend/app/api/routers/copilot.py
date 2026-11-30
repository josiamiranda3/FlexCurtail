"""Router do Gemini Copilot.

Endpoints separados do `operacao.py` porque o Copilot é uma superfície própria
(conversa, não recurso de domínio). O router de operação já concentra 20 rotas;
acrescentar mais três ali dificultaria a leitura.

Todos exigem sessão autenticada. Nenhum aceita identificador de usuário no
corpo — o usuário vem do token, nunca do payload. Isso impede que alguém
consulte a conversa de outra pessoa passando outro id.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import Sessao, UsuarioAtual
from app.api.schemas_copilot import (
    ConversaOut,
    MensagemIn,
    MensagemOut,
    RespostaCopilot,
    UsoFerramenta,
)
from app.application.copilot_gemini import (
    MAX_HISTORICO,
    CopilotGemini,
    montar_resposta,
)
from app.application.copilot_tools import REGISTRO
from app.core.errors import NaoEncontrado
from app.persistence.schema import CopilotConversation, CopilotMessage

router = APIRouter()


@router.get(
    "/copilot/tools",
    summary="Ferramentas de leitura disponiveis ao Copilot",
)
def listar_ferramentas(_: UsuarioAtual) -> dict[str, object]:
    """Lista as ferramentas registradas.

    Existe para auditoria: o usuário pode ver exatamente o que a IA pode
    consultar. Todas são somente leitura.
    """
    return {
        "total": len(REGISTRO),
        "somente_leitura": True,
        "ferramentas": [
            {"nome": f.nome, "descricao": f.descricao, "schema": f.schema}
            for f in REGISTRO.values()
        ],
    }


@router.post(
    "/copilot/chat",
    response_model=RespostaCopilot,
    summary="Enviar mensagem ao Copilot",
)
def conversar(
    corpo: MensagemIn,
    session: Sessao,
    usuario: UsuarioAtual,
) -> RespostaCopilot:
    """Envia uma pergunta e devolve a resposta.

    `conversa_id` ausente cria uma conversa nova. O id devolvido deve ser
    reenviado nas perguntas seguintes para manter a continuidade.
    """
    copilot = CopilotGemini(session)
    resultado = copilot.conversar(
        usuario_id=usuario.id,
        mensagem=corpo.mensagem,
        conversa_id=corpo.conversa_id,
        forcar=corpo.forcar,
    )
    return montar_resposta(resultado)


@router.get(
    "/copilot/conversations/{conversa_id}",
    response_model=ConversaOut,
    summary="Historico de uma conversa",
)
def obter_conversa(
    conversa_id: str,
    session: Sessao,
    usuario: UsuarioAtual,
) -> ConversaOut:
    """Devolve o histórico. Só a conversa do próprio usuário."""
    conv = session.query(CopilotConversation).filter(
        CopilotConversation.id == conversa_id,
        CopilotConversation.usuario_id == usuario.id,
    ).first()
    if conv is None:
        raise NaoEncontrado("conversa", conversa_id)

    mensagens = (
        session.query(CopilotMessage)
        .filter(CopilotMessage.conversa_id == conversa_id)
        .order_by(CopilotMessage.criado_em)
        .limit(MAX_HISTORICO * 4)
        .all()
    )

    saida: list[MensagemOut] = []
    for m in mensagens:
        ferramentas: list[UsoFerramenta] = []
        if m.ferramentas_json:
            import json

            try:
                bruto = json.loads(m.ferramentas_json)
                if isinstance(bruto, list):
                    ferramentas = [
                        UsoFerramenta(**f) for f in bruto if isinstance(f, dict)
                    ]
            except (ValueError, TypeError):
                ferramentas = []
        saida.append(
            MensagemOut(
                papel="user" if m.papel == "user" else "assistant",
                conteudo=m.conteudo,
                criado_em=m.criado_em.isoformat(),
                ferramentas=ferramentas,
            )
        )

    return ConversaOut(
        conversa_id=conv.id,
        titulo=conv.titulo,
        criado_em=conv.criado_em.isoformat(),
        atualizado_em=conv.atualizado_em.isoformat(),
        mensagens=saida,
    )
