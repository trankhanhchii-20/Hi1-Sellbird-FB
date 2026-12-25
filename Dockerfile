FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
WORKDIR /srv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_NO_CACHE=1 PATH="/srv/.venv/bin:$PATH"
# Phiên bản thư viện lấy đúng theo uv.lock; lệch với pyproject.toml thì build dừng.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project
COPY app ./app
RUN uv sync --locked --no-editable
COPY alembic ./alembic
COPY alembic.ini ./
COPY knowledge ./knowledge
COPY playbooks ./playbooks
RUN useradd --system --uid 10001 hi1
USER hi1
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
