"""Entry point: run the Instagram MCP server as streamable-HTTP on port 8000.

Usage:
    python -m instagram_mcp_server

Env:
    HOST                     bind host (default 0.0.0.0)
    PORT                     listen port (default 8000)
    IG_USERNAME              Instagram account (from k8s Secret)
    IG_PASSWORD              Instagram password (from k8s Secret)
    INSTAGRAM_SESSION_PATH   where the instagrapi session is persisted
                             (default /data/instagram_session.json)
    INSTAGRAM_MCP_LOG_DIR    log directory (default /var/log/instagram-mcp)

The server always starts listening immediately. Instagram login (from env
credentials, if present) happens in a background thread so a login failure or a
pending challenge can never prevent the MCP endpoint from serving. Every login
failure is logged — never swallowed.
"""

from __future__ import annotations

import os
import threading

from instagram_mcp_server.logging_setup import get_logger, setup_logging

setup_logging()
log = get_logger("instagram_mcp.main")

# Imported after setup_logging so the first log lines are already routed.
from instagram_mcp_server.mcp_server import app, ig  # noqa: E402


def _env_login() -> None:
    """Attempt a login from IG_USERNAME/IG_PASSWORD in the background."""
    username = os.environ.get("IG_USERNAME", "").strip()
    password = os.environ.get("IG_PASSWORD", "")
    if not username or not password:
        log.info(
            "IG_USERNAME/IG_PASSWORD not set — server is running unauthenticated. "
            "Call instagram_login_with_sessionid or instagram_login_with_credentials "
            "to authenticate."
        )
        return
    log.info("Env credentials present for @%s — attempting login in background.", username)
    try:
        result = ig.login_with_credentials(username, password)
        log.info("Env login result: %s", result)
    except Exception:
        log.exception("Unexpected failure during env-based login")


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))

    t = threading.Thread(target=_env_login, name="env-login", daemon=True)
    t.start()

    import uvicorn

    log.info("Starting Instagram MCP server on %s:%d (streamable-http, path /mcp)", host, port)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
