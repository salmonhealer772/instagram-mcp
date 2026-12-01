# Instagram MCP — browser-session variant

A streamable-HTTP MCP server that gives any MCP-compatible AI agent control of
an Instagram account by driving **instagram.com in a real browser** (Patchright,
a stealth fork of Playwright) — no private API, no `instagrapi`.

## Why a browser

The private-API route is dead. Instagram rejects every app version `instagrapi`
ships with a **pre-credential `needs_upgrade` gate** (instagrapi issue #2881):
even a correct password fails before it is ever checked. A real browser does not
hit that gate. Patchright additionally strips the `--enable-automation` flag and
mitigates `navigator.webdriver`, which vanilla Playwright leaves exposed and
Instagram's fingerprinting detects.

## What it provides

- **MCP tools** (streamable-HTTP, `:8000/mcp`):
  - `instagram_login` — sign in with `IG_USERNAME`/`IG_PASSWORD`; returns
    `logged_in`, `needs_code` (2FA/challenge), or `error`.
  - `instagram_submit_code` — submit the 2FA/challenge verification code.
  - `instagram_get_login_status` — live check of the browser session.
  - `instagram_open_page` — navigate + screenshot (proof the site loads).
  - `instagram_get_profile` — public profile metadata (follower/following/posts).
  - `instagram_search_users` — user search via the typeahead endpoint.
- **Persistent browser profile** — cookies, local storage and `sessionid` live
  on a PVC (`instagram-mcp-data`, mounted at `/data/profile`), so a login
  survives pod restarts.
- **noVNC login viewer** — `:6080` (NodePort `31080`) shows the browser so the
  operator can log in or enter a 2FA/challenge code by hand.
- **Full logging** — `app.log`, `errors.log`, `access.log` in
  `/var/log/instagram-mcp`, tailed by a sidecar (`kubectl logs -c logs`). Every
  `except` logs; no silent `except: pass` on any network/IO path.

## Architecture

```
        ┌─────────────────────────────────────────────┐
        │  pod: instagram-mcp                         │
        │                                             │
        │  Xvfb :99 ── openbox ── Chromium (Patchright)│
        │     │            └─ profile -> /data (PVC)   │
        │     └─ x11vnc :5900 ── websockify :6080     │
        │                          (noVNC viewer)      │
        │                                             │
        │  python -m instagram_browser  (:8000 /mcp)   │
        │  + logs sidecar (alpine, tails *.log)        │
        └─────────────────────────────────────────────┘
```

## Build & deploy

Build on the same arch as the target node (this fleet is **arm64** on
lima-ubuntu), import into k3s containerd, then apply:

```sh
docker build -t instagram-mcp:latest .
# import into containerd (k3s uses imagePullPolicy: Never)
docker save instagram-mcp:latest | \
  sudo k3s ctr images import -   # or: ctr -n k8s.io images import -

kubectl apply -f deploy.yaml
```

Create the credentials Secret first (never committed):

```sh
kubectl create secret generic instagram-mcp-secret \
  --from-literal=IG_USERNAME=<handle> \
  --from-literal=IG_PASSWORD=<password>
```

## Verify

```sh
kubectl get pods,svc
kubectl logs deploy/instagram-mcp -c logs
curl -s http://localhost:8000/healthz           # after port-forward
```

A live MCP initialize handshake:

```sh
curl -s http://<svc>:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
```

## Logging in / 2FA

1. `instagram_login` (or the pod's startup navigation) opens the Instagram
   login page. If Instagram asks for a code, the tool returns `needs_code`.
2. Get the code from the operator's authenticator/SMS.
3. `instagram_submit_code "<code>"` — or open `http://<node>:31080/vnc.html`
   and enter it by hand in the browser.

## Persistence

The Chromium profile (including the `sessionid` cookie) is stored under
`/data/profile` on the `instagram-mcp-data` PVC. Restart the pod and the session
is restored automatically — no re-login.

## Notes / limitations

- Instagram's DOM selectors change frequently; the login/2FA selectors here are
  the current web flow and may need patching as the UI changes.
- Browser automation of a personal account is against Instagram's ToS; use a
  scratch account and conservative pacing.

## Runtime base

`FROM stickerdaniel/linkedin-mcp-server:4.31.0` — the fleet's proven Patchright
runtime (Chromium arm64, Xvfb + openbox + x11vnc + websockify + noVNC, Python
3.13 venv with `fastmcp 4.2.0` and `patchright 1.64.4`). Only the Instagram MCP
package and supervisor entrypoint are overlaid.
