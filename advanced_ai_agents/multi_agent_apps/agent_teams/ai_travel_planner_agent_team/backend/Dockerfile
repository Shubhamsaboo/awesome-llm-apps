FROM python:3.12-slim
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.11.8 /uv /bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project
COPY agents/ agents/
COPY api/ api/
COPY config/ config/
COPY models/ models/
COPY repository/ repository/
COPY router/ router/
COPY services/ services/
COPY tools/ tools/
COPY main.py ./
RUN mkdir logs && chown 65534 logs
USER 65534
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
