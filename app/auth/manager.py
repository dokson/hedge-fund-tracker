"""
UserManager: provision the user's encryption key and send verification and reset emails.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncGenerator, Coroutine
from typing import Any

from fastapi import Depends, Request
from fastapi_users import BaseUserManager, UUIDIDMixin
from fastapi_users.db import SQLAlchemyUserDatabase

from app.auth import api_keys as api_keys_svc
from app.auth.email import send_password_reset_email, send_verification_email
from app.db.models import User
from app.db.session import AsyncSessionLocal
from app.utils.logger import get_logger

logger = get_logger(__name__)

# Retain strong references to in-flight background tasks. Without this the event
# loop only keeps a weak reference, so a fire-and-forget task can be garbage-
# collected mid-execution ("Task was destroyed but it is pending").
_background_tasks: set[asyncio.Task] = set()


def _fire_and_forget(coro: Coroutine[Any, Any, Any], *, what: str) -> None:
    """
    Schedule a coroutine without awaiting it — keeps the HTTP response time
    constant (defeats account-enumeration timing side-channels) — while
    retaining a reference so it isn't GC'd and logging any exception it raises
    instead of silently swallowing it.
    """
    task = asyncio.create_task(coro)
    _background_tasks.add(task)

    def _on_done(t: asyncio.Task) -> None:
        """
        Release the task reference and report background failures.
        """
        _background_tasks.discard(t)
        if not t.cancelled() and t.exception() is not None:
            logger.error("Background task '%s' failed", what, exc_info=t.exception())

    task.add_done_callback(_on_done)


# Secrets used by fastapi-users to sign verification + reset tokens.
# Different per purpose so a leaked verification token can't be replayed as a
# password-reset token. Env vars in production.
RESET_PASSWORD_TOKEN_SECRET = os.environ.get(
    "RESET_PASSWORD_TOKEN_SECRET", "dev-only-change-in-production-reset"
)
VERIFICATION_TOKEN_SECRET = os.environ.get(
    "VERIFICATION_TOKEN_SECRET", "dev-only-change-in-production-verify"
)


class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):  # type: ignore[type-var]
    """
    Hooks fired by fastapi-users at the right lifecycle moments.

    Token lifetimes are explicit (not relying on the library default) so a
    future fastapi-users version can't silently extend our threat window.
    """

    reset_password_token_secret = RESET_PASSWORD_TOKEN_SECRET
    verification_token_secret = VERIFICATION_TOKEN_SECRET
    # 1 hour: enough for a user to read the email and click; short enough that a
    # leaked link from a forwarded inbox is rarely useful.
    reset_password_token_lifetime_seconds = 3600
    # 24 hours: longer because users may sign up and verify the next day.
    verification_token_lifetime_seconds = 86400

    async def on_after_register(self, user: User, request: Request | None = None) -> None:
        """
        Right after signup. Two side effects:

        1. Provision the user's encryption key (DEK) so BYOK works as soon as
           they verify their email and start adding API keys. Done synchronously
           to surface KEK misconfiguration early — better fail signup loudly than
           hand the user a broken account.
        2. Email verification: fastapi-users handles the request via
           `request_verify_token`; we don't need to send it here unless we want
           a custom flow.
        """
        async with AsyncSessionLocal() as session:
            await api_keys_svc.ensure_user_secret(session, user)
            await session.commit()

    async def on_after_request_verify(
        self, user: User, token: str, request: Request | None = None
    ) -> None:
        """
        Fired when fastapi-users generates a verification token. Email send is
        fire-and-forget (`asyncio.create_task`) so the HTTP response time is
        constant whether the SMTP/Resend call takes 50 ms or 5 s — a timing
        side-channel could otherwise be used for account enumeration.
        """
        _fire_and_forget(send_verification_email(user.email, token), what="verification email")

    async def on_after_forgot_password(
        self, user: User, token: str, request: Request | None = None
    ) -> None:
        """
        Fired only when the email matched a real user. We dispatch the email
        as a background task so the response time of /auth/forgot-password
        looks the same to an attacker regardless of whether the email exists,
        making account enumeration via timing impractical.
        """
        _fire_and_forget(send_password_reset_email(user.email, token), what="password reset email")


async def get_user_db() -> AsyncGenerator[SQLAlchemyUserDatabase]:
    """
    Open a fresh session per request for the fastapi-users database adapter.
    """
    async with AsyncSessionLocal() as session:
        yield SQLAlchemyUserDatabase(session, User)  # pyright: ignore[reportArgumentType]


async def get_user_manager(
    user_db: SQLAlchemyUserDatabase = Depends(get_user_db),
) -> AsyncGenerator[UserManager]:
    """
    Factory for UserManager — required by fastapi-users.
    """
    yield UserManager(user_db)
