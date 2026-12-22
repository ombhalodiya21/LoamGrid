#!/usr/bin/env sh
# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV_BIN="${REPO_ROOT}/.venv/bin"

if [ -x "${VENV_BIN}/python" ]; then
  PYTHON_BIN="${VENV_BIN}/python"
  RUFF_BIN="${VENV_BIN}/ruff"
  MYPY_BIN="${VENV_BIN}/mypy"
  PYTEST_BIN="${VENV_BIN}/pytest"
else
  PYTHON_BIN="python3"
  RUFF_BIN="ruff"
  MYPY_BIN="mypy"
  PYTEST_BIN="pytest"
fi

hash_file() {
  if [ -f "$1" ]; then
    sha256sum "$1" | awk '{print $1}'
  else
    echo ""
  fi
}

cd "$REPO_ROOT"

echo "==> [1/6] Python Ruff lint..."
"$RUFF_BIN" check packages apps tests

echo "==> [2/6] Python Mypy typecheck..."
"$MYPY_BIN" packages/loamgrid_core/src apps/api/src apps/worker/src

echo "==> [3/6] Python Unit Pytest..."
"$PYTEST_BIN" tests/unit apps/api/tests apps/worker/tests -v

echo "==> [4/6] OpenAPI export & TypeScript codegen drift check..."
OPENAPI_FILE="packages/contracts/openapi.json"
GEN_TS_FILE="apps/web/src/lib/api/generated.ts"
BEFORE_OPENAPI="$(hash_file "$OPENAPI_FILE")"
BEFORE_GEN_TS="$(hash_file "$GEN_TS_FILE")"

"$PYTHON_BIN" apps/api/scripts/export_openapi.py
(cd apps/web && npm run generate:api)

AFTER_OPENAPI="$(hash_file "$OPENAPI_FILE")"
AFTER_GEN_TS="$(hash_file "$GEN_TS_FILE")"

if [ "$BEFORE_OPENAPI" != "$AFTER_OPENAPI" ] || [ "$BEFORE_GEN_TS" != "$AFTER_GEN_TS" ]; then
  echo "FAILED: Contract drift detected in openapi.json or generated.ts." >&2
  exit 1
fi

echo "==> [5/7] Web Unit Tests (Vitest)..."
(cd apps/web && npm run test)

echo "==> [6/7] Web TypeScript & ESLint..."
(cd apps/web && npm run typecheck && npm run lint)

echo "==> [7/7] Web Production Build..."
(cd apps/web && npm run build)

echo "ALL CHECKS PASSED."
