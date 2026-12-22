import subprocess
import sys
import unittest


class TestPackageReconfiguresConsoleEncoding(unittest.TestCase):
    """
    Verifies that importing the top-level packages forces stdout/stderr to
    UTF-8, so emoji-laden prints (``❌``/``✅``) don't crash on Windows
    consoles defaulting to cp1252.

    Runs in a subprocess with PYTHONIOENCODING and PYTHONUTF8 explicitly
    cleared so the test exercises the reconfigure path, not an ambient
    environment override.
    """

    def _run(self, code: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={"PATH": ""},  # strip PYTHONIOENCODING / PYTHONUTF8 from inherited env
            check=False,
        )

    def test_package_import_enables_utf8_output(self):
        """
        Either entry point enables UTF-8 output before printing a status marker.
        """
        for package, message in (("app", "❌ ok"), ("database", "✅ ok")):
            with self.subTest(package=package):
                result = self._run(
                    f"import {package}, sys; print(sys.stdout.encoding); print({message!r})"
                )
                self.assertEqual(result.returncode, 0, msg=result.stderr)
                encoding, line = result.stdout.splitlines()
                self.assertEqual(encoding.strip().lower().replace("-", ""), "utf8")
                self.assertEqual(line, message)


if __name__ == "__main__":
    unittest.main()
