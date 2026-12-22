"""
Tests for the pre-push bootstrap helper in scripts/run_typechecks.py.
"""

import ast
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.run_typechecks import (  # noqa: E402
    _pipenv_candidates,
    _project_python_version,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]


class TestProjectPythonVersion(unittest.TestCase):
    """
    The launcher pin must be derived from the Pipfile, never hardcoded.
    """

    def _write_pipfile(self, directory: str, version: str) -> Path:
        """
        Write a minimal Pipfile declaring `version` and return its path.
        """
        path = Path(directory) / "Pipfile"
        path.write_text(
            f'[[source]]\nurl = "https://pypi.org/simple"\n\n'
            f'[requires]\npython_version = "{version}"\n',
            encoding="utf-8",
        )
        return path

    def test_matches_the_real_pipfile(self):
        """
        The repo's own Pipfile resolves, so the hook targets the real venv.
        """
        pipfile = _REPO_ROOT / "Pipfile"
        expected = None
        for line in pipfile.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("python_version"):
                expected = line.split("=", 1)[1].strip().strip('"')
                break

        self.assertIsNotNone(expected, "Pipfile declares no python_version")
        self.assertEqual(_project_python_version(pipfile), expected)

    def test_launcher_candidates_follow_the_available_pipfile(self):
        """
        A bumped version reaches the Windows launcher; a missing file yields
        no version or bogus launcher argument and leaves plain pipenv usable.
        """
        with TemporaryDirectory() as tmp:
            for name, version in (("Pipfile", "3.99"), ("absent", None)):
                with self.subTest(name=name):
                    pipfile = self._write_pipfile(tmp, version) if version else Path(tmp) / name
                    self.assertEqual(_project_python_version(pipfile), version)
                    candidates = _pipenv_candidates(pipfile)
                    if version:
                        self.assertIn(["py", "-3.99", "-m", "pipenv"], candidates)
                    else:
                        self.assertTrue(all("None" not in part for c in candidates for part in c))
                        self.assertIn(["pipenv"], candidates)


class TestBootstrapCompatibility(unittest.TestCase):
    """
    The hook runs this file with the ambient interpreter, not the project venv.
    """

    def test_parses_without_project_only_syntax(self):
        """
        Reject syntax the ambient interpreter may not support (PEP 758).
        """
        source = (_REPO_ROOT / "scripts" / "run_typechecks.py").read_text(encoding="utf-8")
        tree = ast.parse(source, feature_version=(3, 9))

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and isinstance(node.type, ast.Tuple):
                self.assertTrue(
                    source.splitlines()[node.lineno - 1]
                    .split("except", 1)[1]
                    .lstrip()
                    .startswith("("),
                    "multi-exception except clauses must stay parenthesized",
                )


if __name__ == "__main__":
    unittest.main()
