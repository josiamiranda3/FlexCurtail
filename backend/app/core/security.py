"""Autenticação e RBAC.

Sessão em cookie `HttpOnly` + `SameSite=Lax`. **Nunca** token em `localStorage`.
O token é assinado com HMAC-SHA256 e carrega usuário, papel e expiração.

Senhas: PBKDF2-HMAC-SHA256 com salt aleatório (biblioteca padrão; sem dependência
externa de hashing). Em produção, Argon2id seria preferível — registrado como
limitação no README.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.domain.enums import Role

__all__ = [
    "PAPEIS_POR_NIVEL",
    "criar_token",
    "decodificar_token",
    "gerar_hash_senha",
    "papel_permite",
    "verificar_senha",
]

#: Hierarquia de papéis: cada nível inclui os anteriores.
PAPEIS_POR_NIVEL: dict[Role, int] = {
    Role.VIEWER: 1,
    Role.AUDITOR: 2,
    Role.ANALYST: 3,
    Role.ADMIN: 4,
}

_ITERACOES = 260_000


def gerar_hash_senha(senha: str) -> str:
    """`pbkdf2_sha256$<iteracoes>$<salt_b64>$<hash_b64>`."""
    if len(senha) < 8:
        raise ValueError("senha deve ter ao menos 8 caracteres")
    salt = secrets.token_bytes(16)
    derivado = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt, _ITERACOES)
    return f"pbkdf2_sha256${_ITERACOES}${base64.b64encode(salt).decode()}${base64.b64encode(derivado).decode()}"


def verificar_senha(senha: str, hash_armazenado: str) -> bool:
    """Comparação em tempo constante."""
    try:
        algoritmo, iteracoes, salt_b64, hash_b64 = hash_armazenado.split("$")
        if algoritmo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        esperado = base64.b64decode(hash_b64)
        derivado = hashlib.pbkdf2_hmac(
            "sha256", senha.encode("utf-8"), salt, int(iteracoes)
        )
        return hmac.compare_digest(derivado, esperado)
    except Exception:  # noqa: BLE001 - hash corrompido nunca autentica
        return False


def _assinar(payload_b64: str) -> str:
    chave = get_settings().secret_key.get_secret_value().encode("utf-8")
    return base64.urlsafe_b64encode(
        hmac.new(chave, payload_b64.encode("ascii"), hashlib.sha256).digest()
    ).decode()


def criar_token(*, usuario_id: str, papel: Role) -> str:
    """Token opaco `payload.assinatura`, com expiração."""
    s = get_settings()
    expira = datetime.now(UTC) + timedelta(minutes=s.session_ttl_minutos)
    payload = {
        "sub": usuario_id,
        "role": papel.value,
        "exp": int(expira.timestamp()),
        "jti": secrets.token_hex(8),
    }
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).decode()
    return f"{payload_b64}.{_assinar(payload_b64)}"


def decodificar_token(token: str) -> dict[str, object] | None:
    """Devolve o payload se a assinatura e a expiração forem válidas."""
    try:
        payload_b64, assinatura = token.rsplit(".", 1)
        if not hmac.compare_digest(assinatura, _assinar(payload_b64)):
            return None
        payload = json.loads(base64.urlsafe_b64decode(payload_b64))
        if not isinstance(payload, dict):
            return None
        if int(payload.get("exp", 0)) < int(datetime.now(UTC).timestamp()):
            return None
        return payload
    except Exception:  # noqa: BLE001 - token malformado nunca autentica
        return None


def papel_permite(papel: Role, minimo: Role) -> bool:
    """`papel` satisfaz `minimo` na hierarquia."""
    return PAPEIS_POR_NIVEL.get(papel, 0) >= PAPEIS_POR_NIVEL.get(minimo, 99)
