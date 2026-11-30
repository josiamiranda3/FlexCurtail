"""Repositorio em memoria — adaptador de teste e prototipacao.

Preservado da fundacao original (`repository.py`), com os imports corrigidos
(antes: `from ..domain.models import ...`, que exigia um pacote pai inexistente no
pacote entregue) e com as colecoes das novas entidades.

NAO e o repositorio de producao. O repositorio SQLAlchemy entra na Fase 2.
"""

from __future__ import annotations

from app.domain.audit import (
    GENESIS_HASH,
    ResultadoVerificacao,
    recalcular_hash,
    verificar_cadeia,
)
from app.domain.models import (
    ArtefatoBruto,
    AssociacaoEventoPreco,
    DiagnosticoValidacao,
    EventoAuditoria,
    ExecucaoCalculo,
    FonteBase,
    ObservacaoPreco,
    PremissaCenario,
    RegistroEvento,
    Usuario,
    VersaoFonte,
)

__all__ = ["InMemoryRepository"]


class InMemoryRepository:
    """Colecoes indexadas por chave primaria, com validacao de integridade.

    As validacoes reproduzem as constraints do banco: duplicidade e referencia
    inexistente falham na escrita, nao na leitura.
    """

    def __init__(self) -> None:
        self.fontes: dict[str, FonteBase] = {}
        self.eventos: dict[str, RegistroEvento] = {}
        self.precos: dict[str, ObservacaoPreco] = {}
        self.associacoes: dict[str, AssociacaoEventoPreco] = {}
        self.premissas: dict[str, PremissaCenario] = {}
        self.execucoes: dict[str, ExecucaoCalculo] = {}
        self.artefatos: dict[str, ArtefatoBruto] = {}
        self.versoes_fonte: dict[str, VersaoFonte] = {}
        self.diagnosticos: dict[str, DiagnosticoValidacao] = {}
        self.auditoria: list[EventoAuditoria] = []
        self.usuarios: dict[str, Usuario] = {}

    # ------------------------------------------------------------------ fontes
    def salvar_fonte(self, obj: FonteBase) -> None:
        if obj.fonte_id in self.fontes:
            raise ValueError("fonte duplicada")
        self.fontes[obj.fonte_id] = obj

    # ----------------------------------------------------------------- eventos
    def salvar_evento(self, obj: RegistroEvento) -> None:
        if obj.evento_id in self.eventos:
            raise ValueError("evento duplicado")
        if obj.fonte_id not in self.fontes:
            raise ValueError("fonte inexistente")
        self.eventos[obj.evento_id] = obj

    # ------------------------------------------------------------------ precos
    def salvar_preco(self, obj: ObservacaoPreco) -> None:
        if obj.observacao_id in self.precos:
            raise ValueError("preco duplicado")
        if obj.fonte_id not in self.fontes:
            raise ValueError("fonte inexistente")
        self.precos[obj.observacao_id] = obj

    # ------------------------------------------------------------ associacoes
    def salvar_associacao(self, obj: AssociacaoEventoPreco) -> None:
        if obj.associacao_id in self.associacoes:
            raise ValueError("associacao duplicada")
        if obj.evento_id not in self.eventos:
            raise ValueError("evento ou preco inexistente")
        # Uma associacao sem observacao so e valida quando o veredito nao depende
        # de preco (NO_MATCH / INSUFFICIENT_INFORMATION / SYNTHETIC).
        if obj.observacao_id and obj.observacao_id not in self.precos:
            raise ValueError("evento ou preco inexistente")
        self.associacoes[obj.associacao_id] = obj

    # -------------------------------------------------------------- premissas
    def salvar_premissa(self, obj: PremissaCenario) -> None:
        if obj.premissa_id in self.premissas:
            raise ValueError("premissa duplicada")
        if obj.associacao_id and obj.associacao_id not in self.associacoes:
            raise ValueError("associacao inexistente")
        self.premissas[obj.premissa_id] = obj

    # -------------------------------------------------------------- execucoes
    def salvar_execucao(self, obj: ExecucaoCalculo) -> None:
        if obj.execucao_id in self.execucoes:
            raise ValueError("execucao duplicada")
        if obj.evento_id not in self.eventos:
            raise ValueError("evento inexistente")
        self.execucoes[obj.execucao_id] = obj

    def recuperar_execucao(self, execucao_id: str) -> ExecucaoCalculo:
        return self.execucoes[execucao_id]

    # -------------------------------------------------------------- artefatos
    def salvar_artefato(self, obj: ArtefatoBruto) -> None:
        if obj.artefato_id in self.artefatos:
            raise ValueError("artefato duplicado")
        for existente in self.artefatos.values():
            if existente.hash_sha256 == obj.hash_sha256:
                raise ValueError("artefato com hash duplicado")
        self.artefatos[obj.artefato_id] = obj

    def artefato_por_hash(self, hash_sha256: str) -> ArtefatoBruto | None:
        for artefato in self.artefatos.values():
            if artefato.hash_sha256 == hash_sha256:
                return artefato
        return None

    # ---------------------------------------------------------- versoes fonte
    def salvar_versao_fonte(self, obj: VersaoFonte) -> None:
        if obj.versao_id in self.versoes_fonte:
            raise ValueError("versao duplicada")
        if obj.fonte_id not in self.fontes:
            raise ValueError("fonte inexistente")
        self.versoes_fonte[obj.versao_id] = obj

    # ----------------------------------------------------------- diagnosticos
    def salvar_diagnostico(self, obj: DiagnosticoValidacao) -> None:
        if obj.diagnostico_id in self.diagnosticos:
            raise ValueError("diagnostico duplicado")
        self.diagnosticos[obj.diagnostico_id] = obj

    # --------------------------------------------------------------- usuarios
    def salvar_usuario(self, obj: Usuario) -> None:
        if obj.usuario_id in self.usuarios:
            raise ValueError("usuario duplicado")
        if any(u.email == obj.email for u in self.usuarios.values()):
            raise ValueError("email duplicado")
        self.usuarios[obj.usuario_id] = obj

    # -------------------------------------------------------------- auditoria
    def proxima_sequencia_auditoria(self) -> int:
        """Próxima posição livre da cadeia.

        O repositório em memória emula o comportamento de uma SEQUENCE: valores
        monotônicos, nunca reutilizados.
        """
        return (self.auditoria[-1].sequencia + 1) if self.auditoria else 1

    def registrar_auditoria(self, obj: EventoAuditoria) -> None:
        """Append-only, com verificação criptográfica do elo e da ordem.

        Três garantias distintas, todas necessárias:
          1. ordem: `sequencia` deve ser exatamente a próxima posição livre
             (monotônica, sem repetição);
          2. encadeamento: `hash_anterior` deve ser o `hash_atual` do último evento
             (ou GENESIS_HASH quando a trilha está vazia);
          3. integridade: o `hash_atual` precisa corresponder ao próprio conteúdo —
             senão o evento entra com hash forjado.

        A verificação completa da cadeia (alteração retroativa) é `verificar_auditoria`.
        """
        sequencia_esperada = self.proxima_sequencia_auditoria()

        if obj.sequencia != sequencia_esperada:
            raise ValueError(
                "sequencia invalida: esperado "
                f"{sequencia_esperada}, recebido {obj.sequencia}. A ordem da cadeia "
                "vem da sequencia persistida, nao do timestamp."
            )

        hash_anterior_esperado = (
            self.auditoria[-1].hash_atual if self.auditoria else GENESIS_HASH
        )

        if obj.hash_anterior != hash_anterior_esperado:
            raise ValueError(
                "hash chain quebrada: hash_anterior nao corresponde ao ultimo "
                f"hash_atual (esperado {hash_anterior_esperado[:12]}…, "
                f"recebido {(obj.hash_anterior or 'None')[:12]}…)"
            )

        if recalcular_hash(obj) != obj.hash_atual:
            raise ValueError(
                "hash_atual nao corresponde ao conteudo do evento: "
                "evento com hash forjado ou conteudo alterado"
            )

        self.auditoria.append(obj)

    def verificar_auditoria(self) -> ResultadoVerificacao:
        """Verifica a trilha inteira na ordem persistida (sequencia)."""
        return verificar_cadeia(self.auditoria)

    def auditoria_ordenada(self) -> list[EventoAuditoria]:
        """Trilha na ordem canônica — por sequência, nunca por timestamp."""
        return sorted(self.auditoria, key=lambda e: e.sequencia)
