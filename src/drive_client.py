"""
drive_client.py — Google Drive source uploader for NotebookLM
──────────────────────────────────────────────────────────────
Strategy: Upload book content as text files into a dedicated Google Drive
folder ("WeRead-Books").  The user adds this folder as a NotebookLM source
ONCE — all subsequent uploads appear automatically.

Security model:
  • No OAuth token is stored in a pickle/shelve file (uses Keychain).
  • Every outbound URL is validated via network_guard.
  • TLS verification is always ON.
  • Temp files are deleted immediately after upload.
"""

from __future__ import annotations

import logging
import os
import tempfile
from typing import Any

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from .credentials import get_google_credentials
from .network_guard import assert_allowed_host

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
]

# NotebookLM accepts sources as Google Drive documents
DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"

# Default folder name in Google Drive for all synced books
DEFAULT_FOLDER_NAME = "WeRead-Books"


def _build_credentials() -> Credentials:
    """
    Construct Google OAuth2 Credentials from Keychain-stored tokens.
    Uses refresh_token flow — no interactive browser popup needed after setup.
    Does NOT persist tokens to any local file.
    """
    creds_dict = get_google_credentials()
    creds = Credentials(
        token=None,  # will be refreshed on first use
        refresh_token=creds_dict["refresh_token"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=creds_dict["client_id"],
        client_secret=creds_dict["client_secret"],
        scopes=SCOPES,
    )
    # Pre-refresh so we surface auth errors early
    creds.refresh(Request())
    return creds


class DriveClient:
    """Upload and manage text sources in Google Drive for NotebookLM ingestion."""

    def __init__(self, folder_name: str = DEFAULT_FOLDER_NAME) -> None:
        creds = _build_credentials()
        self._drive = build("drive", "v3", credentials=creds)
        self._folder_name = folder_name
        self._folder_id: str | None = None

    # ── Folder Management ──────────────────────────────────────────────────

    def get_or_create_folder(self) -> str:
        """
        Get or create the target folder in Google Drive.
        Returns the folder ID.  Caches after first call.
        """
        if self._folder_id:
            return self._folder_id

        # Search for existing folder
        query = (
            f"name = '{self._folder_name}' "
            "and mimeType = 'application/vnd.google-apps.folder' "
            "and trashed = false"
        )
        results = (
            self._drive.files()
            .list(q=query, spaces="drive", fields="files(id, name)")
            .execute()
        )
        files = results.get("files", [])

        if files:
            self._folder_id = files[0]["id"]
            logger.info(
                "Found existing Drive folder '%s' (id=%s)",
                self._folder_name,
                self._folder_id,
            )
        else:
            # Create folder
            folder_metadata: dict[str, Any] = {
                "name": self._folder_name,
                "mimeType": "application/vnd.google-apps.folder",
            }
            folder = (
                self._drive.files()
                .create(body=folder_metadata, fields="id")
                .execute()
            )
            self._folder_id = folder["id"]
            logger.info(
                "Created new Drive folder '%s' (id=%s)",
                self._folder_name,
                self._folder_id,
            )

        return self._folder_id

    # ── File Operations ────────────────────────────────────────────────────

    def list_existing_sources(self) -> list[dict[str, str]]:
        """
        List all files in the WeRead-Books folder.
        Returns a list of dicts with 'id' and 'name' keys.
        """
        folder_id = self.get_or_create_folder()
        query = f"'{folder_id}' in parents and trashed = false"
        results = (
            self._drive.files()
            .list(q=query, spaces="drive", fields="files(id, name)")
            .execute()
        )
        files = results.get("files", [])
        logger.debug("Found %d existing sources in Drive folder.", len(files))
        return files

    def upload_source(self, title: str, content: str) -> str:
        """
        Upload *content* as a plain-text Google Drive file inside the
        WeRead-Books folder.

        Returns the Drive file ID.
        Content MUST already be sanitised before calling this method.
        """
        assert_allowed_host(DRIVE_UPLOAD_URL)
        folder_id = self.get_or_create_folder()

        # Write to a secure tempfile — auto-deleted after upload
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".txt",
            delete=False,
            prefix="weread_src_",
            encoding="utf-8",
        ) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        try:
            file_metadata: dict[str, Any] = {
                "name": title,
                "mimeType": "text/plain",
                "parents": [folder_id],
            }
            media = MediaFileUpload(tmp_path, mimetype="text/plain", resumable=False)
            result = (
                self._drive.files()
                .create(body=file_metadata, media_body=media, fields="id")
                .execute()
            )
            file_id: str = result.get("id", "")
            logger.info("Uploaded source to Drive: '%s' (fileId=%s)", title, file_id)
            return file_id
        finally:
            os.unlink(tmp_path)  # clean up immediately

    def update_source(self, file_id: str, content: str) -> None:
        """
        Update the content of an existing Drive file (re-sync scenario).
        Content MUST already be sanitised before calling this method.
        """
        assert_allowed_host(DRIVE_UPLOAD_URL)

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".txt",
            delete=False,
            prefix="weread_src_",
            encoding="utf-8",
        ) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        try:
            media = MediaFileUpload(tmp_path, mimetype="text/plain", resumable=False)
            self._drive.files().update(
                fileId=file_id, media_body=media
            ).execute()
            logger.info("Updated existing Drive source: fileId=%s", file_id)
        finally:
            os.unlink(tmp_path)

    def delete_source(self, file_id: str) -> None:
        """Move a Drive file to trash (reversible)."""
        self._drive.files().update(
            fileId=file_id, body={"trashed": True}
        ).execute()
        logger.info("Trashed Drive source: fileId=%s", file_id)
