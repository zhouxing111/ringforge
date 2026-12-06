#!/bin/zsh
RF_PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$RF_PROJECT_DIR" || exit 1
exec "$RF_PROJECT_DIR/.venv/bin/python" -m ringforge.desktop --workspace "$RF_PROJECT_DIR"
