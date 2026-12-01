# Instagram MCP server — streamable-HTTP MCP endpoint on :8000 (path /mcp).
#
# Build (on the same arch as the target node — this fleet runs arm64 on lima-ubuntu):
#   docker build -t instagram-mcp:latest .
#
# The image is intentionally non-root (uid 65534); /var/log/instagram-mcp and
# /data are pre-created and owned by that uid so logging and the instagrapi
# session file work without a root runtime user.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY instagram_mcp_server ./instagram_mcp_server

# Writable dirs for the non-root runtime user (uid 65534 = nobody).
RUN mkdir -p /var/log/instagram-mcp /data \
    && chown -R 65534:65534 /var/log/instagram-mcp /data

EXPOSE 8000
USER 65534

CMD ["python", "-u", "-m", "instagram_mcp_server"]
