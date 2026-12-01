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

The server starts listening immediately. The browser is launched in the
background and navigated to instagram.com so the login page is visible in the
noVNC viewer (:6080) as soon as the pod is up. A browser launch failure never
prevents the MCP endpoint from serving; it is logged.
"""

from __future__ import annotations

import asyncio
import os
import threading

from instagram_browser.logging_setup import get_logger, setup_logging

setup_logging()
log = get_logger("instagram_browser.main")

from instagram_browser.browser import get_session  # noqa: E402
from instagram_browser.server import app  # noqa: E402


def _background_browser() -> None:
    """Pre-launch the browser and open instagram.com in a daemon thread."""

    async def _run() -> None:
        session = get_session()
        try:
            await session.start()
            result = await session.open_login_page()
            log.info("Startup navigation result: %s", result)
        except Exception:
            log.exception("Startup browser launch failed (MCP still serves)")

    try:
        asyncio.run(_run())
    except Exception:
        log.exception("Background browser thread crashed")


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))

    t = threading.Thread(target=_background_browser, name="browser-launch", daemon=True)
    t.start()

    import uvicorn

    log.info("Starting Instagram browser MCP server on %s:%d (streamable-http, path /mcp)", host, port)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
