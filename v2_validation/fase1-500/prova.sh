#!/usr/bin/env bash
# Prova offline da Fase 1: usa venv duravel e requirements minimo.
# Uso: bash v2_validation/fase1-500/prova.sh [--sample]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VENV="${ORBEE_PROVA_VENV:-$HOME/.cache/orbee-fase1/venv}"

if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
  "$VENV/bin/python" -m pip install --quiet --upgrade pip
  "$VENV/bin/python" -m pip install --quiet -r "$ROOT/v2_validation/fase1-500/requirements-verify.txt"
fi

exec "$VENV/bin/python" "$ROOT/v2_validation/fase1-500/verify_fase1.py" "$@"
