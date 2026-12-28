# Distribuer Sunshine

Comment produire et publier les livrables pour chaque plateforme, à partir
d'un build terminé (`make build` sur la machine de la plateforme cible).

## Linux

```bash
make package    # dist/sunshine-browser_<version>_<arch>.deb + .tar.gz portable
SUNSHINE_GPG_KEY='VOTRE_EMPREINTE' make apt-repo  # dépôt APT signé dans apt/
```

### Dépôt APT (mises à jour automatiques)

`make apt-repo` génère un dépôt APT statique complet (`pool/`, `dists/`,
index `Packages`, fichier `Release` avec sommes SHA-256). Publié tel quel sur
n'importe quel hébergement statique — GitHub Pages par exemple — il donne aux
utilisateurs des mises à jour via `apt upgrade`, comme Brave. La signature
est obligatoire : créer une clé GPG dédiée et exporter `SUNSHINE_GPG_KEY`
avec son empreinte avant `make apt-repo`. Le script produit `Release.gpg`,
`InRelease` et la clé publique `apt/sunshine-archive-keyring.asc`.

Côté utilisateur, ne pas installer depuis un dépôt non signé. Télécharger
la clé publique et comparer **son empreinte complète** à celle publiée par
Horizon via un autre canal de confiance avant de l'installer. En l'absence
d'une empreinte vérifiable, ne pas ajouter le dépôt :

```bash
curl -fsSLo sunshine-archive-keyring.asc https://horizon-computers.github.io/Sunshine/apt/sunshine-archive-keyring.asc
gpg --show-keys --with-fingerprint sunshine-archive-keyring.asc
# Continuer seulement si l'empreinte correspond exactement à celle d'Horizon.
sudo install -D -m 0644 sunshine-archive-keyring.asc /etc/apt/keyrings/sunshine.asc
echo "deb [signed-by=/etc/apt/keyrings/sunshine.asc] https://horizon-computers.github.io/Sunshine/apt stable main" \
  | sudo tee /etc/apt/sources.list.d/sunshine.list
sudo apt update && sudo apt install sunshine-browser
```

Les utilisateurs d'une ancienne configuration doivent la remplacer par cette
entrée `signed-by`, sans conserver une exception de confiance non signée.

**Après publication explicitement validée** : le workflow Pages
(`.github/workflows/pages.yml`) reconstruit le site à chaque release
publiée ; s'il trouve des `.deb` attachés à la dernière release, il génère le
dépôt APT signé et le publie sous `…/Sunshine/apt` si la signature est
configurée. Dans l'environnement GitHub Actions `github-pages`, renseigner :

- la variable `SUNSHINE_GPG_KEY` : empreinte de la clé dédiée ;
- le secret `SUNSHINE_GPG_PRIVATE_KEY` : clé secrète ASCII exportée depuis GPG ;
- le secret `SUNSHINE_GPG_PASSPHRASE` si la clé est protégée.

Ne jamais committer ou publier la clé secrète. Sans configuration de signature,
le workflow publie uniquement le site : aucun index APT non signé n'est publié.

## Windows

```bash
./scripts/package_windows.sh [out/Release]
```

Produit :
- `dist/sunshine-browser-<version>-windows-x64.zip` — **version portable**
  (binaire renommé `sunshine.exe`, personnalisation et extensions incluses) ;
- `dist/sunshine-setup.iss` — script **Inno Setup** générant l'installeur :
  raccourcis menu Démarrer/Bureau, inscription comme navigateur dans les
  Programmes par défaut (associations http/https), désinstalleur. À compiler
  sur Windows : `iscc dist\sunshine-setup.iss` (Inno Setup 6).

Le script tourne aussi bien sur Linux (CI) que dans Git Bash : seul `iscc`
exige Windows.

## macOS

```bash
./scripts/package_macos.sh [out/Release]   # sur macOS uniquement
```

Produit `dist/sunshine-browser-<version>-macos.dmg` : le `.app` du build
renommé **Sunshine.app** (nom affiché + icône `sunshine.icns`),
personnalisation et extensions copiées dans `Contents/Resources/`,
re-signature **ad hoc** et DMG avec lien `/Applications`.

⚠️ Limites actuelles (en attendant le patch brave-core de rebranding
profond) : le renommage est superficiel (bundle id et binaires internes
inchangés) et la signature ad hoc déclenche Gatekeeper chez les
utilisateurs — pour distribuer publiquement, signer avec un certificat
**Developer ID** puis notariser (`xcrun notarytool`). Ce script n'est pas
couvert par la CI (macOS requis) : seul `bash -n`/shellcheck le vérifient.

## Étape finale : publication explicite

Le workflow Release est manuel et crée exclusivement un nouveau brouillon non publié, avec un tag déjà existant, exact et lié au commit main. Il ne contient pas les binaires natifs ; une revue humaine doit valider et joindre les paquets réels, signatures et sommes finales avant de publier. La publication volontaire peut déclencher Pages : ne pas publier avant validation de l'hébergement et, pour APT, de la signature et de l'empreinte publique. Aucun tag n'est créé automatiquement par le workflow.

## Récapitulatif des sommes de contrôle

Chaque script de packaging écrit `dist/SHA256SUMS.<plateforme>.txt` ;
les joindre aux releases GitHub avec les binaires.
