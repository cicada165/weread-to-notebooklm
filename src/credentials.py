"""
credentials.py — Centralised, secure credential retrieval
──────────────────────────────────────────────────────────
Priority order:
  1. OS Keychain via `keyring` (macOS Keychain / Linux Secret Service)
  2. Environment variable (CI / Docker use-case)
  3. Raise — NEVER fall back to plaintext file

No credential is EVER:
  • Logged to disk or stdout
  • Stored in a pickle / shelve file
  • Written to a .env file by this module
"""

from __future__ import annotations

import os
import logging

import keyring

logger = logging.getLogger(__name__)

# Service names used in the OS Keychain
KEYCHAIN_SERVICE = "weread-to-notebooklm"

WEREAD_COOKIE_KEY = "weread_session_cookie"
GOOGLE_REFRESH_TOKEN_KEY = "google_refresh_token"
GOOGLE_CLIENT_ID_KEY = "google_client_id"
GOOGLE_CLIENT_SECRET_KEY = "google_client_secret"


def _get_secret(key: str, env_var: str) -> str:
    """
    Retrieve a secret: Keychain first, then environment variable.
    Raises RuntimeError if neither source provides a value.
    """
    # 1. OS Keychain (may not be available in CI environments)
    try:
        value = keyring.get_password(KEYCHAIN_SERVICE, key)
        if value:
            logger.debug("Loaded '%s' from OS Keychain.", key)
            return value
    except Exception:
        logger.debug("Keychain unavailable for '%s', trying env var.", key)

    # 2. Environment variable
    value = os.environ.get(env_var, "").strip()
    if value:
        logger.debug("Loaded '%s' from environment variable.", key)
        return value

    raise RuntimeError(
        f"Secret '{key}' not found in OS Keychain (service={KEYCHAIN_SERVICE!r}) "
        f"or environment variable '{env_var}'.  "
        f"Store it with:  keyring set {KEYCHAIN_SERVICE!r} {key!r}"
    )


def get_weread_cookie() -> str:
    return _get_secret(WEREAD_COOKIE_KEY, "WEREAD_SESSION_COOKIE")


def get_google_credentials() -> dict[str, str]:
    return {
        "client_id": _get_secret(GOOGLE_CLIENT_ID_KEY, "GOOGLE_CLIENT_ID"),
        "client_secret": _get_secret(GOOGLE_CLIENT_SECRET_KEY, "GOOGLE_CLIENT_SECRET"),
        "refresh_token": _get_secret(GOOGLE_REFRESH_TOKEN_KEY, "GOOGLE_REFRESH_TOKEN"),
    }


# ---------------------------------------------------------------------------
# Helpers for first-time setup (interactive, run once)
# ---------------------------------------------------------------------------

def store_weread_cookie(cookie: str) -> None:
    """Store the WeChat session cookie in the OS Keychain (interactive setup)."""
    keyring.set_password(KEYCHAIN_SERVICE, WEREAD_COOKIE_KEY, cookie)
    logger.info("WeRead cookie stored in OS Keychain.")


def store_google_credentials(client_id: str, client_secret: str, refresh_token: str) -> None:
    """Store Google OAuth2 credentials in the OS Keychain (interactive setup)."""
    keyring.set_password(KEYCHAIN_SERVICE, GOOGLE_CLIENT_ID_KEY, client_id)
    keyring.set_password(KEYCHAIN_SERVICE, GOOGLE_CLIENT_SECRET_KEY, client_secret)
    keyring.set_password(KEYCHAIN_SERVICE, GOOGLE_REFRESH_TOKEN_KEY, refresh_token)
    logger.info("Google credentials stored in OS Keychain.")
