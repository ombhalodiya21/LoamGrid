#!/usr/bin/env sh
# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="python3"
fi

cd "$REPO_ROOT"
"$PYTHON_BIN" apps/api/scripts/export_openapi.py

cd "$REPO_ROOT/apps/web"
npm run generate:api
