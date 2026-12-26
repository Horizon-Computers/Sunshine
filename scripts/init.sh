#!/usr/bin/env bash
# Récupère brave-core à la version épinglée dans VERSION et exécute
# `pnpm run init` depuis src/brave (installation des dépendances verrouillées
# et téléchargement des sources Chromium, ~70 Go).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${ROOT}/build"
BRAVE_CORE="${BUILD_DIR}/brave-browser/src/brave"

# shellcheck disable=SC1091
source <(grep -E '^[A-Z_]+=' "${ROOT}/VERSION")

echo "==> Sunshine ${SUNSHINE_VERSION} — basé sur Brave ${BRAVE_VERSION} (Chromium ${CHROMIUM_VERSION})"

echo "==> Vérification des outils de build…"
bash "${ROOT}/scripts/check_toolchain.sh"

mkdir -p "$(dirname "${BRAVE_CORE}")"
if [[ ! -e "${BRAVE_CORE}/.git" ]]; then
  if [[ -e "${BRAVE_CORE}" && (! -d "${BRAVE_CORE}" || -n "$(ls -A "${BRAVE_CORE}")") ]]; then
    echo "Erreur : ${BRAVE_CORE} existe mais n'est pas un checkout vide de brave-core." >&2
    exit 1
  fi
  echo "==> Clonage de brave/brave-core v${BRAVE_VERSION}…"
  git clone --branch "v${BRAVE_VERSION}" --depth 1 \
    https://github.com/brave/brave-core.git "${BRAVE_CORE}"
else
  echo "==> brave-core existe déjà, mise à jour vers v${BRAVE_VERSION}…"
  git -C "${BRAVE_CORE}" fetch --depth 1 origin "tag" "v${BRAVE_VERSION}"
  git -C "${BRAVE_CORE}" checkout --detach "refs/tags/v${BRAVE_VERSION}"
fi

cd "${BRAVE_CORE}"
# Évite un téléchargement long si le checkout ne fournit pas les scripts attendus.
node --input-type=commonjs -e '
  const pkg = require("./package.json");
  if (pkg.name !== "brave-core" || pkg.version !== process.argv[1] ||
      pkg.config?.projects?.chrome?.tag !== process.argv[2] ||
      pkg.devEngines?.runtime?.name !== "node" ||
      pkg.devEngines?.runtime?.version !== ">=26.13.1 <27.0.0" ||
      pkg.devEngines?.packageManager?.name !== "pnpm" ||
      pkg.devEngines?.packageManager?.version !== ">=11.28.11" ||
      !["init", "build", "create_dist", "start"].every(s => typeof pkg.scripts?.[s] === "string")) {
    console.error("Erreur : package.json brave-core incompatible avec la version épinglée.");
    process.exit(1);
  }
' "${BRAVE_VERSION}" "${CHROMIUM_VERSION}"

echo "==> pnpm run init (installation verrouillée et téléchargement de Chromium, long)…"
pnpm run init

echo "==> Sources prêtes dans ${BUILD_DIR}/brave-browser/src"
echo "==> Étape suivante : python3 scripts/apply_branding.py build/brave-browser/src/brave"
