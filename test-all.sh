#!/bin/sh
# Run every test: backend (pytest) and front end (type check, Vitest, production build).
set -e
cd "$(dirname "$0")"
export PATH="$PWD/.tools/node/bin:$PATH"
echo "== Backend tests"
.venv/bin/python -m pytest -q
echo "== Front-end type check, tests and build"
cd frontend
npm run typecheck
npm test
npm run build
