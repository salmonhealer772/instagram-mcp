"""instagram_mcp_server — Instagram Control MCP Server.

A streamable-HTTP MCP server (endpoint /mcp, port 8000) that gives any
MCP-compatible AI agent full control over an Instagram account via instagrapi:
post photos/albums/reels, stories, DMs, comments, likes, search, highlights,
profile edits, and more (68+ tools).

Credentials are read only from the environment (IG_USERNAME / IG_PASSWORD) or
from tool arguments — never hardcoded. The instagrapi session file lives on a
persistent volume (INSTAGRAM_SESSION_PATH) so login survives pod restarts.
"""

__version__ = "1.0.0"
__author__ = "Aidan Cohen"
