# Instagram MCP — browser-session variant (Patchright, no private API).
#
# The instagrapi/private-API route is dead: Instagram rejects every app version
# it ships with a pre-credential "needs_upgrade" gate. A real browser does not
# hit that gate, so this image drives instagram.com through Patchright
# (stealth-Playwright) Chromium with a persistent profile.
#
# Base = stickerdaniel/linkedin-mcp-server:4.31.0, the fleet's proven
# Patchright runtime: it already carries Chromium (arm64) at /opt/patchright,
# Xvfb + openbox + x11vnc + websockify + noVNC for the :6080 login viewer, and
# a Python 3.13 venv with fastmcp 4.2.0 + patchright 1.64.4. We overlay only
# the Instagram browser-session MCP package and a supervisor entrypoint.
FROM stickerdaniel/linkedin-mcp-server:4.31.0

# Root only for the copy/chown below; drop back to the base's non-root user.
USER root

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    INSTAGRAM_MCP_LOG_DIR=/var/log/instagram-mcp \
    INSTAGRAM_PROFILE_DIR=/data/profile \
    PLAYWRIGHT_BROWSERS_PATH=/opt/patchright

WORKDIR /app

COPY instagram_browser ./instagram_browser
COPY scripts/entrypoint.sh /app/scripts/entrypoint.sh

# Writable log + profile dirs for the non-root runtime user (pwuser, uid 1000).
RUN mkdir -p /var/log/instagram-mcp /data \
    && chown -R pwuser:pwuser /var/log/instagram-mcp /data /app/instagram_browser \
    && chmod +x /app/scripts/entrypoint.sh

USER pwuser

EXPOSE 8000 6080

ENTRYPOINT ["/app/scripts/entrypoint.sh"]
CMD ["python", "-u", "-m", "instagram_browser"]
