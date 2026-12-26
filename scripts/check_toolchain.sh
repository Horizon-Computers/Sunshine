#!/usr/bin/env bash
# Versions déclarées par brave-core v1.91.171/package.json.
set -euo pipefail

for tool in git python3 node npm; do
  if ! command -v "${tool}" >/dev/null; then
    echo "Erreur : ${tool} introuvable." >&2
    exit 1
  fi
done

python3 - "$(node --version)" "$(npm --version)" <<'PY'
import re
import sys

def version(value):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value.strip())
    return tuple(map(int, match.groups())) if match else None

node, npm = map(version, sys.argv[1:])
if node is None or not ((24, 11, 1) <= node < (25, 0, 0)):
    sys.exit(f"Erreur : Node.js {sys.argv[1]} incompatible (>=24.11.1 et <25 requis).")
if npm is None or npm < (11, 6, 2):
    sys.exit(f"Erreur : npm {sys.argv[2]} incompatible (>=11.6.2 requis).")
print(f"Node.js {sys.argv[1]} et npm {sys.argv[2]} compatibles.")
PY
