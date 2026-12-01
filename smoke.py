#!/usr/bin/env python3
"""Smoke test: drive the Instagram MCP over streamable HTTP (path /mcp).

Mirrors how a Letta/Hermes mod drives any fleet MCP server: initialize ->
notifications/initialized -> tools/list, over POST JSON-RPC with SSE responses.

Usage:
    python3 smoke.py http://127.0.0.1:8000/mcp
"""
import json
import sys
import urllib.request

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/mcp"


def rpc(method, params=None, sid=None):
    h = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if sid:
        h["Mcp-Session-Id"] = sid
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode()
    req = urllib.request.Request(URL, body, h)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read().decode()
        sid = r.headers.get("mcp-session-id") or sid
    # streamable HTTP returns SSE ("data: {...}") — unwrap the payload.
    payload = None
    for line in raw.splitlines():
        if line.startswith("data:") and line[5:].strip():
            payload = json.loads(line[5:].strip())
    return payload, sid


def main():
    m, sid = rpc(
        "initialize",
        {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "smoke", "version": "1"},
        },
    )
    if m is None or "result" not in m:
        print("FAIL: initialize returned no result:", m)
        sys.exit(1)
    print("=== initialize OK ===")
    print("serverInfo:", json.dumps(m["result"].get("serverInfo", {})))
    print("protocolVersion:", m["result"].get("protocolVersion"))
    print("instructions:", (m["result"].get("instructions") or "")[:120])

    rpc("notifications/initialized", sid=sid)
    m2, _ = rpc("tools/list", sid=sid)
    tools = m2["result"]["tools"]
    print("=== tools/list OK ===")
    print("tool count:", len(tools))
    print("tools:", ", ".join(sorted(t["name"] for t in tools)))
    if len(tools) == 0:
        print("FAIL: zero tools")
        sys.exit(1)
    print("=== smoke test PASSED ===")


if __name__ == "__main__":
    main()
