import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.utils.version import get_version


class TestVersion(unittest.TestCase):
    def setUp(self):
        """
        Clears the lru_cache so each test reads the helper from scratch.
        """
        get_version.cache_clear()

    def tearDown(self):
        """
        Restores cache state so other tests in the suite see a clean read.
        """
        get_version.cache_clear()

    def test_reads_version_from_package_json(self):
        """
        Returns the value of the `version` field declared in
        app/frontend/package.json — the canonical source-of-truth for the
        whole repo.
        """
        repo_root = Path(__file__).resolve().parents[2]
        with (repo_root / "app" / "frontend" / "package.json").open(encoding="utf-8") as f:
            expected = json.load(f)["version"]
        self.assertEqual(get_version(), expected)

    def test_falls_back_when_package_version_is_unavailable(self):
        """
        A missing file, malformed JSON, absent version or blank version uses the fallback.
        """
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "package.json"
            with patch("app.utils.version._PACKAGE_JSON", package):
                for content in (
                    None,
                    "{ not json",
                    '{"name":"hedge-fund-tracker"}',
                    '{"version":"   "}',
                ):
                    with self.subTest(content=content):
                        get_version.cache_clear()
                        if content is not None:
                            package.write_text(content, encoding="utf-8")
                        self.assertEqual(get_version(), "0.0.0")


if __name__ == "__main__":
    unittest.main()
