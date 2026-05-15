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

    # ── Bookshelf ──────────────────────────────────────────────────────────

    def get_shelf(self) -> list[dict[str, Any]]:
        """
        Return the user's OWN bookshelf (title, bookId, author, etc.).

        Uses ``shelf/sync`` — the canonical endpoint for the authenticated
        user's personal library (书单).  NOT ``shelf/friendshelf/list`` which
        returns *other* users' bookshelves.
        """
        url = "https://i.weread.qq.com/shelf/sync"
        assert_allowed_host(url, WEREAD_ALLOWED_HOSTS)
        resp = self._session.get(url, timeout=15, verify=True)  # TLS enforced
        resp.raise_for_status()
        data = resp.json()
        # shelf/sync wraps books inside a "books" list,
        # each item may have a nested "bookInfo" dict.
        raw_books = data.get("books", [])
        books: list[dict[str, Any]] = []
        for entry in raw_books:
            if isinstance(entry, dict):
                # Some responses nest book metadata under "bookInfo"
                book_info = entry.get("bookInfo", entry)
                books.append(book_info)
        logger.info("Fetched bookshelf — %d items", len(books))
        return books

    def get_shelf_book_ids(self) -> set[str]:
        """Return a set of all bookId strings on the user's shelf."""
        shelf = self.get_shelf()
        return {
            b.get("bookId", "") for b in shelf if b.get("bookId")
        }

    # ── Book Content ───────────────────────────────────────────────────────

    def get_book_info(self, book_id: str) -> dict[str, Any]:
        """
        Fetch book metadata (title, author, intro, cover, etc.).

        ⚠️  Prompt-injection note: caller MUST sanitise this output before
        constructing any LLM prompt.  See sanitise.py.
        """
        url = f"https://i.weread.qq.com/book/info?bookId={book_id}"
        assert_allowed_host(url, WEREAD_ALLOWED_HOSTS)
        resp = self._session.get(url, timeout=30, verify=True)
        resp.raise_for_status()
        return resp.json()

    def get_book_content(self, book_id: str) -> str:
        """Fetch the book intro/description as plain text."""
        info = self.get_book_info(book_id)
        return info.get("intro", "")

    # ── Highlights & Annotations ───────────────────────────────────────────

    def get_bookmarks(self, book_id: str) -> list[dict[str, Any]]:
        """
        Fetch the user's highlights (划线) for a book.

        Each bookmark typically contains:
          - bookmarkId, chapterUid, range, markText, createTime, style
        """
        url = f"https://i.weread.qq.com/book/bookmarklist?bookId={book_id}"
        assert_allowed_host(url, WEREAD_ALLOWED_HOSTS)
        resp = self._session.get(url, timeout=30, verify=True)
        resp.raise_for_status()
        data = resp.json()
        bookmarks = data.get("updated", [])
        logger.debug(
            "Fetched %d bookmarks for bookId=%s", len(bookmarks), book_id
        )
        return bookmarks

    def get_reviews(self, book_id: str) -> list[dict[str, Any]]:
        """
        Fetch the user's notes/thoughts (笔记/想法) for a book.

        Each review typically contains:
          - reviewId, chapterUid, content, createTime, type
        """
        url = f"https://i.weread.qq.com/review/list?bookId={book_id}"
        assert_allowed_host(url, WEREAD_ALLOWED_HOSTS)
        resp = self._session.get(url, timeout=30, verify=True)
        resp.raise_for_status()
        data = resp.json()
        reviews = data.get("reviews", [])
        logger.debug(
            "Fetched %d reviews for bookId=%s", len(reviews), book_id
        )
        return reviews

    # ── Chapter Content ────────────────────────────────────────────────────

    def get_chapter_list(self, book_id: str) -> list[dict[str, Any]]:
        """
        Fetch the table of contents (chapter list) for a book.

        Each chapter typically contains:
          - chapterUid, title, level, anchor
        """
        url = f"https://i.weread.qq.com/book/chapterInfos?bookIds={book_id}"
        assert_allowed_host(url, WEREAD_ALLOWED_HOSTS)
        resp = self._session.get(url, timeout=30, verify=True)
        resp.raise_for_status()
        data = resp.json()
        # Response is {"data": [{"bookId": ..., "updated": [...chapters]}]}
        book_entries = data.get("data", [])
        for entry in book_entries:
            if entry.get("bookId") == book_id:
                chapters = entry.get("updated", [])
                logger.debug(
                    "Fetched %d chapters for bookId=%s", len(chapters), book_id
                )
                return chapters
        return []

    def get_chapter_content(self, book_id: str, chapter_uid: int) -> str:
        """
        Fetch the full text content for a single chapter.

        Returns the chapter body as plain text. The API returns HTML-like
        content which will be sanitised downstream by sanitise.py.
        """
        url = (
            f"https://i.weread.qq.com/book/chapter"
            f"?bookId={book_id}&chapterUid={chapter_uid}"
        )
        assert_allowed_host(url, WEREAD_ALLOWED_HOSTS)
        resp = self._session.get(url, timeout=60, verify=True)
        resp.raise_for_status()
        data = resp.json()
        return data.get("chapterContent", "")

    def get_full_book_text(self, book_id: str) -> str:
        """
        Fetch all chapter text for a book, concatenated in order.

        Returns the full book content as a single string with chapter
        titles as section headers.
        """
        chapters = self.get_chapter_list(book_id)
        if not chapters:
            logger.info("No chapters available for bookId=%s", book_id)
            return ""

        parts: list[str] = []
        for ch in chapters:
            ch_uid = ch.get("chapterUid")
            ch_title = ch.get("title", f"Chapter {ch_uid}")
            if ch_uid is None:
                continue
            try:
                content = self.get_chapter_content(book_id, ch_uid)
                if content:
                    parts.append(f"### {ch_title}\n\n{content}")
            except Exception:
                logger.warning(
                    "Failed to fetch chapter %s (%s) for bookId=%s — skipping",
                    ch_uid, ch_title, book_id,
                )
        full_text = "\n\n---\n\n".join(parts)
        logger.info(
            "Fetched full text for bookId=%s — %d chapters, %d chars",
            book_id, len(parts), len(full_text),
        )
        return full_text
