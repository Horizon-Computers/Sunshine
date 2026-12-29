import importlib.util
import json
from pathlib import Path
import struct
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('candidate', Path(__file__).parent.parent / 'scripts/linux_candidate.py')
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)
VERSION = 'SUNSHINE_VERSION=1.3.0\nBRAVE_VERSION=1.101.68\nCHROMIUM_VERSION=159.0.8154.113\n'


@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux candidate')
class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for p in C.NATIVE_INPUTS:
            f = self.root / p
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(VERSION if p == 'VERSION' else f'{p} fixture')
        self.versions = C.pinned(self.root)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root / C.BRAVE), *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def prepare(self):
        brave = self.root / C.BRAVE
        brave.mkdir(parents=True)
        chrome = self.root / C.CHROMIUM
        (chrome / 'chrome').mkdir()
        (chrome / 'chrome/VERSION').write_text('MAJOR=159\nMINOR=0\nBUILD=8154\nPATCH=113\n')
        (chrome / '.gitignore').write_text('/brave/\n/out/\n')
        for args in (('init','-q'),('config','user.name','Fixture'),('config','user.email','fixture@example.invalid'),('add','.'),('commit','-qm','Chromium fixture')):
            subprocess.run(['git','-C',str(chrome),*args],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        (brave / 'package.json').write_text(json.dumps({'name': 'brave-core', 'version': '1.101.68', 'config': {'projects': {'chrome': {'tag': '159.0.8154.113'}}}}))
        (brave / 'branding.txt').write_text('Brave upstream')
        self.git('add', '.')
        self.git('commit', '-qm', 'upstream fixture')
        self.git('tag', 'v1.101.68')
        (brave / 'branding.txt').write_text('Sunshine custom fixture')
        C.write_state(self.root, self.versions)

    def fake_structural_output(self):
        # Never a real browser: a sparse file with only an ELF-like header.
        out = self.root / C.OUT
        out.mkdir(parents=True, exist_ok=True)
        for item in C.NATIVE_ITEMS:
            p = out / item
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('structure fixture only')
            p.chmod(0o755)
        main = out / 'brave'
        header = bytearray(64)
        header[:7] = b'\x7fELF\x02\x01\x01'
        struct.pack_into('<HH', header, 16, 3, 62)
        with main.open('wb') as f: f.write(header); f.truncate(10 * 1024 * 1024)
        main.chmod(0o755)

    def test_exact_pins(self):
        self.assertEqual(self.versions['BRAVE_VERSION'], '1.101.68')
        (self.root / 'VERSION').write_text(VERSION + 'BRAVE_VERSION=1.2.3\n')
        with self.assertRaises(C.Refusal): C.pinned(self.root)

    def test_fresh_no_files_written(self):
        self.assertEqual(C.cache_state(self.root, self.versions), 'first')
        self.assertFalse((self.root / 'build').exists())

    def test_partial_refused(self):
        (self.root / C.BRAVE).mkdir(parents=True)
        with self.assertRaises(C.Refusal): C.cache_state(self.root, self.versions)

    def test_reuse_verified_exact_checkout(self):
        self.prepare()
        self.assertEqual(C.cache_state(self.root, self.versions), 'incremental')

    def test_changed_chromium_refused(self):
        self.prepare()
        (self.root / C.CHROMIUM / 'chrome/VERSION').write_text('MAJOR=160\nMINOR=0\nBUILD=8154\nPATCH=113\n')
        with self.assertRaises(C.Refusal): C.cache_state(self.root, self.versions)

    def test_partial_chromium_refused(self):
        (self.root / C.CHROMIUM).mkdir(parents=True)
        with self.assertRaises(C.Refusal): C.cache_state(self.root, self.versions)

    def test_changed_brand_refused(self):
        self.prepare()
        (self.root / C.BRAVE / 'branding.txt').write_text('different')
        with self.assertRaises(C.Refusal): C.cache_state(self.root, self.versions)

    def test_changed_inputs_refused(self):
        self.prepare()
        (self.root / 'branding/BRANDING').write_text('different')
        with self.assertRaises(C.Refusal): C.cache_state(self.root, self.versions)

    def test_untracked_refused(self):
        self.prepare()
        (self.root / C.BRAVE / 'unknown.txt').write_text('different')
        with self.assertRaises(C.Refusal): C.cache_state(self.root, self.versions)

    def test_resource_first_and_incremental(self):
        g = C.GIB
        C.validate_resources(24*g, 20*g, 8, 100*g, 'first')
        C.validate_resources(24*g, 20*g, 8, 40*g, 'incremental')
        for values in ((9*g, 8*g, 4, 100*g, 'first'), (24*g, 10*g, 8, 100*g, 'first'),
                       (24*g, 20*g, 2, 100*g, 'first'), (24*g, 20*g, 8, 99*g, 'first'),
                       (24*g, 20*g, 8, 39*g, 'incremental')):
            with self.assertRaises(C.Refusal): C.validate_resources(*values)

    def test_native_stub_refused(self):
        self.fake_structural_output()
        (self.root / C.OUT / 'brave').write_text('#!/bin/sh\necho STUB')
        with self.assertRaises(C.Refusal): C.native_output(self.root)

    def test_native_missing_resource_refused(self):
        self.fake_structural_output()
        (self.root / C.OUT / 'resources.pak').unlink()
        with self.assertRaises(C.Refusal): C.native_output(self.root)

    def test_native_wrong_arch_refused(self):
        self.fake_structural_output()
        with (self.root / C.OUT / 'brave').open('r+b') as f: f.seek(18); f.write(struct.pack('<H',183))
        with self.assertRaises(C.Refusal): C.native_output(self.root)

    def test_symbolic_runtime_refused(self):
        self.fake_structural_output()
        (self.root / C.OUT / 'libEGL.so').symlink_to('/tmp/missing')
        with self.assertRaises(C.Refusal): C.output_fingerprint(self.root)

    def test_completed_fingerprint_and_mutation(self):
        self.prepare(); self.fake_structural_output()
        with self.assertRaises(C.Refusal): C.check_completion(self.root, self.versions)
        C.write_completion(self.root, self.versions)
        C.check_completion(self.root, self.versions)
        (self.root / C.OUT / 'resources.pak').write_text('change')
        with self.assertRaises(C.Refusal): C.check_completion(self.root, self.versions)

    def test_incremental_only_calls_build(self):
        self.prepare(); self.fake_structural_output()
        with patch.object(C, 'command') as cmd, patch.object(C, 'write_completion') as complete:
            C.build(self.root, self.versions, 'incremental')
            cmd.assert_called_once_with(['make', 'build'], cwd=self.root)
            complete.assert_called_once_with(self.root, self.versions)

    def test_first_sequential_entrypoints(self):
        with patch.object(C, 'command') as cmd, patch.object(C, 'write_state'), patch.object(C, 'write_completion'):
            C.build(self.root, self.versions, 'first')
            self.assertEqual([x.args[0] for x in cmd.call_args_list], [['make','icons'], ['make','init'], ['make','brand'], ['make','build']])

    def test_failed_attempt_clears_completion(self):
        self.prepare(); self.fake_structural_output(); C.write_completion(self.root, self.versions)
        with patch.object(C, 'command', side_effect=subprocess.CalledProcessError(1, 'make')):
            with self.assertRaises(subprocess.CalledProcessError): C.build(self.root, self.versions, 'incremental')
        self.assertFalse((self.root / C.COMPLETED).exists())

    def test_package_existing_refused(self):
        self.fake_structural_output()
        (self.root / 'dist').mkdir()
        (self.root / 'dist/sunshine-browser_1.3.0_amd64.deb').write_text('prior')
        with self.assertRaises(C.Refusal): C.check_package_space(self.root, self.versions)

    def test_package_unsafe_flags_refused(self):
        flags = self.root / 'customize/generated/flags.conf'
        flags.parent.mkdir(parents=True)
        flags.write_text('# --no-sandbox\n--force-dark-mode\n')
        C.check_flags(self.root)
        flags.write_text('--force-dark-mode --no-sandbox\n')
        with self.assertRaises(C.Refusal): C.check_flags(self.root)

    def test_concurrent_lock(self):
        with C.workspace_lock(self.root):
            with self.assertRaises(C.Refusal):
                with C.workspace_lock(self.root): pass


if __name__ == '__main__': unittest.main()
