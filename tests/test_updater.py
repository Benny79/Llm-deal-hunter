import io
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from dealhunter import updater

GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, env=GIT_ENV)


def make_tree(root: Path, version: str):
    (root / "dealhunter").mkdir(parents=True, exist_ok=True)
    (root / "VERSION").write_text(version + "\n")
    (root / "dealhunter" / "__init__.py").write_text(f"# v{version}\n")
    (root / "dealhunter.sh").write_text("#!/bin/sh\n")


def patched(root: Path, data_dir: Path):
    ver = lambda: (root / "VERSION").read_text().strip()
    return mock.patch.multiple(updater, ROOT=root, DATA_DIR=data_dir, get_version=ver)


class VersionTests(unittest.TestCase):
    def test_parse(self):
        self.assertGreater(updater.parse_version("1.10.0"), updater.parse_version("1.9.9"))
        self.assertEqual(updater.parse_version("v2"), (2, 0, 0))


class GitUpdateTests(unittest.TestCase):
    def test_pull_updates_clone(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            origin, clone = tmp / "origin", tmp / "clone"
            origin.mkdir()
            git(origin, "init", "-q", "-b", "main")
            make_tree(origin, "1.0.0")
            git(origin, "add", "-A")
            git(origin, "commit", "-qm", "v1")
            subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, env=GIT_ENV)

            make_tree(origin, "1.1.0")                      # publish a new version
            git(origin, "commit", "-qam", "v1.1")

            cfg = {"update_branch": "main", "update_version_url": f"file://{origin}/VERSION",
                   "update_zip_url": "file:///unused"}
            steps = []
            with patched(clone, tmp / "data"):
                self.assertTrue(updater.check(cfg)[2])
                new = updater.update(cfg, steps.append)
            self.assertEqual(new, "1.1.0")
            self.assertEqual((clone / "VERSION").read_text().strip(), "1.1.0")
            self.assertIn("Fetching from GitHub", steps)

    def test_refuses_with_local_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            origin, clone = tmp / "origin", tmp / "clone"
            origin.mkdir()
            git(origin, "init", "-q", "-b", "main")
            make_tree(origin, "1.0.0")
            git(origin, "add", "-A")
            git(origin, "commit", "-qm", "v1")
            subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, env=GIT_ENV)
            make_tree(origin, "1.1.0")
            git(origin, "commit", "-qam", "v1.1")
            (clone / "dealhunter" / "__init__.py").write_text("# my edit\n")   # local change

            cfg = {"update_branch": "main", "update_version_url": f"file://{origin}/VERSION",
                   "update_zip_url": "file:///unused"}
            with patched(clone, tmp / "data"):
                with self.assertRaises(updater.UpdateError) as cm:
                    updater.update(cfg)
            self.assertIn("local changes", str(cm.exception))
            self.assertEqual((clone / "VERSION").read_text().strip(), "1.0.0")


class ZipUpdateTests(unittest.TestCase):
    def _zip(self, path: Path, version: str, top="repo-main"):
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(f"{top}/", "")
            z.writestr(f"{top}/VERSION", version + "\n")
            z.writestr(f"{top}/dealhunter/__init__.py", f"# v{version}\n")
            z.writestr(f"{top}/dealhunter/new_module.py", "x = 1\n")
            z.writestr(f"{top}/dealhunter.sh", "#!/bin/sh\n")

    def test_zip_update_with_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root, data = tmp / "app", tmp / "data"
            make_tree(root, "1.0.0")
            (root / "dealhunter" / "stale.py").write_text("old\n")
            self._zip(tmp / "new.zip", "1.2.0")
            (tmp / "VERSION").write_text("1.2.0\n")
            cfg = {"update_version_url": f"file://{tmp}/VERSION", "update_zip_url": f"file://{tmp}/new.zip"}
            with patched(root, data):
                new = updater.update(cfg)
            self.assertEqual(new, "1.2.0")
            self.assertTrue((root / "dealhunter" / "new_module.py").exists())
            self.assertFalse((root / "dealhunter" / "stale.py").exists())
            backups = list((data / "backup").iterdir())
            self.assertEqual(len(backups), 1)
            self.assertEqual((backups[0] / "VERSION").read_text().strip(), "1.0.0")
            self.assertTrue(os.access(root / "dealhunter.sh", os.X_OK))

    def test_bad_zip_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "app"
            make_tree(root, "1.0.0")
            (tmp / "VERSION").write_text("1.2.0\n")
            (tmp / "bad.zip").write_bytes(b"not a zip")
            cfg = {"update_version_url": f"file://{tmp}/VERSION", "update_zip_url": f"file://{tmp}/bad.zip"}
            with patched(root, tmp / "data"):
                with self.assertRaises(updater.UpdateError):
                    updater.update(cfg)
            self.assertEqual((root / "VERSION").read_text().strip(), "1.0.0")

    def test_wrong_project_zip_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "app"
            make_tree(root, "1.0.0")
            with zipfile.ZipFile(tmp / "other.zip", "w") as z:
                z.writestr("other-main/README.md", "hi")
            (tmp / "VERSION").write_text("9.0.0\n")
            cfg = {"update_version_url": f"file://{tmp}/VERSION", "update_zip_url": f"file://{tmp}/other.zip"}
            with patched(root, tmp / "data"):
                with self.assertRaises(updater.UpdateError):
                    updater.update(cfg)
            self.assertEqual((root / "VERSION").read_text().strip(), "1.0.0")

    def test_no_update_when_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "app"
            make_tree(root, "1.0.0")
            (tmp / "VERSION").write_text("1.0.0\n")
            cfg = {"update_version_url": f"file://{tmp}/VERSION", "update_zip_url": "file:///none"}
            with patched(root, tmp / "data"):
                self.assertEqual(updater.update(cfg), "1.0.0")


if __name__ == "__main__":
    unittest.main()
