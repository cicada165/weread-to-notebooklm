"""
weread_client.py — WeRead (微信读书) session wrapper
──────────────────────────────────────────────────────
Security model:
  • Session cookie is NEVER stored to disk in this module.
  • Cookie is injected once at runtime from the OS Keychain
    (via credentials.py) or an environment variable.
  • All outbound requests are validated against WEREAD_ALLOWED_HOSTS.
  • No telemetry / logging of raw cookie values.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import requests

from .credentials import get_weread_cookie
from .network_guard import assert_allowed_host

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Strict allowlist — any URL not matching these patterns is REJECTED
# ---------------------------------------------------------------------------
WEREAD_ALLOWED_HOSTS: list[str] = [
    r"^https://weread\.qq\.com",
    r"^https://i\.weread\.qq\.com",
    r"^https://b3\.reader\.duokan\.com",  # CDN for book assets
]


def _make_session(cookie_string: str) -> requests.Session:
    """Build a requests.Session with cookie injected and TLS verification on."""
    session = requests.Session()
    # Parse 'key=value; key2=value2' format safely
    for pair in cookie_string.split(";"):
        pair = pair.strip()
        if "=" in pair:
            k, v = pair.split("=", 1)
            session.cookies.set(k.strip(), v.strip(), domain=".weread.qq.com")
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        }
    )
    return session


class WeReadClient:
    """Thin authenticated client for the WeRead private API."""

    def __init__(self) -> None:
        cookie = get_weread_cookie()  # pulled from Keychain / env — never disk
        self._session = _make_session(cookie)

    def get_shelf(self) -> list[dict[str, Any]]:
        """Return the user's bookshelf (title, bookId, author)."""
        url = "https://i.weread.qq.com/shelf/friendshelf/list"
        assert_allowed_host(url, WEREAD_ALLOWED_HOSTS)
        resp = self._session.get(url, timeout=15, verify=True)  # TLS enforced
        resp.raise_for_status()
        data = resp.json()
        logger.debug("Fetched bookshelf — %d items", len(data.get("books", [])))
        return data.get("books", [])

    def get_book_content(self, book_id: str) -> str:
        """
        Fetch plain-text content for a book.

        ⚠️  Prompt-injection note: caller MUST sanitise this output before
        constructing any LLM prompt.  See sanitise.py.
        """
        url = f"https://i.weread.qq.com/book/info?bookId={book_id}"
        assert_allowed_host(url, WEREAD_ALLOWED_HOSTS)
        resp = self._session.get(url, timeout=30, verify=True)
        resp.raise_for_status()
        return resp.json().get("intro", "")
