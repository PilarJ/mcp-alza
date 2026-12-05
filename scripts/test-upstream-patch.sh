#!/usr/bin/env bash
# Apply patches/*.patch to a fresh checkout of the pinned alza-mcp-community
# release and run its test suite (includes the patch's own tests).
set -euo pipefail
cd "$(dirname "$0")/.."
ref=$(sed -n 's/^ARG ALZA_REF=//p' Dockerfile)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git clone --quiet --depth 1 --branch "$ref" https://github.com/lukabudik/alza-mcp-community.git "$work/alza"
for p in patches/*.patch; do git -C "$work/alza" apply --verbose "$PWD/$p"; done
cd "$work/alza"
ALZA_MCP_SKIP_INSTALL=1 ALZA_MCP_SKIP_VENV=1 npm ci --no-audit --no-fund --ignore-scripts
npx tsc --noEmit
npx vitest run
