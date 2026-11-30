"""Gemini Copilot — orquestração de tool calling.

## Fluxo

```
pergunta
  → carrega histórico da conversa (limitado)
  → envia ao Gemini com as declarações de ferramentas
  → modelo pede ferramenta(s)?
      sim → valida nome e argumentos → executa (read-only) → devolve resultado
            → repete, até o limite de turnos
      não → resposta final
  → persiste mensagem e devolve
```

## Limites de segurança

| Limite | Valor | Por quê |
|---|---|---|
| `MAX_TURNOS` | 4 | Um turno = uma ida ao provedor. Mais que isso é loop. |
| `MAX_FERRAMENTAS_POR_TURNO` | 3 | O modelo pode pedir várias; acima disso é excesso |
| `MAX_HISTORICO` | 12 mensagens | Contexto cresce e o custo junto |
| `MAX_CHAMADAS_TOTAIS` | 6 | Teto absoluto por pergunta |

O contador é **cumulativo por pergunta**. Sem ele, um modelo que pede uma
ferramenta por turno poderia rodar `MAX_TURNOS × MAX_FERRAMENTAS` vezes.

## Garantia de leitura

O orquestrador só chama `executar_ferramenta`, que só existe em
`copilot_tools`. Não há caminho de código aqui que escreva em tabela de
domínio — apenas em `copilot_message` e `copilot_conversation`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas_copilot import (
    EstadoCopilot,
    RespostaCopilot,
    UsoFerramenta,
)
from app.application.copilot_tools import (
    declaracoes_para_gemini,
    executar_ferramenta,
    nome_ferramenta_valido,
)
from app.core.config import get_settings
from app.core.errors import LimiteExcedido, NaoEncontrado
from app.infrastructure.gemini import GeminiCliente
from app.infrastructure.gemini_tools import (
    gerar_com_tools,
    turno_funcao,
    turno_modelo,
)
from app.persistence.schema import CopilotConversation, CopilotMessage

__all__ = ["CopilotGemini", "VERSION_PROMPT_COPILOT"]

VERSION_PROMPT_COPILOT = "copilot-v1"

#: Turnos (idas ao provedor) por pergunta.
MAX_TURNOS = 4
#: Ferramentas executadas num único turno.
MAX_FERRAMENTAS_POR_TURNO = 3
#: Chamadas totais de ferramenta por pergunta (teto absoluto).
MAX_CHAMADAS_TOTAIS = 6
#: Mensagens de histórico enviadas ao modelo.
MAX_HISTORICO = 12

PROMPT_SISTEMA_COPILOT = """Você é o Copilot do FlexCurtail, plataforma de \
reconciliação de dados do setor elétrico brasileiro.

Você tem ferramentas de LEITURA para consultar o sistema. Use-as quando a \
pergunta exigir dados do FlexCurtail.

