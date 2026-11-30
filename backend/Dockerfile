# Imagem de produção do backend FlexCurtail.
#
# ## Decisões
#
# - **Python 3.12**: `pyproject.toml` declara `requires-python = ">=3.12,<3.13"`.
# - **`psycopg[binary]`**: dispensa libpq no sistema; a wheel já traz o cliente.
# - **Sem `pgserver`**: em produção o banco é o Supabase. O `pgserver` continua
#   no venv de desenvolvimento, mas não é usado aqui — a imagem não precisa do
#   PostgreSQL embarcado (~40 MB de binários).
# - **Usuário não-root**: o processo roda como `flexcurtail`.
# - **`$PORT`**: várias plataformas (Render, Railway, Fly) injetam a porta.

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# ---------------------------------------------------------------- dependências
# Copiado antes do código para aproveitar o cache de camadas: mudar o código
# não reinstala as dependências.
COPY requirements-prod.txt ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements-prod.txt

# --------------------------------------------------------------------- código
COPY app ./app
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations

# ------------------------------------------------------------------- usuário
RUN useradd --create-home --uid 10001 flexcurtail \
    && chown -R flexcurtail:flexcurtail /app
USER flexcurtail

# --------------------------------------------------------------------运行时
# `--workers 2`: o pool do SQLAlchemy é por processo. Com o pooler do Supabase
# (porta 6543, modo transaction), cada worker abre poucas conexões.
# Em plano gratuito do Supabase o limite é baixo — ajuste `DB_POOL_SIZE`.
ENV PORT=8000 \
    WEB_CONCURRENCY=2

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/health" || exit 1

# `sh -c` para expandir `${PORT}` e `${WEB_CONCURRENCY}`.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers ${WEB_CONCURRENCY} --proxy-headers --forwarded-allow-ips='*'"]
