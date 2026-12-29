#!/usr/bin/env python3
"""Local Linux candidate build, with a read-only plan and an exact reusable checkout.

No release, tag, repository publication, system installation or external cache is
performed. Only the explicit build/package commands can write build artifacts.
"""
from __future__ import annotations

import argparse
import contextlib
try:
    import fcntl
except ImportError:  # Existing test suite can also be imported on Windows.
    fcntl = None
import hashlib
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GIB = 1024**3
BRAVE = Path('build/brave-browser/src/brave')
CHROMIUM = Path('build/brave-browser/src')
OUT = Path('build/brave-browser/src/out/Release')
STATE = Path('build/.sunshine-linux-candidate.json')
COMPLETED = Path('build/.sunshine-linux-completed.json')
LOCK = Path('build/.sunshine-linux.lock')
NATIVE_INPUTS = ('VERSION', 'branding/BRANDING', 'scripts/init.sh',
                 'scripts/check_toolchain.sh', 'scripts/apply_branding.py',
                 'scripts/generate_icons.sh', 'Makefile', 'scripts/linux_candidate.py')
OPTIONAL_ITEMS = ('v8_context_snapshot.bin', 'snapshot_blob.bin', 'libEGL.so',
                  'libGLESv2.so', 'libvk_swiftshader.so', 'libvulkan.so.1',
                  'vk_swiftshader_icd.json', 'locales', 'resources', 'swiftshader', 'MEIPreload')
NATIVE_ITEMS = ('resources.pak', 'chrome_100_percent.pak', 'chrome_200_percent.pak',
                'icudtl.dat', 'chrome_crashpad_handler', 'chrome-sandbox',
                'locales/en-US.pak')