Regras invioláveis:
1. Você NÃO tem ferramentas de escrita. Não prometa criar, alterar ou apagar \
nada.
2. Baseie afirmações sobre o sistema nos resultados das ferramentas. Se não \
consultou, diga que está respondendo por conhecimento geral.
3. Se uma ferramenta retornar vazio, diga que não encontrou dados — não \
invente números, ids ou eventos.
4. Nunca altere ou conteste o veredito de uma reconciliação. O motor \
determinístico decide; você relata.
5. Apresente período e unidade quando disponíveis.
6. Separe o que os dados mostram do que você infere. Inferência é hipótese.
7. Português do Brasil, tom técnico e direto. Sem preâmbulo."""


@dataclass
class ResultadoCopilot:
    """Resultado interno, antes de virar resposta HTTP."""

    conversa_id: str
    resposta: str
    ferramentas: list[UsoFerramenta] = field(default_factory=list)
    estado: str = "CONCLUIDA"
    detalhe: str = ""
    tokens_entrada: int = 0
    tokens_saida: int = 0
    duracao_ms: int = 0
    turnos: int = 0
    limitacoes: list[str] = field(default_factory=list)


class CopilotGemini:
    """Orquestra a conversa: histórico → modelo → ferramentas → resposta."""

    def __init__(
        self,
        session: Session,
        *,
        cliente: GeminiCliente | None = None,
    ) -> None:
        self.s = session
        self.cliente = cliente or GeminiCliente()
        #: Ultimo instante gravado nesta instancia. Garante `criado_em`
        #: estritamente crescente mesmo quando duas mensagens sao gravadas no
        #: mesmo microssegundo (caso comum: pergunta + resposta).
        self._ultimo_instante: datetime | None = None
        self.config = get_settings()

    # ============================================================== CONVERSAS
    def obter_ou_criar_conversa(
        self, *, usuario_id: str, conversa_id: str | None, titulo: str = ""
    ) -> CopilotConversation:
        """Recupera a conversa do próprio usuário, ou cria uma nova.

        Isolamento: a busca filtra por `usuario_id`. Pedir o id de outra pessoa
        devolve 404, não a conversa alheia.
        """
        agora = datetime.now(UTC)
        if conversa_id:
            conv = self.s.execute(
                select(CopilotConversation).where(
                    CopilotConversation.id == conversa_id,
                    CopilotConversation.usuario_id == usuario_id,
                )
            ).scalars().first()
            if conv is None:
                raise NaoEncontrado("conversa", conversa_id)
            return conv

        conv = CopilotConversation(
            id=f"CV-{uuid4().hex[:16]}",
            usuario_id=usuario_id,
            titulo=(titulo or "Nova conversa")[:160],
            criado_em=agora,
            atualizado_em=agora,
        )
        self.s.add(conv)
        self.s.flush()
        return conv

    def historico(
        self, conversa_id: str, *, limite: int = MAX_HISTORICO
    ) -> list[CopilotMessage]:
        """Últimas N mensagens, em ordem cronológica."""
        linhas = list(
            self.s.execute(
                select(CopilotMessage)
                .where(CopilotMessage.conversa_id == conversa_id)
                .order_by(CopilotMessage.criado_em.desc())
                .limit(limite)
            ).scalars()
        )
        return list(reversed(linhas))

    # ================================================================ LIMITES
    def verificar_limites(self, usuario_id: str) -> None:
        agora = datetime.now(UTC)
        janela = agora - timedelta(hours=1)
        inicio_dia = agora.replace(hour=0, minute=0, second=0, microsecond=0)

        na_hora = int(
            self.s.execute(
                select(func.count())
                .select_from(CopilotMessage)
                .where(
                    CopilotMessage.papel == "user",
                    CopilotMessage.criado_em >= janela,
                )
            ).scalar_one()
        )
        no_dia = int(
            self.s.execute(
                select(func.count())
                .select_from(CopilotMessage)
                .where(
                    CopilotMessage.papel == "user",
                    CopilotMessage.criado_em >= inicio_dia,
                )
            ).scalar_one()
        )

        if na_hora >= self.config.gemini_limite_por_hora:
            raise LimiteExcedido()
        if no_dia >= self.config.gemini_limite_por_dia:
            raise LimiteExcedido()

    # =========================================================== ORQUESTRAÇÃO
    def conversar(
        self,
        *,
        usuario_id: str,
        mensagem: str,
        conversa_id: str | None = None,
        forcar: bool = False,
    ) -> ResultadoCopilot:
        """Executa uma pergunta. Nunca levanta exceção de provedor."""
        conversa = self.obter_ou_criar_conversa(
            usuario_id=usuario_id, conversa_id=conversa_id, titulo=mensagem
        )

        self.verificar_limites(usuario_id)

        # Persiste a pergunta ANTES de chamar o provedor: se a chamada falhar,
        # o usuário ainda vê o que perguntou.
        self._gravar_mensagem(conversa.id, "user", mensagem, [])

        historico = self.historico(conversa.id)
        turnos = self._montar_turnos(historico)

        if not self.cliente.configurado:
            resposta = ResultadoCopilot(
                conversa_id=conversa.id,
                resposta="",
                estado="CONFIGURACAO_AUSENTE",
                detalhe=(
                    "FLEXCURTAIL_GEMINI_API_KEY ausente. A pergunta foi "
                    "registrada, mas nenhuma resposta foi gerada."
                ),
            )
            self._gravar_mensagem(conversa.id, "assistant", resposta.detalhe, [])
            return resposta

        return self._executar(conversa, turnos)

    def _executar(
        self, conversa: CopilotConversation, turnos: list[dict[str, Any]]
    ) -> ResultadoCopilot:
        import time

        inicio = time.monotonic()
        declaracoes = declaracoes_para_gemini()
        usadas: list[UsoFerramenta] = []
        total_entrada = 0
        total_saida = 0
        n_turno = 0

        while n_turno < MAX_TURNOS:
            n_turno += 1
            r = gerar_com_tools(
                self.cliente,
                prompt_sistema=PROMPT_SISTEMA_COPILOT,
                historico=turnos,
                declaracoes=declaracoes,
                # Orçamento da RESPOSTA, não limite de ferramentas. O Copilot
                # costuma precisar de 2 turnos (pedir ferramenta + responder),
                # então a resposta final compete com o raciocínio do turno.
                max_tokens_saida=self.config.gemini_max_tokens_copilot,
            )
            total_entrada += r.tokens_entrada
            total_saida += r.tokens_saida

            if not r.ok:
                return self._finalizar(
                    conversa,
                    texto="",
                    estado=r.estado,
                    detalhe=r.detalhe,
                    usadas=usadas,
                    entrada=total_entrada,
                    saida=total_saida,
                    duracao=int((time.monotonic() - inicio) * 1000),
                    turnos=n_turno,
                )

            # --- sem ferramentas: resposta final
            if not r.chamadas:
                limitacoes = []
                if not usadas:
                    limitacoes.append(
                        "Esta resposta nao consultou os dados do sistema: "
                        "baseia-se em conhecimento geral."
                    )
                return self._finalizar(
                    conversa,
                    texto=r.texto,
                    estado="CONCLUIDA",
                    detalhe="",
                    usadas=usadas,
                    entrada=total_entrada,
                    saida=total_saida,
                    duracao=int((time.monotonic() - inicio) * 1000),
                    turnos=n_turno,
                    limitacoes=limitacoes,
                )

            # --- pediu mais ferramentas do que o permitido
            if len(r.chamadas) > MAX_FERRAMENTAS_POR_TURNO:
                return self._finalizar(
                    conversa,
                    texto="",
                    estado="LIMITE_FERRAMENTAS",
                    detalhe=(
                        f"O modelo pediu {len(r.chamadas)} ferramentas num "
                        f"turno; o limite e {MAX_FERRAMENTAS_POR_TURNO}."
                    ),
                    usadas=usadas,
                    entrada=total_entrada,
                    saida=total_saida,
                    duracao=int((time.monotonic() - inicio) * 1000),
                    turnos=n_turno,
                )

            # --- executa
            turnos.append(turno_modelo(r))
            for chamada in r.chamadas:
                if len(usadas) >= MAX_CHAMADAS_TOTAIS:
                    break

                t0 = time.monotonic()
                # `executar_ferramenta` já rejeita nome fora do registro
                # (devolve `{"erro": "FERRAMENTA_INEXISTENTE"}`), então não há
                # caminho em que uma ferramenta não autorizada seja executada.
                # A verificação abaixo existe para o REGISTRO de auditoria:
                # distinguir "o modelo pediu algo que não existe" de "a
                # ferramenta falhou na consulta".
                autorizada = nome_ferramenta_valido(chamada.nome)
                resultado = executar_ferramenta(
                    self.s, chamada.nome, chamada.argumentos
                )

                erro = resultado.get("erro") if isinstance(resultado, dict) else None
                dados = resultado.get("dados") if isinstance(resultado, dict) else None
                linhas = 0
                if isinstance(dados, list):
                    linhas = len(dados)
                elif isinstance(dados, dict):
                    linhas = 1 if dados else 0

                motivo = (
                    None
                    if autorizada
                    else "ferramenta nao autorizada (fora do registro)"
                )
                usadas.append(
                    UsoFerramenta(
                        nome=chamada.nome,
                        argumentos=chamada.argumentos,
                        sucesso=autorizada and erro is None,
                        linhas=linhas,
                        erro=motivo or (str(erro) if erro else None),
                        duracao_ms=int((time.monotonic() - t0) * 1000),
                    )
                )

                # O nome em `functionResponse.name` DEVE ser idêntico ao do
                # `functionCall.name`; a API usa essa correspondência para
                # associar a resposta à chamada.
                turnos.append(turno_funcao(chamada.nome, resultado))

        # --- esgotou turnos sem resposta final
        return self._finalizar(
            conversa,
            texto="",
            estado="LIMITE_FERRAMENTAS",
            detalhe=(
                f"A conversa atingiu o limite de {MAX_TURNOS} turnos sem "
                "concluir. Tente uma pergunta mais especifica."
            ),
            usadas=usadas,
            entrada=total_entrada,
            saida=total_saida,
            duracao=int((time.monotonic() - inicio) * 1000),
            turnos=n_turno,
        )

    # ------------------------------------------------------------- auxiliares
    def _montar_turnos(self, historico: list[CopilotMessage]) -> list[dict[str, Any]]:
        """Converte histórico neutro no formato de `contents` da API."""
        turnos: list[dict[str, Any]] = []
        for msg in historico:
            papel = "user" if msg.papel == "user" else "model"
            turnos.append({"role": papel, "parts": [{"text": msg.conteudo}]})
        return turnos

    def _gravar_mensagem(
        self,
        conversa_id: str,
        papel: str,
        conteudo: str,
        ferramentas: list[UsoFerramenta],
        *,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
    ) -> None:
        # Timestamps MONOTONICOS dentro da mesma instancia.
        #
        # Duas mensagens gravadas no mesmo microssegundo saiam com
        # `criado_em` identico, e o `order_by(criado_em)` devolvia ordem
        # arbitraria — o historico enviado ao modelo podia virar
        # `assistant` antes de `user`, quebrando a continuidade da conversa.
        #
        # Garantimos que cada mensagem tenha um instante estritamente maior
        # que a anterior desta conversa.
        agora = datetime.now(UTC)
        if self._ultimo_instante is not None and agora <= self._ultimo_instante:
            agora = self._ultimo_instante + timedelta(microseconds=1)
        self._ultimo_instante = agora
        self.s.add(
            CopilotMessage(
                id=f"CM-{uuid4().hex[:16]}",
                conversa_id=conversa_id,
                papel=papel,
                conteudo=conteudo[:8000],
                ferramentas_json=(
                    json.dumps(
                        [f.model_dump() for f in ferramentas], ensure_ascii=False
                    )
                    if ferramentas
                    else None
                ),
                tokens_entrada=tokens_entrada,
                tokens_saida=tokens_saida,
                criado_em=agora,
            )
        )
        conv = self.s.execute(
            select(CopilotConversation).where(CopilotConversation.id == conversa_id)
        ).scalars().first()
        if conv is not None:
            conv.atualizado_em = agora
        self.s.flush()

    def _finalizar(
        self,
        conversa: CopilotConversation,
        *,
        texto: str,
        estado: str,
        detalhe: str,
        usadas: list[UsoFerramenta],
        entrada: int,
        saida: int,
        duracao: int,
        turnos: int,
        limitacoes: list[str] | None = None,
    ) -> ResultadoCopilot:
        conteudo = texto or detalhe or "(sem resposta)"
        self._gravar_mensagem(
            conversa.id,
            "assistant",
            conteudo,
            usadas,
            tokens_entrada=entrada,
            tokens_saida=saida,
        )
        return ResultadoCopilot(
            conversa_id=conversa.id,
            resposta=conteudo,
            ferramentas=usadas,
            estado=estado,
            detalhe=detalhe,
            tokens_entrada=entrada,
            tokens_saida=saida,
            duracao_ms=duracao,
            turnos=turnos,
            limitacoes=limitacoes or [],
        )



def montar_resposta(r: ResultadoCopilot) -> RespostaCopilot:
    """Converte o resultado interno no contrato HTTP."""
    return RespostaCopilot(
        conversa_id=r.conversa_id,
        resposta=r.resposta,
        ferramentas_usadas=r.ferramentas,
        fundamentada_em_dados=any(f.sucesso for f in r.ferramentas),
        limitacoes=r.limitacoes,
        estado=EstadoCopilot(
            estado=r.estado,  # type: ignore[arg-type]
            detalhe=r.detalhe,
            versao_prompt=VERSION_PROMPT_COPILOT,
            gerado_em=datetime.now(UTC).isoformat(),
            duracao_ms=r.duracao_ms,
            turnos=r.turnos,
        ),
        uso={
            "entrada": r.tokens_entrada,
            "saida": r.tokens_saida,
            "total": r.tokens_entrada + r.tokens_saida,
            "modelo": "",
        },
    )
