"""
main.py — Pipeline entry point
───────────────────────────────
Flow:
  WeRead bookshelf → fetch content → sanitise → upload to Drive → NotebookLM

Usage:
  python -m src.main [--book-id BOOK_ID]
"""

from __future__ import annotations

import argparse
import logging
import sys

from .weread_client import WeReadClient
from .notebooklm_client import NotebookLMClient
from .sanitise import build_notebooklm_payload

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
    # IMPORTANT: Do NOT log to a file containing credentials.
    # Raw cookie / token values are never interpolated into log messages.
)
logger = logging.getLogger(__name__)


def run(book_id: str | None = None) -> None:
    weread = WeReadClient()
    notebooklm = NotebookLMClient()

    shelf = weread.get_shelf()
    targets = [b for b in shelf if book_id is None or b.get("bookId") == book_id]

    if not targets:
        logger.error("No matching books found on shelf.")
        sys.exit(1)

    for book in targets:
        bid = book.get("bookId", "unknown")
        title = book.get("title", f"book_{bid}")
        author = book.get("author", "Unknown Author")
        logger.info("Processing: %s by %s (id=%s)", title, author, bid)

        raw_content = weread.get_book_content(bid)
        payload = build_notebooklm_payload(title, author, raw_content)

        file_id = notebooklm.upload_source(payload["title"], payload["content"])
        logger.info("✓ Uploaded to Drive as '%s' (fileId=%s)", title, file_id)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync WeRead highlights to NotebookLM"
    )
    parser.add_argument("--book-id", help="Specific WeRead bookId to process")
    args = parser.parse_args()
    run(book_id=args.book_id)


if __name__ == "__main__":
    main()
