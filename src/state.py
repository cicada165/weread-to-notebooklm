"""
state.py — Sync state persistence
───────────────────────────────────
Tracks which books have been synced to Google Drive so that subsequent
runs can detect and process only NEW additions to the user's 书单.

State is stored as a JSON file at:
  ~/.weread-notebooklm/state.json

This file contains NO credentials — only book IDs, titles, and timestamps.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_STATE_DIR = Path.home() / ".weread-notebooklm"
DEFAULT_STATE_FILE = Path(
    os.environ.get("WEREAD_STATE_FILE", str(DEFAULT_STATE_DIR / "state.json"))
)


class SyncState:
    """Manage the set of previously-synced books."""

    def __init__(self, state_file: Path | None = None) -> None:
        self._path = state_file or DEFAULT_STATE_FILE
        self._data: dict[str, dict[str, Any]] = {}
        self._load()

    # ── Persistence ────────────────────────────────────────────────────────

    def _load(self) -> None:
        """Load state from disk.  Missing file → empty state (first run)."""
        if self._path.exists():
            try:
                with open(self._path, encoding="utf-8") as f:
                    self._data = json.load(f)
                logger.debug("Loaded sync state: %d books tracked", len(self._data))
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Corrupt state file — resetting: %s", exc)
                self._data = {}
        else:
            logger.info("No state file found at %s — first run.", self._path)

    def save(self) -> None:
        """Persist current state to disk."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)
        logger.debug("Saved sync state: %d books tracked", len(self._data))

    # ── Query ──────────────────────────────────────────────────────────────

    @property
    def synced_book_ids(self) -> set[str]:
        """Return the set of book IDs that have been synced."""
        return set(self._data.keys())

    def is_synced(self, book_id: str) -> bool:
        """Check whether a book has already been synced."""
        return book_id in self._data

    def get_entry(self, book_id: str) -> dict[str, Any] | None:
        """Get the full state entry for a book, or None."""
        return self._data.get(book_id)

    def get_drive_file_id(self, book_id: str) -> str | None:
        """Get the Google Drive file ID for a previously-synced book."""
        entry = self._data.get(book_id)
        if entry:
            return entry.get("drive_file_id")
        return None

    # ── Mutation ───────────────────────────────────────────────────────────

    def mark_synced(
        self,
        book_id: str,
        title: str,
        author: str,
        drive_file_id: str,
    ) -> None:
        """Record a successful sync for a book."""
        self._data[book_id] = {
            "title": title,
            "author": author,
            "drive_file_id": drive_file_id,
            "last_synced_at": datetime.now(timezone.utc).isoformat(),
        }

    def remove(self, book_id: str) -> None:
        """Remove a book from the synced state."""
        self._data.pop(book_id, None)

    def clear(self) -> None:
        """Reset all sync state."""
        self._data.clear()

    # ── Diff ───────────────────────────────────────────────────────────────

    def find_new_books(self, current_shelf_ids: set[str]) -> set[str]:
        """
        Compare the current shelf against synced state.
        Returns the set of book IDs that are on the shelf but NOT yet synced.
        """
        new = current_shelf_ids - self.synced_book_ids
        if new:
            logger.info("Detected %d new book(s) to sync.", len(new))
        else:
            logger.info("No new books — shelf is fully synced.")
        return new
