"""
main.py — Pipeline entry point
───────────────────────────────
Modes:
  --sync-new   Only sync books not yet in state.json (default)
  --sync-all   Re-sync every book on the shelf
  --dry-run    Show what would be synced without making changes
  --book-id    Sync a specific book by ID

Usage:
  python -m src.main                      # sync new books only
  python -m src.main --sync-all           # re-sync everything
  python -m src.main --dry-run            # preview what would sync
  python -m src.main --book-id <BOOK_ID>  # sync one specific book
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Any

from .weread_client import WeReadClient
from .drive_client import DriveClient
from .sanitise import sanitise_book_content
from .state import SyncState

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
    # IMPORTANT: Do NOT log to a file containing credentials.
    # Raw cookie / token values are never interpolated into log messages.
)
logger = logging.getLogger(__name__)


def _build_book_document(
    weread: WeReadClient,
    book_id: str,
    title: str,
    author: str,
) -> str:
    """
    Assemble a comprehensive document for a book by combining
    intro, highlights, and notes — all sanitised.
    """
    sections: list[str] = []

    # Header
    safe_title = sanitise_book_content(title, "title")[:512]
    safe_author = sanitise_book_content(author, "author")[:256]
    sections.append(f"# {safe_title}\n**Author:** {safe_author}\n")

    # Book intro / description
    intro = weread.get_book_content(book_id)
    if intro:
        sections.append("## 简介 (Introduction)\n")
        sections.append(sanitise_book_content(intro, "intro"))
        sections.append("")

    # Full chapter text (正文)
    full_text = weread.get_full_book_text(book_id)
    if full_text:
        sections.append("## 正文 (Full Text)\n")
        sections.append(sanitise_book_content(full_text, "full_text"))
        sections.append("")

    # Highlights (划线)
    bookmarks = weread.get_bookmarks(book_id)
    if bookmarks:
        sections.append(f"## 划线 (Highlights) — {len(bookmarks)} items\n")
        for i, bm in enumerate(bookmarks, 1):
            mark_text = bm.get("markText", "")
            if mark_text:
                safe_text = sanitise_book_content(mark_text, f"highlight_{i}")
                sections.append(f"{i}. {safe_text}\n")

    # Notes / thoughts (笔记/想法)
    reviews = weread.get_reviews(book_id)
    if reviews:
        sections.append(f"## 笔记 (Notes) — {len(reviews)} items\n")
        for i, rv in enumerate(reviews, 1):
            # Reviews may be nested under a "review" key
            review_data = rv.get("review", rv)
            content = review_data.get("content", "")
            if content:
                safe_content = sanitise_book_content(content, f"note_{i}")
                sections.append(f"{i}. {safe_content}\n")

    return "\n".join(sections)


def run(
    *,
    book_id: str | None = None,
    sync_all: bool = False,
    dry_run: bool = False,
) -> None:
    """
    Main pipeline: fetch books from WeRead → sanitise → upload to Drive.

    Default behaviour (--sync-new): only process books not in state.json.
    """
    state = SyncState()
    weread = WeReadClient()

    # ── Determine which books to sync ──────────────────────────────────────

    shelf = weread.get_shelf()

    if book_id:
        # Single-book mode
        targets = [b for b in shelf if b.get("bookId") == book_id]
        if not targets:
            logger.error("Book ID '%s' not found on shelf.", book_id)
            sys.exit(1)
    elif sync_all:
        targets = shelf
        logger.info("--sync-all: processing all %d books.", len(targets))
    else:
        # Default: sync new only
        shelf_ids = {b.get("bookId", "") for b in shelf if b.get("bookId")}
        new_ids = state.find_new_books(shelf_ids)
        if not new_ids:
            logger.info("✓ Everything is up to date. No new books to sync.")
            return
        targets = [b for b in shelf if b.get("bookId") in new_ids]

    if not targets:
        logger.error("No matching books found on shelf.")
        sys.exit(1)

    # ── Dry-run mode ──────────────────────────────────────────────────────

    if dry_run:
        logger.info("── DRY RUN — no changes will be made ──")
        for book in targets:
            bid = book.get("bookId", "unknown")
            title = book.get("title", f"book_{bid}")
            author = book.get("author", "Unknown Author")
            synced = "✓ already synced" if state.is_synced(bid) else "○ NEW"
            logger.info("  [%s] %s by %s (id=%s)", synced, title, author, bid)
        logger.info("Total: %d book(s) would be processed.", len(targets))
        return

    # ── Sync pipeline ─────────────────────────────────────────────────────

    drive = DriveClient()
    synced_count = 0
    error_count = 0

    for book in targets:
        bid = book.get("bookId", "unknown")
        title = book.get("title", f"book_{bid}")
        author = book.get("author", "Unknown Author")
        logger.info("Processing: %s by %s (id=%s)", title, author, bid)

        try:
            # Build the full document (intro + highlights + notes)
            document = _build_book_document(weread, bid, title, author)

            # Check if this book was previously synced (re-sync scenario)
            existing_file_id = state.get_drive_file_id(bid)

            if existing_file_id and sync_all:
                # Update existing Drive file
                drive.update_source(existing_file_id, document)
                file_id = existing_file_id
                logger.info("✓ Updated existing Drive source for '%s'", title)
            else:
                # Upload new file
                file_id = drive.upload_source(
                    f"{title} — {author}", document
                )
                logger.info(
                    "✓ Uploaded to Drive as '%s' (fileId=%s)", title, file_id
                )

            # Record in state
            state.mark_synced(bid, title, author, file_id)
            synced_count += 1

        except Exception:
            logger.exception("✗ Failed to process '%s' (id=%s)", title, bid)
            error_count += 1

    # Persist state after all books are processed
    state.save()
    logger.info(
        "── Done: %d synced, %d errors, %d total ──",
        synced_count,
        error_count,
        len(targets),
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync WeRead (微信读书) books to Google NotebookLM via Drive"
    )
    parser.add_argument("--book-id", help="Specific WeRead bookId to process")
    parser.add_argument(
        "--sync-all",
        action="store_true",
        help="Re-sync all books (not just new ones)",
    )
    parser.add_argument(
        "--sync-new",
        action="store_true",
        default=True,
        help="Only sync books not yet in state (default behaviour)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be synced without making changes",
    )
    args = parser.parse_args()
    run(book_id=args.book_id, sync_all=args.sync_all, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
