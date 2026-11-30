"""Servidor PostgreSQL efemero de teste, em primeiro plano.

Mantem o processo vivo enquanto o processo pai existir, para que as migrations
possam rodar em paralelo. Encerra ao receber Ctrl+C.

Uso:
    python scripts/pg_serve_forever.py <diretorio_de_dados>

Imprime a URL e depois aguarda. O diretorio e descartavel.
"""

from __future__ import annotations

import contextlib
import signal
import sys
import time
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("uso: pg_serve_forever.py <diretorio_de_dados>", file=sys.stderr)
        return 2

    data_dir = Path(sys.argv[1]).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    import pgserver

    db = pgserver.get_server(str(data_dir))
    uri = db.get_uri()
    if uri.startswith("postgresql://"):
        uri = uri.replace("postgresql://", "postgresql+psycopg://", 1)

    print(f"FLEXCURTAIL_DATABASE_URL={uri}", flush=True)
    print("READY", flush=True)

    parar = {"sinal": False}

    def _handler(signum, frame):  # noqa: ANN001, ARG001
        parar["sinal"] = True
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _handler)
    signal.signal(signal.SIGTERM, _handler)

    try:
        while not parar["sinal"]:
            time.sleep(1)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        with contextlib.suppress(Exception):
            db.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
