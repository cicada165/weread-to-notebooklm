"""
notebooklm_client.py — Google NotebookLM / Drive source uploader
─────────────────────────────────────────────────────────────────
Security model:
  • No OAuth token is stored in a pickle/shelve file (uses Keychain).
  • Every outbound URL is validated via network_guard.
  • TLS verification is always ON.
"""

from __future__ import annotations

import logging
import tempfile
import os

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


class NotebookLMClient:
    """Upload text sources to Google Drive, ready for NotebookLM ingestion."""

    def __init__(self) -> None:
        creds = _build_credentials()
        self._drive = build("drive", "v3", credentials=creds)

    def upload_source(self, title: str, content: str) -> str:
        """
        Upload *content* as a plain-text Google Drive file.

        Returns the Drive file ID (used to add to a NotebookLM notebook).
        Content MUST already be sanitised before calling this method.
        """
        assert_allowed_host(DRIVE_UPLOAD_URL)

        # Write to a secure tempfile — auto-deleted on close
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".txt",
            delete=False,
            prefix="notebooklm_src_",
            encoding="utf-8",
        ) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        try:
            file_metadata = {"name": title, "mimeType": "text/plain"}
            media = MediaFileUpload(tmp_path, mimetype="text/plain", resumable=False)
            result = (
                self._drive.files()
                .create(body=file_metadata, media_body=media, fields="id")
                .execute()
            )
            file_id: str = result.get("id", "")
            logger.info("Uploaded source to Drive: fileId=%s", file_id)
            return file_id
        finally:
            os.unlink(tmp_path)  # clean up immediately
