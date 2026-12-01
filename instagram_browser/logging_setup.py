"""Central logging setup for the Instagram browser MCP server.

Sinks:
  * stdout                              (console -> `kubectl logs -c instagram-mcp`)
  * $INSTAGRAM_MCP_LOG_DIR/app.log      (INFO+ application flow)
  * $INSTAGRAM_MCP_LOG_DIR/errors.log   (ERROR+ only — the exceptions)
  * $INSTAGRAM_MCP_LOG_DIR/access.log   (HTTP request access)

The non-negotiable rule for this codebase: every `except` calls
`logger.exception(...)` (or an equivalent logged error). No silent `except:
pass` exists anywhere on a network/IO path.
"""

from __future__ import annotations

import logging
import os
import sys

LOG_DIR = os.environ.get("INSTAGRAM_MCP_LOG_DIR", "/var/log/instagram-mcp")

_configured = False


def setup_logging() -> None:
    """Configure the root logger + named sinks. Idempotent (safe to call twice)."""
    global _configured
    if _configured:
        return
    _configured = True

    try:
        os.makedirs(LOG_DIR, exist_ok=True)
    except OSError as e:
        logging.basicConfig(stream=sys.stderr, level=logging.INFO)
        logging.getLogger(__name__).exception("Could not create log dir %s", LOG_DIR)
        return

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setLevel(logging.INFO)
    stdout_handler.setFormatter(fmt)
    root.addHandler(stdout_handler)

    errors_handler = logging.FileHandler(os.path.join(LOG_DIR, "errors.log"))
    errors_handler.setLevel(logging.ERROR)
    errors_handler.setFormatter(fmt)
    root.addHandler(errors_handler)

    app_handler = logging.FileHandler(os.path.join(LOG_DIR, "app.log"))
    app_handler.setLevel(logging.INFO)
    app_handler.setFormatter(fmt)
    _app_logger = logging.getLogger("instagram_browser")
    _app_logger.setLevel(logging.INFO)
    _app_logger.addHandler(app_handler)

    access_handler = logging.FileHandler(os.path.join(LOG_DIR, "access.log"))
    access_handler.setLevel(logging.INFO)
    access_handler.setFormatter(fmt)
    _access_logger = logging.getLogger("instagram_browser.access")
    _access_logger.setLevel(logging.INFO)
    _access_logger.propagate = False
    _access_logger.addHandler(access_handler)


def get_logger(name: str) -> logging.Logger:
    """Return a logger. Safe to call before setup_logging() (it only fetches)."""
    return logging.getLogger(name)
