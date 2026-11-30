"""Logs estruturados e correlation ID.

Toda requisição recebe um `X-Correlation-Id` (gerado ou propagado). O id aparece
em log, na resposta e no envelope de erro, permitindo rastrear um incidente.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from uuid import uuid4

CORRELATION_HEADER = "X-Correlation-Id"


class FormatadorJson(logging.Formatter):
    """Uma linha JSON por evento."""

    def format(self, record: logging.LogRecord) -> str:
        base = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for atributo in ("correlation_id", "path", "method", "status", "duration_ms"):
            valor = getattr(record, atributo, None)
            if valor is not None:
                base[atributo] = valor
        if record.exc_info:
            base["exc"] = self.formatException(record.exc_info)
        return json.dumps(base, ensure_ascii=False)


def configurar_logging(nivel: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(FormatadorJson())
    raiz = logging.getLogger()
    raiz.handlers.clear()
    raiz.addHandler(handler)
    raiz.setLevel(nivel)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def novo_correlation_id() -> str:
    return str(uuid4())
