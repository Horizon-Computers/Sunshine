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
        self.env = {
            **os.environ,
            "REAL_NODE": shutil.which("node"),
            "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "CALL_LOG": str(self.log),
            "NODE_VERSION": "v24.11.1",
            "NPM_VERSION": "11.6.2",
            "BRAVE_VERSION": self.version,
        }
        self.stub("node", """#!/bin/sh
if [ "$1" = "--version" ]; then echo "$NODE_VERSION"; exit 0; fi
exec "$REAL_NODE" "$@"
""")
        self.stub("npm", """#!/bin/sh
if [ "$1" = "--version" ]; then echo "$NPM_VERSION"; exit 0; fi
printf 'npm %s: %s\\n' "$PWD" "$*" >> "$CALL_LOG"
""")
        self.stub("git", """#!/bin/bash
printf 'git %s\\n' "$*" >> "$CALL_LOG"
if [[ "$1" == clone ]]; then
    dest="${@: -1}"
    mkdir -p "$dest/.git"
    cat > "$dest/package.json" <<EOF
{"name":"brave-core","version":"$BRAVE_VERSION","scripts":{"init":"init","build":"build","create_dist":"dist","start":"start"}}
EOF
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
            f"npm {self.core}: install",
            f"npm {self.core}: run init",
        ])
        self.assert_ok(self.call("bash", "scripts/init.sh"))
        calls = self.log.read_text().splitlines()
        self.assertEqual(calls[3:], [
            f"git -C {self.core} fetch --depth 1 origin tag v{self.version}",
            f"git -C {self.core} checkout --detach refs/tags/v{self.version}",
            f"npm {self.core}: install",
            f"npm {self.core}: run init",
        ])

    def test_make_build_and_dist_run_inside_core(self):
        self.core.mkdir(parents=True)
        self.assert_ok(self.call("make", "build", "dist"))
        self.assertEqual(self.log.read_text().splitlines(), [
            f"npm {self.core}: run build Release",
            f"npm {self.core}: run create_dist Release",
        ])

    def test_old_toolchain_fails_before_download(self):
        for node, npm in (("v24.11.0", "11.6.2"), ("v25.0.0", "11.6.2"),
                          ("v24.11.1", "11.6.1")):
            with self.subTest(node=node, npm=npm):
                self.env.update(NODE_VERSION=node, NPM_VERSION=npm)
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
        self.assertNotIn("npm ", self.log.read_text())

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

