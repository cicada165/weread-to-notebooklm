# ============================================================
# Docker security-hardened sandbox (optional — for paranoid mode)
# ============================================================
FROM python:3.12-slim

# Run as non-root user
RUN groupadd -g 1001 appgroup && \
    useradd -u 1001 -g appgroup -s /bin/bash -m appuser

WORKDIR /app

# Install dependencies before copying source (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    playwright install chromium --with-deps

# Copy source (no .env / credentials / secrets)
COPY src/ ./src/
COPY setup_credentials.py .

# Drop to non-root
USER appuser

# Credentials come from environment variables in Docker — never baked in
# Supply at runtime:  docker run -e WEREAD_SESSION_COOKIE=... -e GOOGLE_CLIENT_ID=... etc.
CMD ["python", "-m", "src.main"]
