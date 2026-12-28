# Sunshine Reader : portage Rust/WASM expérimental

Première tranche du portage Rust Sunshine. Base `91fc27cccb5d90cdce85f7fc4ab1350b4bef7823`, source `extensions/sunshine-reader/lib.js`, blob `096813bfa017f6027b697853b77d0f1bb8d61989`. Le module `wordCount` est réimplémenté par parcours UTF-16 en un passage, sans listes temporaires, avec exactement les séparateurs ECMAScript (`/\s/`, pas les `char::is_whitespace` Rust). Les autres fonctions restent JS. MPL-2.0, aucune dépendance externe ni réseau.

## Intégration de recette, pas de changement de l'extension publiée

Ce crate produit un véritable module WASM autonome sans import hôte. L'adaptateur QA reçoit uniquement une instance locale fiable préchargée, réserve au maximum 1 048 576 unités UTF-16, copie, compte, efface le buffer et réutilise la mémoire. Pas de pointeur choisi par le code appelant, pas de collecte ou accès à une page réelle. En cas d'échec, module absent, longueur hors périmètre, ou type non pris en charge, le chemin original JS reste utilisé. Aucun changement de CSP, manifest, permissions, loader, routine d'extension ou packaging ; l'extension de production n'importe PAS ce module. Avant activation réelle : vérifier l'intégration Manifest V3 et sa politique WASM, mesurer le démarrage et le coût mémoire, valider l'extension dans un vrai navigateur Sunshine. Ne pas assouplir la CSP pour faire fonctionner le prototype. Compatibilité avec les futures versions de Brave/Chromium à vérifier.

## Reproduction (Rust stable et Node 24, depuis la racine du dépôt)

Installer le composant officiel `wasm32-unknown-unknown` pour la même toolchain Rust, puis :

```sh
cargo test --manifest-path rust/reader-core/Cargo.toml --offline --locked --release
cargo build --manifest-path rust/reader-core/Cargo.toml --offline --locked --release --target wasm32-unknown-unknown
SUNSHINE_READER_WASM="$PWD/rust/reader-core/target/wasm32-unknown-unknown/release/sunshine_reader_core.wasm" node --test rust/reader-core/qa/test_reader_rust_qa.mjs
```

Résultats au 28/12/2026 : cinq tests Rust, quatre groupes Node avec 65 536 unités UTF-16 exhaustives, 20 000 chaînes synthétiques pseudo-aléatoires, limites et nettoyage mémoire, et un benchmark comparatif. WASM compilé 22 137 octets ; Chromium headless 156 a également exécuté une page locale factice et comparé 65 541 cas, aucun import WASM, buffer effacé. Aucune navigation réelle ni extension installée. Les 7 échantillons alternés incluent l'encodage/copier/effacer : 660 unités × 1 000, médianes JS 26,07 ms et WASM 21,13 ms, ~19 % de temps en moins ; 230 000 unités × 40, JS 359,39 ms et WASM 360,43 ms, performance comparable (0,3 % de temps en plus). Une deuxième campagne a donné JS 30,32 ms / WASM 13,79 ms pour 660 unités, et 349,23 / 346,83 ms pour 230 000 unités ; dispersion importante, surtout les petits textes. Pas de preuve d'accélération globale du navigateur ; ne pas activer ce chemin sans mesure du produit final. Les mesures varient avec machine et charge.

Le fichier `qa/browser.html` constitue la recette Chromium autonome : copier la structure nécessaire dans un dossier de test isolé (ce fichier et l’adaptateur, `extensions/sunshine-reader/lib.js` exact, module compilé sous `rust/reader-core/qa/reader.wasm`), servir ce seul dossier sur localhost sans accès extérieur, puis ouvrir `rust/reader-core/qa/browser.html`. Le résultat attendu est `PASS 65541 differential cases and cleared buffer; no WASM imports`. Le binaire n’est pas livré avec les sources publiées.
