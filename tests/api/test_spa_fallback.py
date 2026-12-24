import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.paths import _FRONTEND_ROOT
from app.server import app

client = TestClient(app)


class TestAccountRoutes(unittest.TestCase):
    def test_unknown_account_resources_never_return_the_spa(self):
        """
        Extensionless account URLs must still return JSON 404s when the SPA is built.
        """
        with tempfile.TemporaryDirectory() as tmp, patch("app.server._FRONTEND_ROOT", Path(tmp)):
            (Path(tmp) / "index.html").write_text("<html></html>", encoding="utf-8")
            for path in ("/users/missing/item", "/auth/missing"):
                with self.subTest(path=path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 404)
                    self.assertIn("application/json", response.headers["content-type"])


class TestDottedRoutes(unittest.TestCase):
    def test_only_stock_and_fund_pages_may_hold_a_dot(self):
        with tempfile.TemporaryDirectory() as tmp, patch("app.server._FRONTEND_ROOT", Path(tmp)):
            (Path(tmp) / "index.html").write_text("<html></html>", encoding="utf-8")
            for path, status in (
                ("/stock/BRK.B", 200),
                ("/funds/J.P. Example", 200),
                ("/assets/x.js", 404),
                ("/favicon.ico", 404),
            ):
                with self.subTest(path=path):
                    self.assertEqual(client.get(path).status_code, status)


@unittest.skipUnless(
    (_FRONTEND_ROOT / "index.html").exists(), "frontend not built (app/frontend/dist missing)"
)
class TestSpaFallback(unittest.TestCase):
    """The catch-all must serve index.html for app routes only, never for assets.

    A stale hashed bundle answered with HTML leaves the page blank and shows no
    404 in the network log, so the miss has to surface as a real 404.
    """

    def test_missing_asset_is_404(self):
        """A hashed bundle that no longer exists 404s instead of returning HTML."""
        for path in (
            "/assets/index-OLDHASH.js",
            "/assets/index-OLDHASH.css",
            "/fonts/missing.woff2",
            "/logo-missing.png",
            "/favicon-999.png",
        ):
            with self.subTest(path=path):
                resp = client.get(path)
                self.assertEqual(resp.status_code, 404)
                self.assertNotIn("text/html", resp.headers.get("content-type", ""))

    def test_app_route_serves_index_html(self):
        """An extension-less route falls back to the SPA shell."""
        resp = client.get("/performance")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers["content-type"])
        self.assertIn('<div id="root">', resp.text)

    def test_existing_asset_is_served_with_its_mime_type(self):
        """A real built asset is still served, with a JS (not HTML) content type."""
        bundles = sorted((_FRONTEND_ROOT / "assets").glob("*.js"))
        if not bundles:
            self.skipTest("no built JS bundle in app/frontend/dist/assets")
        resp = client.get(f"/assets/{bundles[0].name}")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("javascript", resp.headers["content-type"])

    def test_api_prefix_still_json_404(self):
        """Unknown /api/ paths keep their JSON 404."""
        resp = client.get("/api/does-not-exist")
        self.assertEqual(resp.status_code, 404)
        self.assertNotIn("text/html", resp.headers.get("content-type", ""))
