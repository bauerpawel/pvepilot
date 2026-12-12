# Debian 13 is the newest Debian release. The debian:13-slim tag is rebuilt
# about once a month, so each stage runs apt-get upgrade to pick up the
# security updates published since. .github/workflows/docker-refresh.yml
# rebuilds the newest release every week. Both stages upgrade so the venv
# is built and run against the same python3 package.
FROM debian:13-slim AS build

ARG DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends ca-certificates python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.14 /uv /usr/local/bin/uv

WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src

ENV UV_PYTHON=/usr/bin/python3 \
    UV_PROJECT_ENVIRONMENT=/opt/pvepilot/venv \
    UV_LINK_MODE=copy

RUN uv sync --frozen --no-dev --no-editable \
    && rm -f /usr/local/bin/uv

FROM debian:13-slim

ARG DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home --home-dir /var/lib/pvepilot --shell /usr/sbin/nologin pvepilot

COPY --from=build /opt/pvepilot/venv /opt/pvepilot/venv

ENV PATH="/opt/pvepilot/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8000

USER pvepilot
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["/opt/pvepilot/venv/bin/python", "-c", "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('MCP_PORT', '8000'), timeout=3)"]

LABEL org.opencontainers.image.title="pvepilot" \
      org.opencontainers.image.description="MCP server for Proxmox VE" \
      org.opencontainers.image.source="https://github.com/bauerpawel/pvepilot" \
      org.opencontainers.image.licenses="MIT" \
      io.modelcontextprotocol.server.name="io.github.bauerpawel/pvepilot"

ENTRYPOINT ["pvepilot"]
