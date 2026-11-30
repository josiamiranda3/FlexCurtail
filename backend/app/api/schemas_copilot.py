"""Contratos do Gemini Copilot.

## O que o Copilot devolve

Diferente do Analyst e do Intelligence, a resposta do Copilot é
**conversacional**: um texto que pode ter sido fundamentado em zero, uma ou
várias consultas.

Por isso a resposta carrega `ferramentas_usadas` — a lista de quais consultas
alimentaram aquela resposta. Sem isso, o usuário não tem como saber se o texto
veio de dados ou de conhecimento geral do modelo.

## Transparência

`fundamentada_em_dados` distingue os dois casos explicitamente:

- `True` — houve pelo menos uma ferramenta executada com sucesso.
- `False` — a resposta é conhecimento geral ou o modelo disse que não achou.

Isso não é decoração: é o que impede o Copilot de parecer mais informado do que
é.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "MensagemIn",
    "ConversaIn",
    "MensagemOut",
    "UsoFerramenta",
    "RespostaCopilot",
    "ConversaOut",
    "EstadoCopilotValor",
    "EstadoCopilot",
]


EstadoCopilotValor = Literal[
    "CONCLUIDA",
    "CONFIGURACAO_AUSENTE",
    "FALHA_PROVEDOR",
    "QUOTA_EXCEDIDA",
    "RESPOSTA_INVALIDA",
    "LIMITE_EXCEDIDO",
    "CIRCUITO_ABERTO",
    "LIMITE_FERRAMENTAS",
    "CONVERSA_NAO_ENCONTRADA",
]


class MensagemIn(BaseModel):
    """Uma pergunta do usuário."""

    model_config = ConfigDict(extra="forbid")

    mensagem: str = Field(min_length=1, max_length=2000)
    #: Conversa existente. Ausente = cria nova.
    conversa_id: str | None = Field(default=None, max_length=80)
    #: Força nova resposta ignorando cache de conversa.
    forcar: bool = False


class ConversaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titulo: str | None = Field(default=None, max_length=160)


class UsoFerramenta(BaseModel):
    """Registro de uma ferramenta executada nesta resposta."""

    model_config = ConfigDict(extra="forbid")

    nome: str
    argumentos: dict[str, Any] = Field(default_factory=dict)
    sucesso: bool
    linhas: int = 0
    erro: str | None = None
    duracao_ms: int = 0


class MensagemOut(BaseModel):
    """Mensagem do histórico."""

    model_config = ConfigDict(extra="forbid")

    papel: Literal["user", "assistant"]
    conteudo: str
    criado_em: str
    ferramentas: list[UsoFerramenta] = Field(default_factory=list)


class RespostaCopilot(BaseModel):
    """Resposta a uma pergunta."""

    model_config = ConfigDict(extra="forbid")

    conversa_id: str
    resposta: str

    #: As consultas que alimentaram a resposta. Vazio = sem dados do sistema.
    ferramentas_usadas: list[UsoFerramenta] = Field(default_factory=list)
    #: A resposta cita pelo menos uma consulta bem-sucedida?
    fundamentada_em_dados: bool = False
    #: Avisos honestos sobre limitação da resposta.
    limitacoes: list[str] = Field(default_factory=list)

    estado: EstadoCopilot
    uso: dict[str, Any] = Field(default_factory=dict)


class EstadoCopilot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estado: EstadoCopilotValor
    detalhe: str = ""
    versao_prompt: str = "copilot-v1"
    gerado_em: str
    duracao_ms: int = 0
    turnos: int = 0


class ConversaOut(BaseModel):
    """Conversa com histórico."""

    model_config = ConfigDict(extra="forbid")

    conversa_id: str
    titulo: str
    criado_em: str
    atualizado_em: str
    mensagens: list[MensagemOut] = Field(default_factory=list)
