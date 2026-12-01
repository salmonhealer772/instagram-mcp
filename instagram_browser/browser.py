"""Patchright browser session for instagram.com.

Owns a single persistent Chromium context whose profile (cookies, local
storage, sessionid) survives restarts. Instagram's login/2FA/challenge flow is
driven through the real web UI — no private API, no app-version gate.

The browser runs HEADED on Xvfb (DISPLAY=:99) so the operator can watch (and,
via the noVNC viewer on :6080, interact with) a login that needs a human to
enter a code.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any, Optional

from instagram_browser.logging_setup import get_logger

log = get_logger("instagram_browser.browser")

HOME_URL = "https://www.instagram.com/"
LOGIN_URL = "https://www.instagram.com/accounts/login/"

# A Mac-residential UA and viewport so the browser looks like a normal desktop
# session rather than a headless default. Patchright already strips the
# `--enable-automation` flag and mitigates `navigator.webdriver`.
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


class BrowserSession:
    """A lazily-started, persistent Patchright browser for instagram.com."""

    def __init__(
        self,
        profile_dir: str = "/data/profile",
        headless: bool = False,
        username: Optional[str] = None,
        password: Optional[str] = None,
    ) -> None:
        self.profile_dir = profile_dir
        self.headless = headless
        self.username = username
        self.password = password
        self._pw = None
        self._context = None
        self._page = None
        self._lock = asyncio.Lock()
        self._last_error: Optional[str] = None
        self._logged_in_cache: Optional[bool] = None

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Launch the persistent context. Idempotent (guarded by _lock)."""
        async with self._lock:
            if self._context is not None:
                return
            try:
                os.makedirs(self.profile_dir, exist_ok=True)
                from patchright.async_api import async_playwright

                log.info("Launching Patchright Chromium (profile=%s)", self.profile_dir)
                self._pw = await async_playwright().start()
                self._context = await self._pw.chromium.launch_persistent_context(
                    self.profile_dir,
                    headless=self.headless,
                    viewport={"width": 1280, "height": 800},
                    locale="en-US",
                    timezone_id="America/Los_Angeles",
                    user_agent=_USER_AGENT,
                    args=[
                        "--no-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-blink-features=AutomationControlled",
                    ],
                )
                if self._context.pages:
                    self._page = self._context.pages[0]
                else:
                    self._page = await self._context.new_page()
                self._page.set_default_timeout(30000)
                self._last_error = None
                log.info("Patchright Chromium started (pages=%d)", len(self._context.pages))
            except Exception as e:
                log.exception("Failed to launch Patchright Chromium")
                self._last_error = f"{type(e).__name__}: {e}"
                raise

    async def close(self) -> None:
        """Close the browser and free resources."""
        async with self._lock:
            try:
                if self._pw is not None:
                    await self._pw.stop()
            except Exception:
                log.exception("Error stopping Playwright")
            finally:
                self._pw = None
                self._context = None
                self._page = None

    async def _ensure_page(self) -> Any:
        if self._context is None:
            await self.start()
        assert self._page is not None
        return self._page

    # ------------------------------------------------------------------
    # navigation / status
    # ------------------------------------------------------------------

    async def navigate(self, url: str) -> dict[str, Any]:
        """Navigate to a URL and return title/final-url/screenshot path."""
        page = await self._ensure_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_load_state("load", timeout=15000)
        except Exception:
            # A slow page is not fatal; capture what we have.
            log.exception("Navigate to %s raised; capturing partial state", url)
        await asyncio.sleep(2)
        return await self._describe_page(page)

    async def _describe_page(self, page: Any) -> dict[str, Any]:
        try:
            title = await page.title()
        except Exception:
            title = ""
        try:
            final_url = page.url
        except Exception:
            final_url = ""
        screenshot_path = ""
        try:
            shot = os.path.join(self.profile_dir, f"shot-{int(time.time())}.png")
            await page.screenshot(path=shot, full_page=False)
            screenshot_path = shot
        except Exception:
            log.exception("Screenshot failed")
        return {"title": title, "url": final_url, "screenshot": screenshot_path}

    async def open_login_page(self) -> dict[str, Any]:
        """Open instagram.com and report what actually loaded (blocked or not)."""
        return await self.navigate(HOME_URL)

    async def get_login_status(self) -> dict[str, Any]:
        """Report whether the current browser session is authenticated."""
        page = await self._ensure_page()
        try:
            await page.goto(HOME_URL, wait_until="domcontentloaded", timeout=45000)
        except Exception:
            log.exception("get_login_status navigation raised")
        await asyncio.sleep(1)
        try:
            url = page.url
        except Exception:
            url = ""
        logged_in = bool(url) and ("/accounts/login" not in url and "/login" not in url)
        self._logged_in_cache = logged_in
        cookies = []
        try:
            cookies = await self._context.cookies(HOME_URL)
        except Exception:
            log.exception("Failed to read cookies")
        session_id = next(
            (c["value"] for c in cookies if c.get("name") == "sessionid"), None
        )
        username = self.username
        if session_id and not logged_in:
            # A sessionid cookie exists but the home URL redirected to login =>
            # the session is stale. Report the cookie exists but not validated.
            pass
        return {
            "logged_in": logged_in,
            "username": username,
            "has_sessionid": bool(session_id),
            "url": url,
        }

    # ------------------------------------------------------------------
    # login
    # ------------------------------------------------------------------

    async def login(self, username: Optional[str] = None, password: Optional[str] = None) -> dict[str, Any]:
        """Drive the instagram.com login form with credentials.

        Credentials come from the process env (IG_USERNAME/IG_PASSWORD) unless
        overridden by args. Returns 'logged_in', 'needs_code', or 'error'.
        """
        page = await self._ensure_page()
        u = username or self.username
        p = password or self.password
        if not u or not p:
            return {
                "status": "error",
                "message": "No credentials available (set IG_USERNAME/IG_PASSWORD or pass args).",
            }
        try:
            log.info("Navigating to login page")
            await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_load_state("load", timeout=15000)
            await asyncio.sleep(1)

            # Fill the username field.
            uname_sel = 'input[name="username"]'
            try:
                await page.wait_for_selector(uname_sel, timeout=20000)
            except Exception:
                log.exception("Username field never appeared")
                return {
                    "status": "error",
                    "message": "Username field not found — login page may be blocked or changed.",
                    "url": page.url,
                }
            await page.fill(uname_sel, u)
            await page.fill('input[name="password"]', p)
            log.info("Filled credentials for @%s", u)

            # Submit via Enter on the password field (robust across UI revs).
            await page.press('input[name="password"]', "Enter")
            await asyncio.sleep(5)

            return await self._resolve_post_submit(page)
        except Exception as e:
            log.exception("login failed for @%s", u)
            return {"status": "error", "message": f"{type(e).__name__}: {e}"}

    async def _resolve_post_submit(self, page: Any) -> dict[str, Any]:
        """After submitting credentials, figure out what state we landed in."""
        # 1) already home / feed => logged in
        url = page.url
        if "/accounts/login" not in url and "/challenge" not in url and "/onetap" not in url:
            await self._dismiss_post_login_dialogs(page)
            self._logged_in_cache = True
            return {"status": "logged_in", "username": self.username, "url": url}

        # 2) a code entry (2FA or challenge) appears
        if "/challenge" in url or await self._code_input_present(page):
            return {
                "status": "needs_code",
                "message": (
                    "Instagram is asking for a verification code (2FA or challenge). "
                    "Call instagram_submit_code with the code from the operator's "
                    "authenticator/SMS, or enter it in the noVNC viewer on :6080."
                ),
                "url": page.url,
            }

        # 3) otherwise — still on login or unknown; report honestly.
        return {
            "status": "error",
            "message": "Login did not complete. See screenshot/logs; the page may be showing an error.",
            "url": page.url,
        }

    async def _code_input_present(self, page: Any) -> bool:
        for sel in (
            'input[name="verificationCode"]',
            'input[aria-label*="code" i]',
            'input[aria-label*="Security code" i]',
            'input[autocomplete="one-time-code"]',
            'input[type="text"]',
        ):
            try:
                if await page.locator(sel).count() > 0:
                    return True
            except Exception:
                continue
        return False

    async def submit_code(self, code: str) -> dict[str, Any]:
        """Submit a 2FA/challenge verification code."""
        page = await self._ensure_page()
        try:
            filled = False
            for sel in (
                'input[name="verificationCode"]',
                'input[aria-label*="code" i]',
                'input[aria-label*="Security code" i]',
                'input[autocomplete="one-time-code"]',
            ):
                try:
                    loc = page.locator(sel)
                    if await loc.count() > 0:
                        await loc.first.fill(code)
                        filled = True
                        break
                except Exception:
                    continue
            if not filled:
                return {
                    "status": "error",
                    "message": "No verification-code input found on the current page.",
                    "url": page.url,
                }
            # Confirm: press Enter, else click a confirm/submit button.
            await page.keyboard.press("Enter")
            await asyncio.sleep(5)
            await self._dismiss_post_login_dialogs(page)
            status = await self.get_login_status()
            return {
                "status": "logged_in" if status["logged_in"] else "needs_code",
                "message": (
                    "Code submitted."
                    if status["logged_in"]
                    else "Code submitted but not yet logged in — another code may be required."
                ),
                "url": page.url,
                **status,
            }
        except Exception as e:
            log.exception("submit_code failed")
            return {"status": "error", "message": f"{type(e).__name__}: {e}"}

    async def _dismiss_post_login_dialogs(self, page: Any) -> None:
        """Dismiss 'Save Your Login Info' / 'Turn On Notifications' prompts."""
        for text in ("Not Now", "Save Info", "Not now"):
            try:
                loc = page.get_by_role("button", name=text)
                if await loc.count() > 0:
                    await loc.first.click(timeout=3000)
                    await asyncio.sleep(1)
                    return
            except Exception:
                continue

    # ------------------------------------------------------------------
    # reads
    # ------------------------------------------------------------------

    async def get_profile(self, username: str) -> dict[str, Any]:
        """Fetch a profile's public metadata from the og:description meta."""
        page = await self._ensure_page()
        try:
            await page.goto(
                f"https://www.instagram.com/{username}/",
                wait_until="domcontentloaded",
                timeout=45000,
            )
            await asyncio.sleep(1)
            try:
                desc = await page.locator('meta[property="og:description"]').get_attribute("content")
            except Exception:
                desc = None
            try:
                title = await page.locator('meta[property="og:title"]').get_attribute("content")
            except Exception:
                title = None
            return {
                "username": username,
                "title": title,
                "description": desc,
                "url": page.url,
            }
        except Exception as e:
            log.exception("get_profile failed for @%s", username)
            return {"status": "error", "message": f"{type(e).__name__}: {e}"}

    async def search(self, query: str) -> dict[str, Any]:
        """Search users via Instagram's typeahead endpoint (requires a session)."""
        page = await self._ensure_page()
        try:
            # Fetch inside the browser so the sessionid cookie is attached.
            results = await page.evaluate(
                """async (q) => {
                    const r = await fetch('/web/search/topsearch/?query=' + encodeURIComponent(q), {
                        headers: {'X-Requested-With': 'XMLHttpRequest'}
                    });
                    if (!r.ok) return {error: 'HTTP ' + r.status};
                    return await r.json();
                }""",
                query,
            )
            users = [
                {"username": u.get("user", {}).get("username"), "full_name": u.get("user", {}).get("full_name")}
                for u in results.get("users", [])
                if u.get("user", {}).get("username")
            ]
            return {"query": query, "results": users}
        except Exception as e:
            log.exception("search failed for %r", query)
            return {"status": "error", "message": f"{type(e).__name__}: {e}"}


    def browser_ready(self) -> bool:
        """True once the persistent context has launched (no navigation)."""
        return self._context is not None

    def cached_status(self) -> dict[str, Any]:
        """Lightweight status for probes — never touches the network/browser."""
        return {
            "ok": True,
            "browser": "up" if self.browser_ready() else "starting",
            "logged_in": self._logged_in_cache,
            "username": self.username,
        }


# Singleton, wired from env at import time by __main__.
_session: Optional[BrowserSession] = None


def get_session() -> BrowserSession:
    global _session
    if _session is None:
        _session = BrowserSession(
            profile_dir=os.environ.get("INSTAGRAM_PROFILE_DIR", "/data/profile"),
            headless=os.environ.get("HEADLESS", "false").lower() == "true",
            username=os.environ.get("IG_USERNAME"),
            password=os.environ.get("IG_PASSWORD"),
        )
    return _session
