"""
network_guard.py — Runtime network allowlist enforcement
─────────────────────────────────────────────────────────
Every outbound HTTP call in this project MUST pass through
assert_allowed_host() before the request is dispatched.

If a URL does not match one of the approved patterns the call
is rejected with NetworkPolicyViolation and logged as a
CRITICAL-level security event.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# ── Master allowlist ────────────────────────────────────────────────────────
# Covers ALL legitimate outbound traffic for this pipeline.
# Pattern is matched against the FULL URL (scheme + host + path).
GLOBAL_ALLOWED_PATTERNS: list[str] = [
    # WeRead / Tencent
    r"^https://[a-z0-9-]+\.qq\.com(/|$)",
    r"^https://[a-z0-9-]+\.duokan\.com(/|$)",   # WeRead CDN
    # Google / NotebookLM
    r"^https://[a-z0-9-]+\.google\.com(/|$)",
    r"^https://[a-z0-9-]+\.googleapis\.com(/|$)",
    r"^https://notebooklm\.google\.com(/|$)",
    # OAuth2 flows
    r"^https://accounts\.google\.com(/|$)",
    r"^https://oauth2\.googleapis\.com(/|$)",
]


class NetworkPolicyViolation(RuntimeError):
    """Raised when an outbound request targets a non-allowed host."""


def assert_allowed_host(url: str, extra_patterns: list[str] | None = None) -> None:
    """
    Validate *url* against GLOBAL_ALLOWED_PATTERNS (plus any caller-supplied
    extra_patterns).  Raises NetworkPolicyViolation on failure.
    """
    all_patterns = GLOBAL_ALLOWED_PATTERNS + (extra_patterns or [])

    # Enforce TLS — reject any plain-HTTP URL
    parsed = urlparse(url)
    if parsed.scheme != "https":
        logger.critical(
            "SECURITY: Rejected non-HTTPS URL: %s", url
        )
        raise NetworkPolicyViolation(f"Only HTTPS URLs are permitted. Got: {url!r}")

    for pattern in all_patterns:
        if re.match(pattern, url):
            return  # ✓ approved

    logger.critical(
        "SECURITY: Outbound request to UNAPPROVED host blocked — URL=%r", url
    )
    raise NetworkPolicyViolation(
        f"Outbound request to unapproved host blocked.\n"
        f"  URL: {url!r}\n"
        f"  Approved patterns: {all_patterns}"
    )
