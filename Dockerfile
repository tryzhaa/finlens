FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
# Libraries the OCR package loads.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --group tracing --no-install-project
COPY src src
COPY ui ui
COPY data/vendors.json data/vendors.json
RUN uv sync --locked --no-dev --group tracing && useradd --system app && mkdir -p var && chown app var
USER app
ENV PATH=/app/.venv/bin:$PATH
CMD ["uvicorn", "--factory", "finlens.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
