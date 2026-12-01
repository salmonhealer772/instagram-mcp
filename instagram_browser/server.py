"""FastMCP server: Instagram browser-session tools over streamable-HTTP.

Tools drive instagram.com through a persistent Patchright browser. The login
path uses IG_USERNAME/IG_PASSWORD from the k8s Secret and handles the 2FA /
challenge verification-code step the operator supplies.
"""

from __future__ import annotations

import os
from typing import Any, Optional

from fastmcp import FastMCP

from instagram_browser.browser import get_session
from instagram_browser.logging_setup import get_logger

log = get_logger("instagram_browser.server")
access = get_logger("instagram_browser.access")

mcp = FastMCP(
    "Instagram Control (browser)",
    instructions=(
        "Instagram account control via a real browser session (no private API). "
        "Call instagram_login to sign in; if it returns needs_code, get the "
        "verification code from the operator and call instagram_submit_code. "
        "The operator can also log in / enter codes through the noVNC viewer on :6080."
    ),
)

_session = get_session()


@mcp.tool()
async def instagram_login(username: Optional[str] = None, password: Optional[str] = None) -> str:
    """Sign in to instagram.com with a real browser.

    Uses IG_USERNAME/IG_PASSWORD from the environment unless args are passed.
    Returns 'logged_in' on success, 'needs_code' when Instagram asks for a 2FA
    or challenge code (then call instagram_submit_code), or 'error'.
    """
    try:
        result = await _session.login(username, password)
        log.info("instagram_login -> %s", result.get("status"))
        return str(result)
    except Exception as e:
        log.exception("instagram_login raised")
        return f'{{"status": "error", "message": "{type(e).__name__}: {e}"}}'


@mcp.tool()
async def instagram_submit_code(code: str) -> str:
    """Submit the 2FA / challenge verification code Instagram requested."""
    try:
        result = await _session.submit_code(code)
        log.info("instagram_submit_code -> %s", result.get("status"))
        return str(result)
    except Exception as e:
        log.exception("instagram_submit_code raised")
        return f'{{"status": "error", "message": "{type(e).__name__}: {e}"}}'


@mcp.tool()
async def instagram_get_login_status() -> str:
    """Report whether the browser session is authenticated with Instagram."""
    try:
        result = await _session.get_login_status()
        return str(result)
    except Exception as e:
        log.exception("instagram_get_login_status raised")
        return f'{{"status": "error", "message": "{type(e).__name__}: {e}"}}'


@mcp.tool()
async def instagram_open_page(url: str = "https://www.instagram.com/") -> str:
    """Navigate the browser to a URL and report what actually loaded.

    Returns the page title, final URL, and a screenshot path. Use the default
    (instagram.com) to prove the login page / site loads and is not blocked.
    """
    try:
        result = await _session.navigate(url)
        return str(result)
    except Exception as e:
        log.exception("instagram_open_page raised")
        return f'{{"status": "error", "message": "{type(e).__name__}: {e}"}}'


@mcp.tool()
async def instagram_get_profile(username: str) -> str:
    """Fetch a profile's public metadata (name, follower/following/post counts)."""
    try:
        result = await _session.get_profile(username)
        return str(result)
    except Exception as e:
        log.exception("instagram_get_profile raised")
        return f'{{"status": "error", "message": "{type(e).__name__}: {e}"}}'


@mcp.tool()
async def instagram_search_users(query: str) -> str:
    """Search Instagram for users by name or handle (requires a login)."""
    try:
        result = await _session.search(query)
        return str(result)
    except Exception as e:
        log.exception("instagram_search_users raised")
        return f'{{"status": "error", "message": "{type(e).__name__}: {e}"}}'


# ---------------------------------------------------------------------------
# HTTP health endpoint (probes + a quick "is it logged in" check)
# ---------------------------------------------------------------------------

from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(_: Request) -> JSONResponse:
    # Lightweight: reports browser up/down + last known login state without
    # navigating, so probes stay fast. Use instagram_get_login_status for a
    # live check.
    return JSONResponse(_session.cached_status())


class _AccessLogMiddleware:
    """Pure-ASGI access logger (streaming-safe; logs every HTTP request)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        method = scope.get("method", "?")
        path = scope.get("path", "?")
        access.info("--> %s %s", method, path)
        status = {"code": 0}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            access.exception("request failed: %s %s", method, path)
            raise
        access.info("<-- %s %s %s", method, path, status["code"])


def build_app():
    """Build the Starlette app: streamable-HTTP MCP + access-log middleware."""
    _app = mcp.http_app(
        path="/mcp",
        transport="streamable-http",
        stateless_http=True,
    )
    _app.add_middleware(_AccessLogMiddleware)
    return _app


app = build_app()
