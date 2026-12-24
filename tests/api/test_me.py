import unittest
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.dependencies import current_active_verified_user
from app.db.models import ApiKey, AuditLog, StarredItem, StarredItemType, User, UserTier
from app.server import app


class TestExport(unittest.TestCase):
    def test_export_contains_own_stars_and_key_metadata_only(self):
        """
        Include revoked keys, but never ciphertext, passwords or another account's data.
        """
        now = datetime.now(UTC)
        user = User(
            id=uuid.uuid4(),
            email="test@example.org",
            hashed_password="password-hash",
            created_at=now,
            updated_at=now,
            tier=UserTier.FREE,
        )
        engine = create_engine(
            "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        self.addCleanup(engine.dispose)
        for model in (ApiKey, StarredItem):
            model.metadata.tables[model.__tablename__].create(engine)
        db = self.enterContext(Session(engine))
        other = uuid.uuid4()
        for owner, provider, revoked in (
            (user.id, "google", None),
            (user.id, "groq", now),
            (other, "nvidia", None),
        ):
            db.add(
                ApiKey(
                    id=uuid.uuid4(),
                    user_id=owner,
                    provider=provider,
                    encrypted_value=b"ciphertext",
                    last4="XXXX",
                    created_at=now,
                    revoked_at=revoked,
                )
            )
        for owner, ticker in ((user.id, "AAA"), (other, "BBB")):
            db.add(
                StarredItem(
                    id=uuid.uuid4(),
                    user_id=owner,
                    item_type=StarredItemType.STOCK,
                    item_id=ticker,
                    note="research",
                    starred_at=now,
                )
            )
        db.commit()

        def execute(stmt):
            """
            Run scoped queries in memory; the PostgreSQL-only audit table has no events.
            """
            if stmt.column_descriptions[0]["entity"] is AuditLog:
                empty = MagicMock()
                empty.scalars.return_value.all.return_value = []
                return empty
            return db.execute(stmt)

        with (
            patch.dict(app.dependency_overrides, {current_active_verified_user: lambda: user}),
            patch("app.api.me.AsyncSessionLocal") as session,
        ):
            session.return_value.__aenter__.return_value.execute = AsyncMock(side_effect=execute)
            response = TestClient(app).get("/api/me/export")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertNotIn("ciphertext", response.text)
        self.assertNotIn("password-hash", response.text)
        with self.subTest(section="keys"):
            keys = {key["provider"]: key for key in data["api_keys"]}
            self.assertEqual(set(keys), {"google", "groq"})
            self.assertIsNotNone(keys["groq"]["revoked_at"])
            self.assertNotIn("encrypted_value", keys["google"])
        with self.subTest(section="stars"):
            self.assertEqual([star["item_id"] for star in data["starred_items"]], ["AAA"])
            self.assertEqual(data["starred_items"][0]["note"], "research")
