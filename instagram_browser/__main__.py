"""Entry point: run the Instagram browser MCP server as streamable-HTTP.

Usage:
    python -m instagram_browser

Env:
    HOST                     bind host (default 0.0.0.0)
    PORT                     listen port (default 8000)
    IG_USERNAME              Instagram account (from k8s Secret)
    IG_PASSWORD              Instagram password (from k8s Secret)
    INSTAGRAM_PROFILE_DIR    persistent Chromium profile dir (default /data/profile)
    INSTAGRAM_MCP_LOG_DIR    log directory (default /var/log/instagram-mcp)
    HEADLESS                 "true" to hide the browser (default false, Xvfb :99)

The server starts listening immediately. The Patchright browser is launched
lazily on the first tool call, on the server's own event loop — this is
deliberate: Playwright objects are bound to the loop that created them, so a
browser launched on a background thread's loop would be unusable from the MCP
tools. A browser launch failure never prevents the MCP endpoint from serving;
it is logged and returned to the caller.
"""

from __future__ import annotations

import os

from instagram_browser.logging_setup import get_logger, setup_logging

setup_logging()
log = get_logger("instagram_browser.main")

from instagram_browser.server import app  # noqa: E402


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))

    import uvicorn

    log.info(
        "Starting Instagram browser MCP server on %s:%d (streamable-http, path /mcp)",
        host,
        port,
    )
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
