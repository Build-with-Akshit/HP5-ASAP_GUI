#!/usr/bin/env bash
set -euo pipefail

ACTION="${1:-start}"
DISPLAY_ID="${DISPLAY_ID:-:99}"
SCREEN_SPEC="${SCREEN_SPEC:-1024x768x24}"
STATE_DIR="${ASAP_GUI_STATE_DIR:-/tmp/asap_gui_terminal}"
APP_CMD="${APP_CMD:-xclock}"
APP_TITLE="${APP_TITLE:-xclock}"
FIT_WINDOW_TO_SCREEN="${FIT_WINDOW_TO_SCREEN:-1}"
WAIT_FOR_ANY_WINDOW="${WAIT_FOR_ANY_WINDOW:-0}"

XVFB_PID_FILE="$STATE_DIR/xvfb.pid"
APP_PID_FILE="$STATE_DIR/app.pid"
XVFB_LOG="$STATE_DIR/xvfb.log"
APP_LOG="$STATE_DIR/app.log"
DISPLAY_NUM="${DISPLAY_ID#:}"
DISPLAY_LOCK="/tmp/.X${DISPLAY_NUM}-lock"

screen_width() {
  printf '%s\n' "${SCREEN_SPEC%%x*}"
}

screen_height() {
  local remainder="${SCREEN_SPEC#*x}"
  printf '%s\n' "${remainder%%x*}"
}

usage() {
  cat <<EOF
Usage: $(basename "$0") [start|stop|status]

Environment overrides:
  DISPLAY_ID=:99
  SCREEN_SPEC=1024x768x24
  APP_CMD=xclock
  APP_TITLE=xclock
  FIT_WINDOW_TO_SCREEN=1
  WAIT_FOR_ANY_WINDOW=0
  ASAP_GUI_STATE_DIR=/tmp/asap_gui_terminal
EOF
}

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1" >&2
    exit 1
  fi
}

read_pid() {
  local file="$1"
  if [[ -f "$file" ]]; then
    cat "$file"
  fi
}

