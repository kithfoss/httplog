#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
TARGET="$BIN_DIR/httplog"

mkdir -p "$BIN_DIR"
ln -sf "$SCRIPT_DIR/httplog.py" "$TARGET"
chmod +x "$SCRIPT_DIR/httplog.py"

echo "httplog installed → $TARGET"
echo "Make sure $BIN_DIR is in your PATH."
