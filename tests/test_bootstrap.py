"""Régression : la vraie entrée de build est src/brave, sans téléchargement Chromium."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "scripts").mkdir()
        for name in ("init.sh", "check_toolchain.sh"):
            shutil.copy(ROOT / "scripts" / name, self.root / "scripts" / name)
        shutil.copy(ROOT / "VERSION", self.root)
        shutil.copy(ROOT / "Makefile", self.root)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls"
        self.core = self.root / "build/brave-browser/src/brave"
        self.version = next(line.split("=", 1)[1]
                            for line in (self.root / "VERSION").read_text().splitlines()
                            if line.startswith("BRAVE_VERSION="))
        self.chromium = next(line.split("=", 1)[1]
                             for line in (self.root / "VERSION").read_text().splitlines()
                             if line.startswith("CHROMIUM_VERSION="))
        self.manifest = {
            "name": "brave-core", "version": self.version, "type": "module",
            "scripts": {
                "init": "pnpm install --frozen-lockfile --yes && node ./build/commands/scripts/sync.ts --init",
                "build": "node ./build/commands/scripts/build.ts",
                "create_dist": "node ./build/commands/scripts/build.ts --target=create_dist",
                "start": "node ./build/commands/scripts/commands.js start",
            },
            "config": {"projects": {"chrome": {"tag": self.chromium}}},
            "devEngines": {
                "runtime": {"name": "node", "version": ">=26.13.1 <27.0.0"},
                "packageManager": {"name": "pnpm", "version": ">=11.28.11"},
            },
        }
        self.env = {
            **os.environ,
            "REAL_NODE": shutil.which("node"),
            "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "CALL_LOG": str(self.log),
            "NODE_VERSION": "v26.13.1",
            "PNPM_VERSION": "11.28.11",
            "BRAVE_MANIFEST": json.dumps(self.manifest),
        }
        self.stub("node", """#!/bin/sh
if [ "$1" = "--version" ]; then echo "$NODE_VERSION"; exit 0; fi
exec "$REAL_NODE" "$@"
""")
        self.stub("pnpm", """#!/bin/sh
if [ "$1" = "--version" ]; then echo "$PNPM_VERSION"; exit 0; fi
printf 'pnpm %s: %s\\n' "$PWD" "$*" >> "$CALL_LOG"
""")
        self.stub("git", """#!/bin/bash
printf 'git %s\\n' "$*" >> "$CALL_LOG"
if [[ "$1" == clone ]]; then
    dest="${@: -1}"
    mkdir -p "$dest/.git"
    printf '%s\\n' "$BRAVE_MANIFEST" > "$dest/package.json"
fi
""")

    def stub(self, name, content):
        path = self.bin / name
        path.write_text(content)
        path.chmod(0o755)

    def call(self, *args):
        return subprocess.run(args, cwd=self.root, env=self.env, text=True,
                              capture_output=True, check=False)

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_init_clones_core_and_keeps_package_layout(self):
        # A previous meta checkout should not be mistaken for brave-core.
        self.core.parent.parent.mkdir(parents=True)
        (self.core.parent.parent / "package.json").write_text('{"name":"brave"}')
        self.assert_ok(self.call("bash", "scripts/init.sh"))
        calls = self.log.read_text().splitlines()
        self.assertEqual(calls, [
            f"git clone --branch v{self.version} --depth 1 https://github.com/brave/brave-core.git {self.core}",
            f"pnpm {self.core}: run init",
        ])
        self.assert_ok(self.call("bash", "scripts/init.sh"))
        calls = self.log.read_text().splitlines()
        self.assertEqual(calls[2:], [
            f"git -C {self.core} fetch --depth 1 origin tag v{self.version}",
            f"git -C {self.core} checkout --detach refs/tags/v{self.version}",
            f"pnpm {self.core}: run init",
        ])

    def test_make_build_and_dist_run_inside_core(self):
        self.core.mkdir(parents=True)
        self.assert_ok(self.call("make", "build", "dist"))
        self.assertEqual(self.log.read_text().splitlines(), [
            f"pnpm {self.core}: run build Release",
            f"pnpm {self.core}: run create_dist Release",
        ])

    def test_old_toolchain_fails_before_download(self):
        for node, pnpm in (("v26.13.0", "11.28.11"), ("v27.0.0", "11.28.11"),
                            ("v26.13.1", "11.28.10")):
            with self.subTest(node=node, pnpm=pnpm):
                self.env.update(NODE_VERSION=node, PNPM_VERSION=pnpm)
                result = self.call("bash", "scripts/init.sh")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.log.exists(), result.stdout)
                self.assertFalse(self.core.exists())

    def test_manifest_without_scripts_fails_before_install(self):
        (self.core / ".git").mkdir(parents=True)
        (self.core / "package.json").write_text(json.dumps({
            "name": "brave-core", "version": self.version, "scripts": {}}))
        result = self.call("bash", "scripts/init.sh")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("package.json brave-core incompatible", result.stderr)
        self.assertNotIn("pnpm ", self.log.read_text())

    def test_manifest_with_wrong_chromium_fails_before_download(self):
        self.manifest["config"]["projects"]["chrome"]["tag"] = "149.0.7827.103"
        self.env["BRAVE_MANIFEST"] = json.dumps(self.manifest)
        result = self.call("bash", "scripts/init.sh")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("package.json brave-core incompatible", result.stderr)
        self.assertNotIn("pnpm ", self.log.read_text())

    def test_manifest_with_changed_toolchain_fails_before_download(self):
        self.manifest["devEngines"]["packageManager"]["version"] = ">=12.0.0"
        self.env["BRAVE_MANIFEST"] = json.dumps(self.manifest)
        result = self.call("bash", "scripts/init.sh")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("package.json brave-core incompatible", result.stderr)
        self.assertNotIn("pnpm ", self.log.read_text())

    def test_non_checkout_directory_is_not_deleted(self):
        self.core.mkdir(parents=True)
        sentinel = self.core / "local-work"
        sentinel.write_text("keep")
        result = self.call("bash", "scripts/init.sh")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(sentinel.read_text(), "keep")
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()