is_alive() {
  local pid="${1:-}"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

kill_from_pid_file() {
  local file="$1"
  local pid

  pid="$(read_pid "$file" || true)"
  if is_alive "$pid"; then
    kill "$pid" 2>/dev/null || true
    for _ in {1..20}; do
      if ! is_alive "$pid"; then
        break
      fi
      sleep 0.1
    done
    if is_alive "$pid"; then
      kill -9 "$pid" 2>/dev/null || true
    fi
  fi

  rm -f "$file"
}

cleanup_stale_state() {
  mkdir -p "$STATE_DIR"
  kill_from_pid_file "$APP_PID_FILE"
  kill_from_pid_file "$XVFB_PID_FILE"
  if command -v pkill >/dev/null 2>&1; then
    pkill -f "Xvfb $DISPLAY_ID" 2>/dev/null || true
  fi
  rm -f "$XVFB_LOG" "$APP_LOG" 2>/dev/null || true
  rm -f "$DISPLAY_LOCK" 2>/dev/null || true
}

wait_for_display() {
  local xvfb_pid="$1"

  for _ in {1..40}; do
    if ! is_alive "$xvfb_pid"; then
      echo "Xvfb exited before the display became ready." >&2
      return 1
    fi
    if DISPLAY="$DISPLAY_ID" xdotool getmouselocation >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.25
  done

  echo "Timed out waiting for display $DISPLAY_ID." >&2
  return 1
}

wait_for_window() {
  local xvfb_pid="$1"
  local app_pid="$2"
  local window_id=""

  for _ in {1..40}; do
    if ! is_alive "$xvfb_pid"; then
      echo "Xvfb exited before the test app window appeared." >&2
      return 1
    fi
    if ! is_alive "$app_pid"; then
      echo "The test app exited before its window appeared." >&2
      return 1
    fi

    if [[ "$WAIT_FOR_ANY_WINDOW" == "1" ]]; then
      window_id="$(DISPLAY="$DISPLAY_ID" xdotool search --onlyvisible --class '.' 2>/dev/null | head -n 1 || true)"
      if [[ -z "$window_id" ]]; then
        window_id="$(DISPLAY="$DISPLAY_ID" xdotool search --onlyvisible --name '.' 2>/dev/null | head -n 1 || true)"
      fi
    else
      window_id="$(DISPLAY="$DISPLAY_ID" xdotool search --onlyvisible --name "$APP_TITLE" 2>/dev/null | head -n 1 || true)"
    fi
    if [[ -n "$window_id" ]]; then
      printf '%s\n' "$window_id"
      return 0
    fi
    sleep 0.25
  done

  if [[ "$WAIT_FOR_ANY_WINDOW" == "1" ]]; then
    echo "Timed out waiting for any visible X11 window." >&2
  else
    echo "Timed out waiting for a window matching title '$APP_TITLE'." >&2
  fi
  return 1
}

fit_window_to_screen() {
  local window_id="$1"
  local width
  local height

  width="$(screen_width)"
  height="$(screen_height)"

  DISPLAY="$DISPLAY_ID" xdotool \
    windowsize --sync "$window_id" "$width" "$height" \
    windowmove "$window_id" 0 0 \
    windowraise "$window_id" >/dev/null 2>&1 || true
}

start() {
  local xvfb_pid=""
  local app_pid=""
  local window_id=""

  require_cmd Xvfb
  require_cmd xdotool
  require_cmd bash

  cleanup_stale_state

  nohup Xvfb "$DISPLAY_ID" -screen 0 "$SCREEN_SPEC" +extension RANDR -nolisten tcp -ac >"$XVFB_LOG" 2>&1 &
  xvfb_pid="$!"
  printf '%s\n' "$xvfb_pid" >"$XVFB_PID_FILE"

  wait_for_display "$xvfb_pid"

  nohup bash -lc "export DISPLAY=${DISPLAY_ID@Q}; exec ${APP_CMD}" >"$APP_LOG" 2>&1 &
  app_pid="$!"
  printf '%s\n' "$app_pid" >"$APP_PID_FILE"

  window_id="$(wait_for_window "$xvfb_pid" "$app_pid")"
  if [[ "$FIT_WINDOW_TO_SCREEN" != "0" ]]; then
    fit_window_to_screen "$window_id"
  fi

  cat <<EOF
DISPLAY=$DISPLAY_ID
SCREEN=$SCREEN_SPEC
APP_CMD=$APP_CMD
APP_TITLE=$APP_TITLE
WINDOW_ID=$window_id
XVFB_PID=$xvfb_pid
APP_PID=$app_pid
STATE_DIR=$STATE_DIR
EOF
}

stop() {
  cleanup_stale_state
  echo "Stopped Xvfb display $DISPLAY_ID and the tracked app."
}

status() {
  local xvfb_pid
  local app_pid
  local window_id=""

  xvfb_pid="$(read_pid "$XVFB_PID_FILE" || true)"
  app_pid="$(read_pid "$APP_PID_FILE" || true)"

  if ! is_alive "$xvfb_pid"; then
    echo "Xvfb is not running for display $DISPLAY_ID." >&2
    return 1
  fi

  if ! is_alive "$app_pid"; then
    echo "Tracked app is not running." >&2
    return 1
  fi

  if [[ "$WAIT_FOR_ANY_WINDOW" == "1" ]]; then
    window_id="$(DISPLAY="$DISPLAY_ID" xdotool search --onlyvisible --class '.' 2>/dev/null | head -n 1 || true)"
    if [[ -z "$window_id" ]]; then
      window_id="$(DISPLAY="$DISPLAY_ID" xdotool search --onlyvisible --name '.' 2>/dev/null | head -n 1 || true)"
    fi
  else
    window_id="$(DISPLAY="$DISPLAY_ID" xdotool search --onlyvisible --name "$APP_TITLE" 2>/dev/null | head -n 1 || true)"
  fi

  cat <<EOF
DISPLAY=$DISPLAY_ID
SCREEN=$SCREEN_SPEC
APP_TITLE=$APP_TITLE
XVFB_PID=$xvfb_pid
APP_PID=$app_pid
WINDOW_ID=${window_id:-missing}
EOF
}

case "$ACTION" in
  start)
    start
    ;;
  stop)
    stop
    ;;
  status)
    status
    ;;
  -h|--help|help)
    usage
    ;;
  *)
    echo "Unknown action: $ACTION" >&2
    usage >&2
    exit 1
    ;;
esac
