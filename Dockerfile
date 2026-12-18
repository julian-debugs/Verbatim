# syntax=docker/dockerfile:1
# Stage one installs the locked dependencies and the package. Stage two holds only the result.
FROM python:3.15-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv
# The pyproject asks for a managed Python. The image already has one.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON_PREFERENCE=only-system UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /build
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.15-slim-trixie
RUN useradd --system --uid 10001 --home-dir /app app \
    && mkdir -p /app/.cache /models \
    && chown -R app:app /app /models
# The models of the search are downloaded on first start into /models, a volume.
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 FASTEMBED_CACHE_PATH=/models \
    VERBATIM_HOST=0.0.0.0 VERBATIM_EMBED_BATCH=16
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=app:app data/processed ./data/processed
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
CMD ["python", "-m", "verbatim.api.serve"]
