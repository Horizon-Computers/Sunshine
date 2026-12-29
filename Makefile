# Raccourcis pour le développement de Sunshine. Voir docs/BUILD.md.

BRAVE_CORE := build/brave-browser/src/brave

.PHONY: help icons init brand build dist test check clean

help: ## Affiche cette aide
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

icons: ## Génère les PNG/ICO/ICNS depuis le SVG
	./scripts/generate_icons.sh

customize: ## Génère la personnalisation depuis customize/sunshine.toml
	python3 scripts/customize.py

init: ## Télécharge brave-core + Chromium (long, ~70 Go)
	./scripts/init.sh

brand: ## Applique le branding Sunshine sur brave-core
	python3 scripts/apply_branding.py $(BRAVE_CORE)

build: ## Compile le navigateur en Release
	cd "$(BRAVE_CORE)" && pnpm run build Release

dist: ## Crée les paquets d'installation (upstream create_dist)
	cd "$(BRAVE_CORE)" && pnpm run create_dist Release

package: ## Construit le .deb et l'archive portable Linux depuis out/Release
	./scripts/package_linux.sh

package-windows: ## Construit le zip portable Windows + script Inno Setup
	./scripts/package_windows.sh

apt-repo: ## Génère le dépôt APT (apt/) à partir des .deb de dist/
	./scripts/make_apt_repo.sh

test: ## Lance les tests unitaires (Python + JavaScript)
	python3 -m unittest discover -s tests -v
	node --test tests/js/*.mjs

check: ## Vérifie la syntaxe des scripts et le fichier VERSION
	bash -n scripts/*.sh
	python3 -m py_compile scripts/apply_branding.py scripts/customize.py
	set -e; for f in extensions/*/*.js; do node --input-type=module --check < "$$f"; done
	grep -qE '^SUNSHINE_VERSION=[0-9]+\.[0-9]+\.[0-9]+$$' VERSION
	grep -qE '^BRAVE_VERSION=[0-9]+\.[0-9]+\.[0-9]+$$' VERSION
	python3 -m unittest discover -s tests
	node --test tests/js/*.mjs

clean: ## Supprime les icônes générées (pas le checkout build/)
	rm -rf assets/logo/png

.PHONY: linux-build-plan linux-prepare-candidate linux-build-candidate linux-package-candidate

linux-build-plan: ## Contrôle local Linux en lecture seule, sans téléchargement
	python3 scripts/linux_candidate.py plan

linux-prepare-candidate: ## Initialise uniquement les sources Linux, pas de compilation
	python3 scripts/linux_candidate.py prepare

linux-build-candidate: ## Build Linux explicite, réutilise le checkout vérifié
	python3 scripts/linux_candidate.py build

linux-package-candidate: ## Paquet local après contrôle des ressources natives
	python3 scripts/linux_candidate.py package
