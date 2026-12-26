#!/usr/bin/env bash
# Versions déclarées par brave-core v1.101.68/package.json (devEngines).
set -euo pipefail

for tool in git python3 node pnpm; do
  if ! command -v "${tool}" >/dev/null; then
    echo "Erreur : ${tool} introuvable." >&2
    exit 1
  fi
done

python3 - "$(node --version)" "$(pnpm --version)" <<'PY'
import re
import sys

def version(value):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value.strip())
    return tuple(map(int, match.groups())) if match else None

node, pnpm = map(version, sys.argv[1:])
if node is None or not ((26, 13, 1) <= node < (27, 0, 0)):
    sys.exit(f"Erreur : Node.js {sys.argv[1]} incompatible (>=26.13.1 et <27 requis).")
if pnpm is None or pnpm < (11, 28, 11):
    sys.exit(f"Erreur : pnpm {sys.argv[2]} incompatible (>=11.28.11 requis).")
print(f"Node.js {sys.argv[1]} et pnpm {sys.argv[2]} compatibles.")
PY
