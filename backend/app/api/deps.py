"""Dependências do FastAPI: sessão, autenticação e autorização."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.db import dependencia_sessao
from app.core.errors import NaoAutenticado, SemPermissao
from app.core.security import decodificar_token, papel_permite
from app.domain.enums import Role
from app.persistence.schema import User

Sessao = Annotated[Session, Depends(dependencia_sessao)]

__all__ = ["Sessao", "usuario_atual", "requer_papel", "UsuarioAtual"]


def usuario_atual(request: Request, session: Sessao) -> User:
    """Lê o cookie de sessão e resolve o usuário."""
    from app.core.config import get_settings

    token = request.cookies.get(get_settings().session_cookie)
    if not token:
        raise NaoAutenticado()
    payload = decodificar_token(token)
    if payload is None:
        raise NaoAutenticado("Sessao invalida ou expirada.")
    usuario_id = str(payload.get("sub", ""))
    usuario = session.get(User, usuario_id)
    if usuario is None or not usuario.ativo:
        raise NaoAutenticado("Usuario inexistente ou inativo.")
    return usuario


UsuarioAtual = Annotated[User, Depends(usuario_atual)]


def requer_papel(minimo: Role) -> Callable[[User], User]:
    """Fábrica de dependência de autorização."""

    def _verificar(usuario: UsuarioAtual) -> User:
        if not papel_permite(Role(usuario.papel), minimo):
            raise SemPermissao(minimo.value)
        return usuario

    return _verificar

