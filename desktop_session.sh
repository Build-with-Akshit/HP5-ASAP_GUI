#!/usr/bin/env bash
set -euo pipefail

DISPLAY_ID="${1:?usage: desktop_session.sh <display>}"
STATE_DIR="${ASAP_GUI_STATE_DIR:-/tmp/asap_gui_terminal}"
SESSION_CMD="${DESKTOP_SESSION_CMD:?DESKTOP_SESSION_CMD is required}"
PANEL_CMD="${DESKTOP_PANEL_CMD:-}"
AUTOSTART_CMD="${DESKTOP_AUTOSTART_CMD:-}"
BACKGROUND_CMD="${DESKTOP_BACKGROUND_CMD:-}"
DBUS_PID=""

export DISPLAY="$DISPLAY_ID"
mkdir -p "$STATE_DIR"

declare -a CHILD_PIDS=()

cleanup() {
  if [[ -n "$DBUS_PID" ]]; then
    kill "$DBUS_PID" 2>/dev/null || true
  fi
  for pid in "${CHILD_PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}

trap cleanup EXIT INT TERM

if command -v dbus-launch >/dev/null 2>&1; then
  eval "$(dbus-launch --sh-syntax)" >/dev/null 2>&1 || true
  DBUS_PID="${DBUS_SESSION_BUS_PID:-}"
fi

if [[ -n "$BACKGROUND_CMD" ]]; then
  bash -lc "$BACKGROUND_CMD" >"$STATE_DIR/desktop-background.log" 2>&1 || true
fi

bash -lc "$SESSION_CMD" >"$STATE_DIR/desktop-session.log" 2>&1 &
CHILD_PIDS+=("$!")

sleep 1

if [[ -n "$PANEL_CMD" ]]; then
  bash -lc "$PANEL_CMD" >"$STATE_DIR/desktop-panel.log" 2>&1 &
  CHILD_PIDS+=("$!")
fi

if [[ -n "$AUTOSTART_CMD" ]]; then
  bash -lc "$AUTOSTART_CMD" >"$STATE_DIR/desktop-autostart.log" 2>&1 &
  CHILD_PIDS+=("$!")
fi

wait "${CHILD_PIDS[0]}"
