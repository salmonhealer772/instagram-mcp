#!/bin/bash
# Instagram browser MCP supervisor.
#
# Starts the display + window manager + noVNC stack the Patchright browser needs,
# then runs the MCP server in the foreground so it receives SIGTERM/SIGINT.
#
#   Xvfb :99          -> headless X display for Chromium (HEADLESS=false)
#   openbox           -> window manager (Chromium renders reliably with one)
#   x11vnc  :99->5900 -> export the display over VNC (loopback)
#   websockify 6080   -> noVNC web bridge to 5900 (operator login viewer)
#   python -m instagram_browser -> the streamable-HTTP MCP server (:8000 /mcp)
set -euo pipefail

: "${DISPLAY:=:99}"
export DISPLAY

display_number="${DISPLAY#:}"
display_number="${display_number%%.*}"

# Validate the display is a local form Xvfb can own.
case "$display_number" in
  *[!0-9]*|"")
    printf 'DISPLAY must be a local X display such as :99, got %q\n' "$DISPLAY" >&2
    exit 2
    ;;
esac

socket_path="/tmp/.X11-unix/X${display_number}"
lock_path="/tmp/.X${display_number}-lock"

# A prior SIGKILL leaves these names in the writable layer; Docker restart
# reuses that layer, so a stale socket must not count as a live display.
rm -f -- "$socket_path" "$lock_path" 2>/dev/null || true

cleanup() {
  trap - TERM INT HUP
  # Forward the shutdown to every child we own.
  for pid in "${server_pid:-}" "${websockify_pid:-}" "${x11vnc_pid:-}" "${openbox_pid:-}" "${xvfb_pid:-}"; do
    [ -n "$pid" ] && kill -TERM "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup TERM INT HUP

# 1) Xvfb
Xvfb "$DISPLAY" -screen 0 1920x1080x24 -ac -nolisten tcp >/tmp/xvfb.log 2>&1 &
xvfb_pid=$!

# Wait for the X socket to come up.
attempt=0
while [ "$attempt" -lt 100 ]; do
  [ -S "$socket_path" ] && break
  if ! kill -0 "$xvfb_pid" 2>/dev/null; then
    cat /tmp/xvfb.log >&2 || true
    echo "Xvfb died before the display was ready" >&2
    exit 1
  fi
  attempt=$((attempt + 1))
  sleep 0.1
done
if [ ! -S "$socket_path" ]; then
  cat /tmp/xvfb.log >&2 || true
  echo "Xvfb did not create $socket_path" >&2
  exit 1
fi

# 2) openbox (window manager)
openbox --sm-disable >/tmp/openbox.log 2>&1 &
openbox_pid=$!

# 3) x11vnc -> 5900 (loopback)
x11vnc -display "$DISPLAY" -forever -shared -rfbport 5900 -localhost \
  -nopw -quiet >/tmp/x11vnc.log 2>&1 &
x11vnc_pid=$!

# 4) websockify -> 6080 (noVNC web bridge to x11vnc)
websockify --web=/usr/share/novnc 0.0.0.0:6080 localhost:5900 \
  >/tmp/websockify.log 2>&1 &
websockify_pid=$!

echo "noVNC login viewer: http://<pod>:6080/vnc.html" >&2

# 5) the MCP server, in the foreground.
"$@" &
server_pid=$!

# Wait for the first child to exit; whichever dies first ends the container.
set +e
while :; do
  for pid in "$server_pid" "$xvfb_pid" "$websockify_pid" "$x11vnc_pid" "$openbox_pid"; do
    if ! kill -0 "$pid" 2>/dev/null; then
      # A dead child decides the container's fate.
      wait "$server_pid" 2>/dev/null
      status=$?
      cleanup
      exit "$status"
    fi
  done
  sleep 1
done
