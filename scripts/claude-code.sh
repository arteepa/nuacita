#!/bin/sh
# Load the shared project rules explicitly for Claude Code.
set -eu
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
cd "$project_dir"
if ! command -v claude >/dev/null 2>&1; then
  echo 'Claude Code no está en PATH. Usa este iniciador donde ya esté instalado; no instala ni cambia autenticación.' >&2
  exit 127
fi
rules=$(cat "$project_dir/AGENTS.md")
exec claude --append-system-prompt "$rules" "$@"
