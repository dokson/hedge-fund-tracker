import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.server import app

client = TestClient(app)


class TestForeignPages(unittest.TestCase):
    """
    A page of another site must not drive the login-less local tool.
    """

    def _post(self, headers: dict[str, str]) -> int:
        """
        Status of an operator POST that needs no CORS preflight.
        """
        with patch("app.database.get_funds_missing_quarters", return_value={}):
            return client.post("/api/funds-missing-quarters", headers=headers).status_code

    def test_host_names_in_local_mode(self):
        """
        Only a public DNS name can be re-pointed at the loopback address.
        """
        for host, status in (
            ("localhost:8001", 200),
            ("127.0.0.1:8000", 200),
            ("[::1]:8000", 200),
            ("192.168.1.20:8000", 200),
            ("evil.example:8000", 403),
            ("127.0.0.1.evil.example", 403),
            ("localhost.evil.example", 403),
        ):
            with self.subTest(host=host):
                self.assertEqual(client.get("/health", headers={"Host": host}).status_code, status)

    def test_a_deployment_is_reached_by_its_own_name(self):
        """
        Production has a login and a public name.
        """
        with patch("app.auth.backend.COOKIE_SECURE", True):
            response = client.get("/health", headers={"Host": "tracker.example"})
        self.assertEqual(response.status_code, 200)

    def test_writes_by_origin(self):
        """
        The app's own pages and non-browser clients write; other sites' pages do not.
        """
        for name, headers, status in (
            ("no browser", {}, 200),
            (
                "own page on another port",
                {
                    "Host": "localhost:8003",
                    "Origin": "http://localhost:8003",
                    "Sec-Fetch-Site": "same-origin",
                },
                200,
            ),
            (
                "vite proxy",
                {
                    "Host": "localhost:8000",
                    "Origin": "http://localhost:8080",
                    "Sec-Fetch-Site": "same-origin",
                },
                200,
            ),
            (
                "browser without fetch metadata",
                {"Host": "127.0.0.1:8003", "Origin": "http://127.0.0.1:8003"},
                200,
            ),
            (
                "other site",
                {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
                403,
            ),
            ("other site, old browser", {"Origin": "https://evil.example"}, 403),
            ("sandboxed frame", {"Origin": "null", "Sec-Fetch-Site": "cross-site"}, 403),
            (
                "another local app",
                {
                    "Host": "localhost:8000",
                    "Origin": "http://localhost:3000",
                    "Sec-Fetch-Site": "same-site",
                },
                403,
            ),
        ):
            with self.subTest(name):
                self.assertEqual(self._post(headers), status)


if __name__ == "__main__":
    unittest.main()
