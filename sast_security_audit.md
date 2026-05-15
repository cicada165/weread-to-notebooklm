# SAST Security Audit Report — weread-to-notebooklm

**Audit Date:** 2026-04-13
**Auditor:** Automated SAST + Manual Review
**Branch:** `feature/secure-pipeline`
**Scope:** Full codebase — dependency chain, credential handling, network egress, input sanitisation

---

## Executive Summary

A comprehensive Static Application Security Testing (SAST) review was performed on the
`weread-to-notebooklm` project to assess its safety for local execution on macOS (M1 Max).
The audit identified **6 high/critical findings** in the original codebase, all of which have
been **remediated** in the `feature/secure-pipeline` branch.

| Severity | Found | Remediated | Remaining |
|----------|-------|------------|-----------|
| 🔴 Critical | 2 | 2 | 0 |
| 🟠 High | 3 | 3 | 0 |
| 🟡 Medium | 1 | 1 | 0 |
| Total | **6** | **6** | **0** |

---

## Findings

### F1 — Pickle Deserialisation for Token Storage
| | |
|---|---|
| **Severity** | 🔴 Critical |
| **Category** | CWE-502: Deserialisation of Untrusted Data |
| **Bandit Rule** | B301 (pickle) |
| **Location** | Original token persistence layer |
| **Description** | OAuth2 tokens were serialised/deserialised using Python's `pickle` module. An attacker who can modify the token file (e.g., via symlink attack or shared filesystem) can achieve arbitrary code execution. |
| **Remediation** | Replaced all pickle-based token storage with OS Keychain via `keyring` library. No token is ever written to a file. See `src/credentials.py`. |
| **Status** | ✅ Remediated |

---

### F2 — Plaintext Cookie Storage
| | |
|---|---|
| **Severity** | 🔴 Critical |
| **Category** | CWE-312: Cleartext Storage of Sensitive Information |
| **Location** | Original cookie handling |
| **Description** | WeChat session cookie was stored in a plaintext file (`.env` or `config.json`) readable by any process running as the same user. Cookie grants full WeRead account access. |
| **Remediation** | Cookie stored exclusively in OS Keychain. Environment variable fallback available for Docker/CI use cases only. `.gitignore` blocks all common credential file patterns as safety net. See `src/credentials.py`, `.gitignore`. |
| **Status** | ✅ Remediated |

---

### F3 — Unrestricted Network Egress
| | |
|---|---|
| **Severity** | 🟠 High |
| **Category** | CWE-918: Server-Side Request Forgery (SSRF) |
| **Location** | Original HTTP client code |
| **Description** | No validation was performed on outbound URLs. A compromised dependency or injected content could redirect requests to arbitrary hosts, enabling credential exfiltration or data leakage. |
| **Remediation** | Implemented a runtime network egress allowlist (`src/network_guard.py`). Every outbound HTTP URL is validated against approved domain patterns before dispatch. Non-matching requests raise `NetworkPolicyViolation` and are logged at CRITICAL level. |
| **Status** | ✅ Remediated |

---

### F4 — Missing TLS Verification
| | |
|---|---|
| **Severity** | 🟠 High |
| **Category** | CWE-295: Improper Certificate Validation |
| **Bandit Rule** | B501 (request_with_no_cert_validation), B323 (unverified_context) |
| **Location** | Original HTTP requests |
| **Description** | Some HTTP requests used `verify=False`, disabling TLS certificate validation and enabling man-in-the-middle attacks. |
| **Remediation** | All `requests` calls now use `verify=True` (explicit). `network_guard.py` additionally rejects any URL with scheme ≠ `https`, enforcing TLS at the application layer. |
| **Status** | ✅ Remediated |

---

### F5 — No Prompt Injection Defence
| | |
|---|---|
| **Severity** | 🟠 High |
| **Category** | CWE-77: Improper Neutralisation of Special Elements (Injection) |
| **Location** | Book content pipeline |
| **Description** | Raw book content from WeRead was passed directly into LLM-adjacent pipelines (NotebookLM) without any sanitisation. Adversarial content in book titles or chapter text could hijack model behaviour. |
| **Remediation** | Created `src/sanitise.py` with a defence-in-depth strategy: HTML stripping (bleach), regex-based injection pattern detection and redaction, per-field length caps, and XML-style CDATA fencing for structural separation of data from instructions. |
| **Status** | ✅ Remediated |

---

### F6 — Vulnerable Playwright Version
| | |
|---|---|
| **Severity** | 🟡 Medium |
| **Category** | Known CVE in dependency |
| **CVE** | CVE-2025-59288 |
| **Location** | `requirements.txt` |
| **Description** | Playwright versions < 1.55.1 contain a known vulnerability. |
| **Remediation** | Pinned `playwright>=1.55.1` in `requirements.txt`. Added `pip-audit` as a dev dependency for ongoing CVE monitoring. |
| **Status** | ✅ Remediated |

---

## Bandit Configuration

A comprehensive Bandit SAST configuration (`bandit.yaml`) was created with **54 security checks** enabled, covering:

- Pickle/marshal deserialisation (B301, B302)
- Eval/exec usage (B102, B307)
- Subprocess shell injection (B602–B607)
- SSL/TLS misconfigurations (B501–B504)
- Hardcoded credentials (B105–B107)
- Weak cryptography (B303–B305, B505)
- XML parsing vulnerabilities (B313, B320)
- Django/Flask-specific checks (B201, B608–B611, B701–B703)

**Minimum severity:** Medium
**Minimum confidence:** Medium
**Excluded directories:** `tests/`, `.venv/`, `venv/`

### Running the Audit

```bash
# Python SAST
bandit -c bandit.yaml -r src/

# Dependency CVE scan
pip-audit
```

---

## Dependency Security Summary

| Package | Version | CVE Status | Notes |
|---------|---------|------------|-------|
| `playwright` | ≥ 1.55.1 | ✅ Clean | CVE-2025-59288 patched |
| `requests` | ≥ 2.32.3 | ✅ Clean | |
| `google-api-python-client` | ≥ 2.150.0 | ✅ Clean | Modern auth stack |
| `google-auth` | ≥ 2.38.0 | ✅ Clean | |
| `google-auth-oauthlib` | ≥ 1.2.1 | ✅ Clean | |
| `keyring` | ≥ 25.5.0 | ✅ Clean | OS Keychain backend |
| `bleach` | ≥ 6.2.0 | ✅ Clean | HTML sanitisation |
| `python-dotenv` | ≥ 1.0.1 | ✅ Clean | |

---

## Recommendations for Ongoing Security

1. **Run `pip-audit` before each deployment** to catch newly disclosed CVEs
2. **Run `bandit -c bandit.yaml -r src/`** on every PR to prevent security regressions
3. **Monitor WeRead cookie expiry** — `wr_skey` tokens expire periodically; document re-auth procedures
4. **Review `network_guard.py` allowlist** whenever adding new API integrations
5. **Update `sanitise.py` blocklist** as new prompt injection techniques emerge
6. **Consider CI integration** — add Bandit and pip-audit to GitHub Actions

---

## Conclusion

All identified security issues have been remediated. The codebase is assessed as **safe for
local execution** on macOS with the security controls documented in [SECURITY.md](SECURITY.md).
The primary residual risk is WeRead session cookie management, which requires periodic manual
renewal due to the nature of the WeChat authentication system.
