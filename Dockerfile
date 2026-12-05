# alza-mcp-community. Pinned to a release tag (needs >= v0.6.0 for
# ALZA_TOOLS_ALLOW, ALZA_MUTATION_ACTIONS_ALLOW and ALZA_PERSIST_SIGNIN), so a
# new upstream commit reaches the server only when this line changes.
FROM node:22-bookworm-slim AS alza
ARG ALZA_REPO=https://github.com/lukabudik/alza-mcp-community.git
ARG ALZA_REF=v0.6.0
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch "$ALZA_REF" "$ALZA_REPO" /opt/alza
# Local fixes to the upstream token refresh (see patches/). git apply fails
# the build when a patch no longer fits, e.g. after bumping ALZA_REF.
COPY patches /tmp/patches
RUN set -e; for p in /tmp/patches/*.patch; do git -C /opt/alza apply --verbose "$p"; done; rm -rf /tmp/patches
WORKDIR /opt/alza
# Postinstall would download Chromium and build a curl_cffi venv; both are
# done below, where they end up in the final image.
ENV ALZA_MCP_SKIP_INSTALL=1 ALZA_MCP_SKIP_VENV=1
RUN npm ci --no-audit --no-fund \
 && npm run build \
 && npm prune --omit=dev \
 && rm -rf src test docs .git
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN npx playwright install chromium --only-shell

FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

COPY --from=alza /usr/local/bin/node /usr/local/bin/node
COPY --from=alza /opt/alza /opt/alza
COPY --from=alza /ms-playwright /ms-playwright
# Shared libraries Chromium headless-shell needs.
RUN node /opt/alza/node_modules/playwright/cli.js install-deps chromium-headless-shell \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
# curl_cffi: the Chrome-fingerprint sidecar the Alza server uses to get past
# Cloudflare without the browser. Same range the server's own setup pins.
RUN pip install --no-cache-dir . "curl_cffi>=0.16,<0.17"
ENV ALZA_CF_PYTHON=/usr/local/bin/python

RUN useradd --create-home --uid 1000 app
USER app

# Alza tokens (tokens.json) and FastMCP's client registrations
# (fastmcp/). Mount a volume, or every rebuild signs everything out.
VOLUME ["/data"]
ENV DATA_DIR=/data \
    FASTMCP_HOME=/data/fastmcp

EXPOSE 8000

CMD ["mcp-alza"]
