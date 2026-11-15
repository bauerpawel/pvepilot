FROM debian:13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON=/usr/bin/python3 \
    UV_LINK_MODE=copy \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    PATH="/opt/pvepilot/.venv/bin:${PATH}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 65532 --create-home --home-dir /var/lib/pvepilot --shell /usr/sbin/nologin pvepilot

COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv

WORKDIR /opt/pvepilot
COPY pyproject.toml uv.lock README.md ./
COPY src ./src

RUN uv sync --frozen --no-dev --no-editable \
    && rm -f /usr/local/bin/uv \
    && chown -R pvepilot:pvepilot /var/lib/pvepilot

USER pvepilot
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python3", "-c", "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('MCP_PORT', '8000'), timeout=3)"]

LABEL org.opencontainers.image.title="pvepilot" \
      org.opencontainers.image.description="MCP server for Proxmox VE" \
      org.opencontainers.image.source="https://github.com/bauerpawel/pvepilot" \
      io.modelcontextprotocol.server.name="io.github.bauerpawel/pvepilot"

ENTRYPOINT ["pvepilot"]
