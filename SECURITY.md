# Security Design — weread-to-notebooklm

> This document describes the threat model, security controls, and operational
> guidance for the hardened pipeline on the `feature/secure-pipeline` branch.

---

## 1. Threat Model

| # | Threat | Attacker Profile | Impact |
|---|--------|-------------------|--------|
| T1 | **Credential theft** — session cookie or OAuth tokens leak to disk, logs, or VCS | Opportunistic (local file access, git history scraping) | Full account takeover of WeRead / Google |
| T2 | **Network exfiltration** — malicious dependency or injected code sends data to unapproved hosts | Supply-chain / compromised package | Data loss, credential exfiltration |
| T3 | **Prompt injection** — book content contains adversarial instructions that hijack downstream LLM behaviour | Content author / third-party book data | Unintended LLM actions, data leakage via model output |
| T4 | **Dependency CVEs** — known vulnerabilities in transitive dependencies | Automated scanners, opportunistic exploitation | RCE, privilege escalation, DoS |
| T5 | **Insecure transport** — plain-HTTP requests expose data in transit | Network eavesdropper (MITM) | Credential / content interception |
| T6 | **Pickle deserialisation** — token storage via `pickle.load()` enables arbitrary code execution | Attacker who can modify token files | Full RCE on host |

---

## 2. Controls Matrix

| Threat | Control | Implementation | File |
|--------|---------|----------------|------|
| T1 | **OS Keychain storage** | All credentials stored via `keyring` (macOS Keychain / Linux Secret Service). Never written to disk, pickle, `.env`, or logs. | `src/credentials.py` |
| T1 | **`.gitignore` safety net** | Aggressive patterns block `*.pickle`, `*.env`, `token.json`, `client_secret*.json`, `cookies.*`, and session state files. | `.gitignore` |
| T1 | **Log hygiene** | Raw cookie / token values are never interpolated into log messages. Only key names and status are logged at `DEBUG` level. | `src/credentials.py`, `src/main.py` |
| T2 | **Network egress allowlist** | Every outbound HTTP URL is validated against `GLOBAL_ALLOWED_PATTERNS` before dispatch. Unapproved hosts raise `NetworkPolicyViolation` and log a `CRITICAL` event. | `src/network_guard.py` |
| T2 | **Per-client host scoping** | `WeReadClient` and `NotebookLMClient` each maintain their own strict allowlist in addition to the global one. | `src/weread_client.py`, `src/notebooklm_client.py` |
| T3 | **HTML stripping** | All book content passes through `bleach.clean(tags=[], strip=True)` to remove script/style/HTML injection. | `src/sanitise.py` |
| T3 | **Injection pattern blocklist** | Regex patterns detect and redact common prompt injection phrases (e.g., "ignore previous instructions", Llama/OpenAI special tokens). | `src/sanitise.py` |
| T3 | **CDATA fencing** | Untrusted content is wrapped in `<book_content>...</book_content>` structural delimiters to separate data from instructions. | `src/sanitise.py` |
| T3 | **Length capping** | Per-field character limits (200k for content, 512 for title, 256 for author) prevent payload abuse. | `src/sanitise.py` |
| T4 | **Pinned dependencies** | All packages in `requirements.txt` are pinned to minimum CVE-free versions. | `requirements.txt` |
| T4 | **pip-audit** | Dev dependency for automated CVE scanning of installed packages. | `requirements.txt` |
| T4 | **Bandit SAST** | 54 security checks enabled via `bandit.yaml` covering pickle, eval, subprocess, SSL, crypto, and more. | `bandit.yaml` |
| T5 | **TLS enforcement** | `network_guard.py` rejects any URL with scheme ≠ `https`. All `requests` calls use `verify=True`. | `src/network_guard.py`, `src/weread_client.py` |
| T6 | **Pickle elimination** | The original project used `pickle` for token persistence. This branch removes all pickle usage and replaces it with OS Keychain via `keyring`. Bandit rule B301 actively monitors for regressions. | `src/credentials.py`, `bandit.yaml` |

---

## 3. Credential Lifecycle

```
┌─────────────────────────────────────────────────┐
│              First-Time Setup                    │
│  python setup_credentials.py                     │
│  → getpass (no terminal echo)                    │
│  → keyring.set_password() → OS Keychain          │
└─────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────┐
│              Runtime                             │
│  credentials.get_weread_cookie()                 │
│  → keyring.get_password() → OS Keychain          │
│  → fallback: os.environ.get()                    │
│  → fallback: raise RuntimeError (never plaintext)│
└─────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────┐
│              Docker / CI                         │
│  Credentials passed as environment variables     │
│  docker run -e WEREAD_SESSION_COOKIE=...         │
│  → credentials.py falls through to env-var path  │
└─────────────────────────────────────────────────┘
```

---

## 4. Network Egress Policy

**Default-deny.** Only the following domains are permitted:

| Domain Pattern | Purpose |
|---|---|
| `*.qq.com` | WeRead API |
| `*.duokan.com` | WeRead CDN |
| `*.google.com` | Google services |
| `*.googleapis.com` | Google Drive API |
| `accounts.google.com` | OAuth2 |
| `oauth2.googleapis.com` | Token exchange |

Any request to a host not matching these patterns is **blocked** and logged as `CRITICAL`.

---

## 5. Container Security (Optional)

The included `Dockerfile` provides an optional sandboxed execution environment:

- **Non-root user** (`appuser:appgroup`, UID/GID 1001)
- **No credentials baked in** — all secrets passed at runtime via `-e` flags
- **Minimal base image** (`python:3.12-slim`)
- **No volume mounts** required for credentials (env-var path)

---

## 6. Operational Guidance

### Rotating Credentials

```bash
# WeRead cookie (when it expires)
python setup_credentials.py  # re-run setup

# Google OAuth2 (if refresh token is revoked)
python setup_credentials.py  # re-run Google section
```

### Running Security Audits

```bash
# Static analysis
bandit -c bandit.yaml -r src/

# Dependency CVE scan
pip-audit

# Manual review checklist
# - No new pickle/shelve imports
# - No new outbound domains without allowlist update
# - No credential values in log statements
# - No plaintext credential files
```

### Incident Response

If you suspect credential compromise:

1. **WeRead**: Log into weread.qq.com → Settings → sign out all sessions
2. **Google**: Revoke the refresh token at https://myaccount.google.com/permissions
3. **Local**: `keyring del weread-to-notebooklm <key_name>` for each stored secret
4. **Rotate**: Re-run `setup_credentials.py` with fresh credentials
