import unittest
from unittest.mock import patch

from app.auth.email import send_password_reset_email, send_verification_email


class TestMailFallback(unittest.IsolatedAsyncioTestCase):
    async def test_unconfigured_production_mail_never_logs_tokens(self):
        """
        Neither kind of credential link should be disclosed by the dev fallback.
        """
        with (
            patch("app.auth.email.RESEND_API_KEY", ""),
            patch("app.auth.backend.COOKIE_SECURE", True),
            self.assertLogs("app.auth.email", level="INFO") as logs,
        ):
            await send_password_reset_email("user@example.org", "reset-secret")
            await send_verification_email("user@example.org", "verify-secret")
        self.assertNotIn("reset-secret", str(logs.output))
        self.assertNotIn("verify-secret", str(logs.output))
