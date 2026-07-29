#!/usr/bin/env bash
set -euo pipefail

ACTION="${1:-start}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DISPLAY_ID="${DISPLAY_ID:-:99}"
SCREEN_SPEC="${SCREEN_SPEC:-1280x800x24}"
STATE_DIR="${ASAP_GUI_STATE_DIR:-/tmp/asap_gui_terminal}"

pick_session_cmd() {
  if [[ -n "${DESKTOP_SESSION_CMD:-}" ]]; then
    printf '%s\n' "$DESKTOP_SESSION_CMD"
    return 0
  fi

  if command -v startlxde >/dev/null 2>&1; then
    printf '%s\n' 'startlxde'
    return 0
  fi

  if command -v lxsession >/dev/null 2>&1; then
    printf '%s\n' 'lxsession -s LXDE -e LXDE'
    return 0
  fi

  if command -v openbox >/dev/null 2>&1; then
    printf '%s\n' 'openbox --sm-disable'
    return 0
  fi

  if command -v fluxbox >/dev/null 2>&1; then
    printf '%s\n' 'fluxbox'
    return 0
  fi

  if command -v openbox-session >/dev/null 2>&1 && python3 -c 'import xdg' >/dev/null 2>&1; then
    printf '%s\n' 'openbox-session'
    return 0
  fi

  return 1
}

is_lxde_session() {
  local session_cmd="${1:-}"
  [[ "$session_cmd" == *startlxde* || "$session_cmd" == *"lxsession -s LXDE -e LXDE"* ]]
}

pick_panel_cmd() {
  local session_cmd="${1:-}"

  if [[ -n "${DESKTOP_PANEL_CMD:-}" ]]; then
    printf '%s\n' "$DESKTOP_PANEL_CMD"
    return 0
  fi

  if is_lxde_session "$session_cmd"; then
    return 1
  fi

  if command -v tint2 >/dev/null 2>&1; then
    printf '%s\n' 'tint2'
    return 0
  fi

  return 1
}

pick_autostart_cmd() {
  local session_cmd="${1:-}"

  if [[ -n "${DESKTOP_AUTOSTART_CMD:-}" ]]; then
    printf '%s\n' "$DESKTOP_AUTOSTART_CMD"
    return 0
  fi

  if is_lxde_session "$session_cmd" && command -v xterm >/dev/null 2>&1; then
    printf '%s\n' 'xterm -title ASAP-XTerm -fa Monospace -fs 11 -geometry 96x26+40+40'
    return 0
  fi

  if command -v pcmanfm >/dev/null 2>&1 && command -v xterm >/dev/null 2>&1; then
    printf '%s\n' 'pcmanfm --desktop & xterm -title ASAP-XTerm -fa Monospace -fs 11 -geometry 96x26+40+40'
    return 0
  fi

  if command -v xterm >/dev/null 2>&1; then
    printf '%s\n' 'xterm -title ASAP-XTerm -fa Monospace -fs 11 -geometry 96x26+40+40'
    return 0
  fi

  if command -v xclock >/dev/null 2>&1; then
    printf '%s\n' 'xclock -geometry 240x240+20+20'
    return 0
  fi

  return 1
}

pick_background_cmd() {
  local session_cmd="${1:-}"

  if [[ -n "${DESKTOP_BACKGROUND_CMD:-}" ]]; then
    printf '%s\n' "$DESKTOP_BACKGROUND_CMD"
    return 0
  fi

  if is_lxde_session "$session_cmd"; then
    return 1
  fi

  if command -v xsetroot >/dev/null 2>&1; then
    printf '%s\n' "xsetroot -solid '#20242b'"
    return 0
  fi

  return 1
}

pick_ready_title() {
  local autostart_cmd="$1"

  if [[ -n "${READY_TITLE:-}" ]]; then
    printf '%s\n' "$READY_TITLE"
    return 0
  fi

  case "$autostart_cmd" in
    *ASAP-XTerm*)
      printf '%s\n' 'ASAP-XTerm'
      ;;
    *xterm*)
      printf '%s\n' 'ASAP-XTerm'
      ;;
    *xclock*)
      printf '%s\n' 'xclock'
      ;;
    *)
      printf '%s\n' ''
      ;;
  esac
}

SESSION_CMD="$(pick_session_cmd || true)"
PANEL_CMD="$(pick_panel_cmd "$SESSION_CMD" || true)"
AUTOSTART_CMD="$(pick_autostart_cmd "$SESSION_CMD" || true)"
BACKGROUND_CMD="$(pick_background_cmd "$SESSION_CMD" || true)"

if [[ -z "$SESSION_CMD" ]]; then
  cat <<EOF >&2
No lightweight desktop session command was found.
Install one of: openbox, fluxbox
EOF
  exit 1
fi

if [[ -z "$AUTOSTART_CMD" ]]; then
  cat <<EOF >&2
No visible X11 app was found for desktop boot verification.
Install one of: xterm, x11-apps
EOF
  exit 1
fi

READY_TITLE="$(pick_ready_title "$AUTOSTART_CMD")"

export DISPLAY_ID
export SCREEN_SPEC
export ASAP_GUI_STATE_DIR="$STATE_DIR"
export DESKTOP_SESSION_CMD="$SESSION_CMD"
export DESKTOP_PANEL_CMD="$PANEL_CMD"
export DESKTOP_AUTOSTART_CMD="$AUTOSTART_CMD"
export DESKTOP_BACKGROUND_CMD="$BACKGROUND_CMD"
export APP_TITLE="$READY_TITLE"
export APP_CMD="\"$SCRIPT_DIR/desktop_session.sh\" \"$DISPLAY_ID\""
export FIT_WINDOW_TO_SCREEN=0
export WAIT_FOR_ANY_WINDOW=1

exec "$SCRIPT_DIR/start_display.sh" "$ACTION"
