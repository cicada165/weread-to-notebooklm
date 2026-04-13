# weread-to-notebooklm

Sync your WeRead (微信读书) bookshelf to Google NotebookLM — **with full security hardening**.

> ⚠️ **Security-first fork.** This branch (`feature/secure-pipeline`) incorporates a full SAST audit
> and replaces all common insecure patterns (pickle tokens, plaintext cookies, open egress) with
> hardened alternatives. See [`SECURITY.md`](SECURITY.md) for details.

---

## Architecture

```
WeRead API (*.qq.com)
    │  session cookie from OS Keychain
    ▼
WeReadClient           →  book content (raw)
    │
    ▼
sanitise.py            →  strip HTML, redact injection patterns, CDATA-fence
    │
    ▼
NotebookLMClient       →  upload to Google Drive (OAuth2 via OS Keychain)
    │
    ▼
NotebookLM notebook    ←  source ingested
```

All outbound HTTP is validated against a domain allowlist **before** the packet leaves the process.

---

## Quick Start

### 1. Install dependencies
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### 2. Store credentials (OS Keychain — nothing written to disk)
```bash
python setup_credentials.py
```

### 3. Run
```bash
python -m src.main                    # full bookshelf
python -m src.main --book-id <id>    # specific book
```

### 4. Run security audit on your environment
```bash
pip-audit                             # CVE scan of installed packages
bandit -c bandit.yaml -r src/         # Python SAST scan
```

---

## Security Design

| Control | Implementation |
|---|---|
| Credentials | OS Keychain (`keyring`) — never disk or pickle |
| Network egress | Runtime allowlist (`network_guard.py`) |
| TLS | Always `verify=True`, no plain-HTTP |
| Prompt injection | `sanitise.py` with regex blocklist + CDATA fencing |
| Dependency CVEs | Playwright ≥ 1.55.1 (CVE-2025-59288 patched) |
| SAST | Bandit + pip-audit in dev dependencies |
| Container | Non-root Dockerfile with env-var credentials |

See the full audit report: [`sast_security_audit.md`](sast_security_audit.md).