class Refusal(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise Refusal(reason)


def command(args, *, cwd=None, capture=False):
    return subprocess.run(args, cwd=cwd, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def pinned(root):
    content = (root / 'VERSION').read_text(encoding='ascii')
    values = {}
    for key in ('SUNSHINE_VERSION', 'BRAVE_VERSION', 'CHROMIUM_VERSION'):
        matches = re.findall(rf'^{key}=([0-9]+(?:\.[0-9]+){{2,3}})$', content, re.M)
        require(len(matches) == 1, f'VERSION invalide : {key}')
        values[key] = matches[0]
    return values


def input_fingerprint(root):
    """Version, real branding inputs and bootstrap script bytes, not timestamps."""
    sources = [root / p for p in NATIVE_INPUTS]
    sources += list((root / 'assets/logo').glob('*.svg'))
    sources += list((root / 'patches').glob('*.patch'))
    h = hashlib.sha256()
    for p in sorted(sources):
        require(p.is_file() and not p.is_symlink(), f'Entrée de build absente/invalide : {p}')
        h.update(p.relative_to(root).as_posix().encode() + b'\0')
        h.update(bytes.fromhex(hashlib.sha256(p.read_bytes()).hexdigest()))
    return h.hexdigest()


def git_text(brave, *args):
    return command(['git', '--no-optional-locks', '-C', str(brave), *args], capture=True).strip()


def checkout_fingerprint(root, versions):
    brave = root / BRAVE
    require((brave / '.git').exists(), 'Checkout brave-core absent')
    require(brave.resolve().is_relative_to((root / 'build').resolve()), 'Checkout hors du dossier build')
    upstream = git_text(brave, 'rev-parse', 'HEAD')
    tag = git_text(brave, 'rev-parse', 'refs/tags/v' + versions['BRAVE_VERSION'] + '^{commit}')
    require(upstream == tag and re.fullmatch(r'[0-9a-f]{40}', upstream), 'Brave HEAD différent du tag épinglé')
    pkg = json.loads((brave / 'package.json').read_text())
    require(pkg.get('name') == 'brave-core' and pkg.get('version') == versions['BRAVE_VERSION']
            and pkg.get('config', {}).get('projects', {}).get('chrome', {}).get('tag') == versions['CHROMIUM_VERSION'],
            'Manifeste Brave/Chromium incompatible')
    require(not git_text(brave, 'ls-files', '--others', '--exclude-standard'), 'Fichiers Brave non suivis : reprendre manuellement')
    chrome = root / CHROMIUM
    require((chrome / '.git').exists(), 'Checkout Chromium absent')
    chromium_head = git_text(chrome, 'rev-parse', 'HEAD')
    require(re.fullmatch(r'[0-9a-f]{40}', chromium_head), 'Révision Chromium invalide')
    chromium_version = (chrome / 'chrome/VERSION').read_text(encoding='ascii')
    parts = []
    for key in ('MAJOR', 'MINOR', 'BUILD', 'PATCH'):
        matches = re.findall(rf'^{key}=([0-9]+)$', chromium_version, re.M)
        require(len(matches) == 1, 'Version Chromium illisible')
        parts.append(matches[0])
    require('.'.join(parts) == versions['CHROMIUM_VERSION'], 'Checkout Chromium différent de VERSION')
    # Branding and upstream patches are intentionally Git diffs. Hash tracked
    # changes, including binary icons. Nested gclient dependencies are not
    # an independent provenance proof; preserve and validate DEPS in release QA.
    return {'version': versions, 'inputs': input_fingerprint(root),
            'brave_commit': upstream, 'brave_diff_sha256': diff_hash(brave),
            'chromium_commit': chromium_head, 'chromium_diff_sha256': diff_hash(chrome)}


def diff_hash(repo):
    h = hashlib.sha256()
    with subprocess.Popen(['git', '--no-optional-locks', '-C', str(repo), 'diff', '--binary',
                           '--no-ext-diff', '--no-textconv', 'HEAD', '--'], stdout=subprocess.PIPE) as proc:
        for chunk in iter(lambda: proc.stdout.read(1024 * 1024), b''):
            h.update(chunk)
        require(proc.wait() == 0, 'Impossible de vérifier les différences du checkout')
    return h.hexdigest()


def cache_state(root, versions):
    brave, marker = root / BRAVE, root / STATE
    if not brave.exists() and not marker.exists():
        require(not (root / 'build/brave-browser').exists() and not (root / 'build/brave-browser').is_symlink(), 'Sources partielles présentes : aucune réinitialisation automatique')
        return 'first'
    require(brave.is_dir() and marker.is_file() and not marker.is_symlink(),
            'Checkout déjà présent, mais aucun cache vérifié : aucune réinitialisation automatique')
    require(marker.stat().st_size <= 16 * 1024, 'Marqueur du cache invalide')
    saved = json.loads(marker.read_text())
    require(saved == checkout_fingerprint(root, versions),
            'Sources/branding du cache différents : ne pas écraser le checkout, préparer une copie distincte')
    return 'incremental'


def cgroup_int(path):
    try:
        v = Path(path).read_text().strip()
        return int(v) if v.isdigit() else None
    except OSError:
        return None


def machine_resources(path):
    raw = Path('/proc/meminfo').read_text()
    values = {k: int(v) * 1024 for k, v in re.findall(r'^(MemTotal|MemAvailable):\s+(\d+) kB', raw, re.M)}
    total, avail = values.get('MemTotal', 0), values.get('MemAvailable', 0)
    cap = cgroup_int('/sys/fs/cgroup/memory.max')
    current = cgroup_int('/sys/fs/cgroup/memory.current')
    if cap is not None:
        total = min(total, cap)
        if current is not None:
            avail = min(avail, max(0, cap - current))
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else (os.cpu_count() or 0)
    try:
        quota, period = Path('/sys/fs/cgroup/cpu.max').read_text().split()
        if quota != 'max':
            cpus = min(cpus, int(quota) / int(period))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    return total, avail, cpus, shutil.disk_usage(path).free


def validate_resources(total, available, cpus, free, state):
    needed = 100 if state == 'first' else 40
    print(f'Mémoire {total/GIB:.1f} Gio (disponible {available/GIB:.1f}), CPU {cpus:g}, disque libre {free/GIB:.1f} Gio; requis {needed} Gio libres.')
    problems = []
    if total < 16 * GIB: problems.append('16 Gio RAM minimum pour ce build')
    if available < 12 * GIB: problems.append('12 Gio RAM actuellement disponibles requis; arrêter VM/compilations concurrentes')
    if cpus < 4: problems.append('4 CPU effectifs minimum')
    if free < needed * GIB: problems.append(f'{needed} Gio disque libre minimum')
    require(not problems, '; '.join(problems))


def preflight(root, state):
    require(platform.system() == 'Linux' and platform.machine() == 'x86_64', 'Environnement Linux amd64 requis')
    require(os.geteuid() != 0, 'Compiler avec un utilisateur non-root')
    disk = root / 'build' if (root / 'build').exists() else root
    validate_resources(*machine_resources(disk), state)
    fs = command(['findmnt', '-T', str(disk), '-n', '-o', 'FSTYPE,SOURCE'], capture=True).strip().split(maxsplit=1)
    require(len(fs) == 2 and fs[0] in ('ext4', 'xfs', 'btrfs', 'f2fs'),
            'Système de fichiers Linux natif requis (ext4/xfs/btrfs/f2fs); pas de montage NTFS/Windows/réseau')
    source = fs[1].split('[')[0]
    if source.startswith('/dev/'):
        try:
            rot = command(['lsblk', '-ndo', 'ROTA', source], capture=True).strip()
        except (OSError, subprocess.SubprocessError):
            rot = ''
        if rot == '0': print('Disque : non rotatif déclaré (SSD/virtuel), vérifier le support réel de la VM.')
        elif rot == '1': print('AVERTISSEMENT : HDD déclaré; compilation initiale nettement plus lente.')
        else: print('AVERTISSEMENT : type SSD/HDD non confirmé.')
    else:
        print('AVERTISSEMENT : type SSD/HDD non confirmé.')
    command(['bash', str(root / 'scripts/check_toolchain.sh')], cwd=root)


def native_output(root):
    out = root / OUT
    main = out / 'brave'
    require(main.is_file() and not main.is_symlink() and os.access(main, os.X_OK), 'Binaire brave absent ou non exécutable')
    require(main.stat().st_size >= 10 * 1024 * 1024, 'Binaire trop petit : le stub CI n’est pas un navigateur')
    with main.open('rb') as f: header = f.read(64)
    require(len(header) == 64 and header[:7] == b'\x7fELF\x02\x01\x01'
            and struct.unpack_from('<H', header, 18)[0] == 62
            and struct.unpack_from('<H', header, 16)[0] in (2, 3), 'Binaire non ELF64 amd64')
    for item in NATIVE_ITEMS:
        p = out / item
        require(p.is_file() and not p.is_symlink() and p.stat().st_size > 0, f'Ressource native absente : {item}')
        if item in ('chrome-sandbox', 'chrome_crashpad_handler'):
            require(os.access(p, os.X_OK), f'Ressource native non exécutable : {item}')
    print('Structure native contrôlée (pas une preuve de compilation, ni test fonctionnel du navigateur).')


def output_fingerprint(root):
    native_output(root)
    out = (root / OUT).resolve()
    require(out.is_relative_to((root / 'build').resolve()), 'Sortie hors du dossier build')
    h = hashlib.sha256()
    for p in runtime_paths(out):
        with p.open('rb') as f: digest = hashlib.file_digest(f, 'sha256').digest()
        h.update(p.relative_to(out).as_posix().encode() + b'\0' + digest)
    return h.hexdigest()


def runtime_paths(out):
    paths = set()
    for item in ('brave', *NATIVE_ITEMS, *OPTIONAL_ITEMS):
        p = out / item
        require(not p.is_symlink(), f'Ressource symbolique à examiner manuellement : {p}')
        if p.is_file(): paths.add(p)
        elif p.is_dir():
            for q in p.rglob('*'):
                require(not q.is_symlink(), f'Ressource symbolique à examiner manuellement : {q}')
                if q.is_file(): paths.add(q)
    for p in paths:
        require(p.resolve().is_relative_to(out), f'Ressource hors du dossier de sortie : {p}')
    return sorted(paths)


def check_package_space(root, versions):
    dist = root / 'dist'
    require(not dist.is_symlink(), 'Dossier dist symbolique refusé')
    v = versions['SUNSHINE_VERSION']
    for name in (f'sunshine-browser_{v}_amd64.deb', f'sunshine-browser-{v}-linux-amd64.tar.gz', 'SHA256SUMS.linux-amd64.txt'):
        p = dist / name
        require(not p.exists() and not p.is_symlink(), 'Livrable local existant : l’archiver avant un nouveau packaging')
    runtime = sum(p.stat().st_size for p in runtime_paths((root / OUT).resolve()))
    temp = Path(tempfile.gettempdir())
    dest = dist if dist.exists() else root
    # The packaging script stages the runtime in TMPDIR then writes two archives.
    temp_required = runtime + GIB
    dist_required = 2 * runtime + GIB
    if temp.stat().st_dev == dest.stat().st_dev:
        require(shutil.disk_usage(dest).free >= temp_required + dist_required, 'Espace temporaire et dist insuffisant pour les deux paquets')
    else:
        require(shutil.disk_usage(temp).free >= temp_required, 'TMPDIR insuffisant pour le packaging')
        require(shutil.disk_usage(dest).free >= dist_required, 'Espace dist insuffisant pour les deux paquets')


def check_flags(root):
    flags = root / 'customize/generated/flags.conf'
    if flags.is_file():
        unsafe = {'--no-sandbox', '--disable-setuid-sandbox', '--disable-gpu-sandbox',
                  '--disable-web-security', '--allow-running-insecure-content'}
        values = {token.split('=', 1)[0] for line in flags.read_text().splitlines()
                  if not line.lstrip().startswith('#') for token in line.split()}
        require(not values & unsafe, 'Personnalisation : désactivation du sandbox/de la sécurité refusée')


@contextlib.contextmanager
def workspace_lock(root):
    require(fcntl is not None, 'Verrou de build Linux indisponible')
    lock = root / LOCK
    lock.parent.mkdir(parents=True, exist_ok=True)
    require(not lock.is_symlink(), 'Verrou de build invalide')
    with lock.open('a') as f:
        try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as err: raise Refusal('Un autre build ou packaging utilise déjà ce cache') from err
        yield


def write_completion(root, versions):
    verify = checkout_fingerprint(root, versions)
    require(verify == json.loads((root / STATE).read_text()), 'Checkout modifié pendant le build')
    data = {'checkout': verify, 'output_sha256': output_fingerprint(root)}
    marker = root / COMPLETED
    temp = marker.with_suffix('.tmp')
    require(not marker.exists() and not marker.is_symlink() and not temp.exists() and not temp.is_symlink(), 'Marqueur de fin déjà présent')
    with temp.open('x') as out: json.dump(data, out, sort_keys=True)
    os.replace(temp, marker)


def check_completion(root, versions):
    marker = root / COMPLETED
    require(marker.is_file() and not marker.is_symlink() and marker.stat().st_size <= 16 * 1024,
            'Aucun build local terminé/verifié')
    expected = json.loads(marker.read_text())
    actual = {'checkout': checkout_fingerprint(root, versions), 'output_sha256': output_fingerprint(root)}
    require(actual == expected, 'Sortie ou checkout modifiés depuis le build réussi')


def write_state(root, versions):
    marker = root / STATE
    state = checkout_fingerprint(root, versions)
    temp = marker.with_suffix('.tmp')
    require(not marker.exists() and not marker.is_symlink() and not temp.exists() and not temp.is_symlink(), 'Marqueur déjà présent : aucune substitution automatique')
    with temp.open('x') as out:
        json.dump(state, out, sort_keys=True)
    os.replace(temp, marker)


def prepare(root, versions, state):
    if state == 'first':
        for target in ('icons', 'init', 'brand'):
            command(['make', target], cwd=root)
        write_state(root, versions)
    else:
        print('Checkout exact conservé : pas de clone, fetch, init, reset ou rebranding automatique.')


def build(root, versions, state):
    prepare(root, versions, state)
    # Keep upstream out/Release so Ninja/Siso can reuse successful object files.
    marker = root / COMPLETED
    # A failed new attempt must not authorize packaging old artifacts.
    require(not marker.is_symlink(), 'Marqueur de fin invalide')
    marker.unlink(missing_ok=True)
    command(['make', 'build'], cwd=root)
    write_completion(root, versions)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan', 'prepare', 'build', 'package'))
    args = parser.parse_args(argv)
    root = ROOT
    try:
        require(sys.version_info >= (3, 11), 'Python 3.11+ requis')
        versions = pinned(root)
        state = cache_state(root, versions)
        print(f"Sunshine {versions['SUNSHINE_VERSION']} / Brave {versions['BRAVE_VERSION']} / Chromium {versions['CHROMIUM_VERSION']} : {state}", flush=True)
        if args.action == 'package':
            require(state == 'incremental', 'Paquet interdit : aucun checkout local vérifié')
            require(platform.system() == 'Linux' and platform.machine() == 'x86_64' and os.geteuid() != 0, 'Packaging Linux amd64 non-root requis')
            with workspace_lock(root):
                require(cache_state(root, versions) == state, 'Cache modifié entre contrôle et packaging')
                check_completion(root, versions)
                check_package_space(root, versions)
                command(['make', 'customize'], cwd=root)
                check_flags(root)
                command(['make', 'package'], cwd=root)
            print('Paquet local seulement; vérifier la provenance et tester Debian 13 avant distribution.')
            return 0
        preflight(root, state)
        if args.action == 'plan':
            print('Préflight accepté; aucun téléchargement, rebranding, paquet ni compilation lancé.')
            return 0
        with workspace_lock(root):
            require(cache_state(root, versions) == state, 'Cache modifié entre contrôle et compilation')
            if args.action == 'prepare':
                prepare(root, versions, state)
                print('Sources préparées seulement; contrôler les dépendances Linux avant compilation.')
            else:
                build(root, versions, state)
        return 0
    except (Refusal, OSError, ValueError, subprocess.SubprocessError) as err:
        print(f'REFUS : {err}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
