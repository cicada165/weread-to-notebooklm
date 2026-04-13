"""
setup.py — first-time interactive credential setup
────────────────────────────────────────────────────
Run ONCE from a secure terminal to store credentials in OS Keychain.
This script captures input without echoing to the terminal (getpass)
and NEVER writes anything to disk.
"""

from __future__ import annotations

import getpass
import sys

from src.credentials import store_weread_cookie, store_google_credentials


def prompt_hidden(label: str) -> str:
    """Prompt for a secret value without echoing to the terminal."""
    value = getpass.getpass(f"{label}: ").strip()
    if not value:
        print(f"[ERROR] {label} cannot be empty.", file=sys.stderr)
        sys.exit(1)
    return value


def main() -> None:
    print("=" * 60)
    print("  weread-to-notebooklm  •  First-Time Credential Setup")
    print("  Credentials are stored in your OS Keychain ONLY.")
    print("  Nothing is written to disk.")
    print("=" * 60)
    print()

    print("── WeChat / WeRead ──────────────────────────────────────")
    print("Paste your WeRead session cookie string.")
    print("(Obtain via: Browser DevTools → Application → Cookies → weread.qq.com)")
    weread_cookie = prompt_hidden("WeRead session cookie")
    store_weread_cookie(weread_cookie)
    print("✓ WeRead cookie stored in Keychain.")
    print()

    print("── Google OAuth2 ────────────────────────────────────────")
    print("Obtain a refresh token from https://console.cloud.google.com/")
    google_client_id = prompt_hidden("Google Client ID")
    google_client_secret = prompt_hidden("Google Client Secret")
    google_refresh_token = prompt_hidden("Google Refresh Token")
    store_google_credentials(google_client_id, google_client_secret, google_refresh_token)
    print("✓ Google credentials stored in Keychain.")
    print()
    print("Setup complete.  Run:  python -m src.main")


if __name__ == "__main__":
    main()
