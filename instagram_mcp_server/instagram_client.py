"""Core Instagram client wrapper on top of instagrapi.

Handles authentication (username/password, sessionid cookie, 2FA, challenge),
session persistence, and exposes a clean API for mcp_server.py to consume.

Credentials NEVER live in code — they come from the environment
(IG_USERNAME / IG_PASSWORD) or from explicit tool arguments. The session file
lives on a persistent volume (INSTAGRAM_SESSION_PATH) so a login survives pod
restarts.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from instagrapi import Client
from instagrapi.exceptions import (
    BadPassword,
    ChallengeRequired,
    LoginRequired,
    MediaNotFound,
    RateLimitError,
    TwoFactorRequired,
    UserNotFound,
)

from instagram_mcp_server.logging_setup import get_logger

log = get_logger("instagram_mcp.client")


class InstagramClientWrapper:
    def __init__(self, session_path: str = "instagram_session.json"):
        self.cl = Client()
        self.cl.delay_range = [1, 3]  # human-like delays between requests
        self.session_path = session_path
        self.username: Optional[str] = None
        self.password: Optional[str] = None
        self.pending_2fa: bool = False
        self.pending_challenge: bool = False

    # ------------------------------------------------------------------
    # SESSION MANAGEMENT
    # ------------------------------------------------------------------

    def load_session(self) -> bool:
        """Attempt to load a saved session from disk."""
        if os.path.exists(self.session_path):
            try:
                log.info("Loading session from %s", self.session_path)
                self.cl.load_settings(self.session_path)
                return True
            except Exception:
                log.exception("Failed to load session from %s", self.session_path)
                try:
                    os.remove(self.session_path)
                except Exception:
                    log.exception("Failed to remove corrupt session file %s", self.session_path)
        return False

    def save_session(self) -> None:
        """Save the current session to disk."""
        try:
            self.cl.dump_settings(self.session_path)
            log.info("Session saved to %s", self.session_path)
        except Exception:
            log.exception("Failed to save session to %s", self.session_path)

    def is_logged_in(self) -> bool:
        """Probe Instagram to verify the current session is valid."""
        try:
            if self.cl.user_id:
                self.cl.get_timeline_feed()
                return True
        except Exception as e:
            log.warning("Login probe failed (%s): %s", type(e).__name__, e)
        return False

    def init_from_saved_session(self) -> Dict[str, Any]:
        """Try restoring an existing session on startup."""
        if self.load_session():
            if self.is_logged_in():
                self.username = self.cl.username
                return {"status": "success", "message": f"Auto-restored session for @{self.username}"}
        return {"status": "not_logged_in", "message": "No valid saved session found."}

    # ------------------------------------------------------------------
    # LOGIN METHODS
    # ------------------------------------------------------------------

    def login_with_credentials(
        self,
        username: str,
        password: str,
        verification_code: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Login using username + password, with optional 2FA code."""
        self.username = username
        self.password = password
        self.pending_2fa = False
        self.pending_challenge = False

        def challenge_code_handler(uname: str, choice: Any) -> None:
            log.warning("Challenge triggered for %s via %s", uname, choice)
            self.pending_challenge = True
            raise ChallengeRequired("Challenge code required.")

        self.cl.challenge_code_handler = challenge_code_handler

        try:
            log.info("Logging in as @%s...", username)
            if verification_code:
                self.cl.login(username, password, verification_code=verification_code)
            else:
                self.cl.login(username, password)

            self.save_session()
            return {"status": "success", "message": f"Logged in as @{username}"}

        except TwoFactorRequired:
            self.pending_2fa = True
            log.info("2FA required for @%s", username)
            return {
                "status": "needs_2fa",
                "message": "2FA required. Call instagram_complete_2fa with the code from your authenticator app.",
            }
        except ChallengeRequired:
            self.pending_challenge = True
            log.info("Security challenge triggered for @%s", username)
            return {
                "status": "needs_challenge",
                "message": "Security challenge triggered. Call instagram_complete_challenge with the code sent to your email/SMS.",
            }
        except BadPassword as e:
            log.error("Incorrect password for @%s", username)
            return {"status": "error", "message": f"Incorrect password: {e}"}
        except Exception:
            log.exception("Login error for @%s", username)
            return {"status": "error", "message": "Login failed; see server logs for details."}

    def login_with_sessionid(self, username: str, session_id: str) -> Dict[str, Any]:
        """Login using a browser sessionid cookie — most stable method."""
        self.username = username
        self.pending_2fa = False
        self.pending_challenge = False

        try:
            log.info("Logging in via session ID for @%s...", username)
            self.cl.login_by_sessionid(session_id)

            if self.is_logged_in():
                self.username = self.cl.username
                self.save_session()
                return {"status": "success", "message": f"Authenticated as @{self.username} via session ID."}
            return {
                "status": "error",
                "message": "Session ID login verification failed. The session may be expired.",
            }
        except Exception as e:
            log.exception("Session ID login error for @%s", username)
            return {"status": "error", "message": str(e)}

    def complete_2fa(self, code: str) -> Dict[str, Any]:
        """Complete a pending 2FA login."""
        if not self.username or not self.password:
            return {"status": "error", "message": "No pending login. Call login_with_credentials first."}
        return self.login_with_credentials(self.username, self.password, verification_code=code)

    def complete_challenge(self, code: str) -> Dict[str, Any]:
        """Complete a pending security challenge."""
        if not self.username or not self.password:
            return {"status": "error", "message": "No pending login. Call login_with_credentials first."}
        return self.login_with_credentials(self.username, self.password, verification_code=code)

    def logout(self) -> Dict[str, Any]:
        """Log out and remove the saved session."""
        try:
            self.cl.logout()
            if os.path.exists(self.session_path):
                os.remove(self.session_path)
            self.username = None
            self.password = None
            return {"status": "success", "message": "Logged out and session cleared."}
        except Exception as e:
            log.exception("Logout error")
            return {"status": "error", "message": str(e)}

    def get_login_status(self) -> Dict[str, Any]:
        logged = self.is_logged_in()
        return {
            "logged_in": logged,
            "username": (self.cl.username if logged else None),
            "user_id": (str(self.cl.user_id) if logged else None),
        }
