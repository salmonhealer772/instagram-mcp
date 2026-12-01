"""Instagram browser-session MCP server.

A Patchright (stealth-Playwright) browser drives instagram.com directly, which
sidesteps the instagrapi/private-API "needs_upgrade" app-version gate. The
browser profile is persistent, so a successful login (including any 2FA /
challenge code the operator enters) survives pod restarts.

The runtime is the same proven stack the fleet's LinkedIn MCP uses: Patchright
Chromium on Xvfb :99, with a noVNC login viewer on :6080 for the operator.
"""

__version__ = "2.0.0"
