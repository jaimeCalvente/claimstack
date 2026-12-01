FROM python:3.14.10-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CLAIMFILE_DATA_DIR=/data \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project \
 && useradd --uid 10001 --create-home claimfile && mkdir /data && chown claimfile:claimfile /data
COPY claimfile ./claimfile
COPY samples ./samples
COPY fixtures ./fixtures
USER claimfile
EXPOSE 8170
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8170/health', timeout=2)"
CMD ["uvicorn", "claimfile.app:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8170", "--no-proxy-headers", "--no-access-log"]
