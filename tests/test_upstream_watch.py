import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "upstream_watch", Path(__file__).resolve().parents[1] / "scripts/upstream_watch.py")
watcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watcher)


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "VERSION"
        self.path.write_text("BRAVE_VERSION=1.101.68\n")
        self.calls = []
        self.versions = {"tag_name": "v1.101.69", "draft": False, "prerelease": False}
        self.pages = [[]]

    def api(self, *args):
        self.calls.append(args)
        if args[0].endswith("releases/latest"):
            return self.versions
        if args[0].endswith("state=all&per_page=100"):
            return self.pages
        self.assertIn("POST", args)
        self.assertEqual(args[0], "repos/Horizon-Computers/Sunshine/issues")
        return {"number": 123}

    def test_new_release_once(self):
        self.assertIn("#123", watcher.watch(self.path, self.api))
        self.assertEqual(len(self.calls), 3)
        self.assertIn("--paginate", self.calls[1])
        self.assertIn("title=Veille Brave : nouvelle release v1.101.69", self.calls[2])
        self.pages = [[], [{"title": "Veille Brave : nouvelle release v1.101.69", "state": "closed"}]]
        self.calls.clear()
        self.assertIn("déjà", watcher.watch(self.path, self.api))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.path.read_text(), "BRAVE_VERSION=1.101.68\n")

    def test_equal_or_older_never_writes(self):
        for tag in ("v1.101.68", "v1.99.999"):
            self.versions["tag_name"] = tag
            self.calls.clear()
            self.assertIn("aucune", watcher.watch(self.path, self.api))
            self.assertEqual(len(self.calls), 1)

    def test_nonstable_or_malformed_no_issue(self):
        for tag in ("v1.102.0-beta", "invalid", "v1.2.3.4"):
            self.versions["tag_name"] = tag
            self.calls.clear()
            with self.assertRaises(ValueError):
                watcher.watch(self.path, self.api)
            self.assertEqual(len(self.calls), 1)
        self.versions["tag_name"] = "v1.102.0"
        self.versions["prerelease"] = True
        with self.assertRaises(ValueError):
            watcher.watch(self.path, self.api)

    def test_invalid_pinned_never_calls_api(self):
        self.path.write_text("BRAVE_VERSION=1.101.68\nBRAVE_VERSION=1.0.0\n")
        with self.assertRaises(ValueError):
            watcher.watch(self.path, self.api)
        self.assertEqual(self.calls, [])

    def test_malformed_issue_list_never_writes(self):
        self.pages = {"unexpected": True}
        with self.assertRaises(ValueError):
            watcher.watch(self.path, self.api)
        self.assertEqual(len(self.calls), 2)

    def test_pr_same_title_not_an_issue(self):
        self.pages = [[{"title": "Veille Brave : nouvelle release v1.101.69", "pull_request": {}}]]
        self.assertIn("#123", watcher.watch(self.path, self.api))


if __name__ == "__main__":
    unittest.main()
