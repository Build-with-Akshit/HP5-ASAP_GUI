#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ctypes
import queue
import shlex
import subprocess
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from typing import Optional, Tuple


user32 = ctypes.windll.user32

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOPMOST = -1
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
VK_F7 = 0x76
VK_F8 = 0x77
VK_F11 = 0x7A
VK_F12 = 0x7B
CREATE_NO_WINDOW = 0x08000000
KEYEVENT_QUEUE_SIZE = 256
HOTKEY_PAIRS = (
    ("Alt+Shift+F8", "Alt+Shift+F12", MOD_ALT | MOD_SHIFT, VK_F8, MOD_ALT | MOD_SHIFT, VK_F12),
    ("Ctrl+Alt+F8", "Ctrl+Alt+F12", MOD_CONTROL | MOD_ALT, VK_F8, MOD_CONTROL | MOD_ALT, VK_F12),
    ("Ctrl+Alt+F7", "Ctrl+Alt+F11", MOD_CONTROL | MOD_ALT, VK_F7, MOD_CONTROL | MOD_ALT, VK_F11),
)


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint),
        ("pt", POINT),
        ("lPrivate", ctypes.c_uint),
    ]


SPECIAL_KEYS = {
    "Return": "Return",
    "BackSpace": "BackSpace",
    "Tab": "Tab",
    "Escape": "Escape",
    "Delete": "Delete",
    "Insert": "Insert",
    "Home": "Home",
    "End": "End",
    "Prior": "Page_Up",
    "Next": "Page_Down",
    "Left": "Left",
    "Right": "Right",
    "Up": "Up",
    "Down": "Down",
    "space": "space",
    "Shift_L": "Shift_L",
    "Shift_R": "Shift_R",
    "Control_L": "Control_L",
    "Control_R": "Control_R",
    "Alt_L": "Alt_L",
    "Alt_R": "Alt_R",
    "Meta_L": "Super_L",
    "Meta_R": "Super_R",
    "Win_L": "Super_L",
    "Win_R": "Super_R",
    "Caps_Lock": "Caps_Lock",
    "Num_Lock": "Num_Lock",
    "Scroll_Lock": "Scroll_Lock",
    "Print": "Print",
    "Pause": "Pause",
    "Menu": "Menu",
}


@dataclass
class BridgeEvent:
    kind: str
    payload: Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Transparent Windows overlay that forwards input into a WSL X11 app."
    )
    parser.add_argument("--display", default=":99", help="WSL X11 display identifier.")
    parser.add_argument("--title", default="xclock", help="Visible X11 window title to target.")
    parser.add_argument(
        "--target-mode",
        choices=("window", "desktop"),
        default="window",
        help="`window` routes input to a titled X11 window. `desktop` routes mouse to the root display and keyboard to the focused X11 window.",
    )
    parser.add_argument("--screen", default="1024x768", help="Virtual Xvfb size as WIDTHxHEIGHT.")
    parser.add_argument(
        "--terminal-title-substring",
        default="",
        help="Optional host window title substring used to select the render window.",
    )
    parser.add_argument(
        "--host-window-mode",
        choices=("windows-terminal", "generic"),
        default="windows-terminal",
        help="Window matching mode. Use `generic` for kitty or other non-Windows-Terminal hosts.",
    )
    parser.add_argument(
        "--distro",
        default="",
        help="WSL distro name that owns the Xvfb session, for example 'Ubuntu'.",
    )
    return parser.parse_args()


def parse_screen(spec: str) -> Tuple[int, int]:
    try:
        width_text, height_text = spec.lower().split("x", 1)
        width = int(width_text)
        height = int(height_text)
    except ValueError as exc:
        raise SystemExit(f"Invalid --screen value '{spec}'. Use WIDTHxHEIGHT.") from exc

    if width <= 0 or height <= 0:
        raise SystemExit("Screen dimensions must be positive.")
    return width, height


def get_class_name(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, len(buffer))
    return buffer.value


def get_window_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def is_terminal_window(
    hwnd: int, title_filter: str = "", host_window_mode: str = "windows-terminal"
) -> bool:
    if not hwnd or not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd):
        return False

    if host_window_mode == "windows-terminal":
        class_name = get_class_name(hwnd)
        if class_name != "CASCADIA_HOSTING_WINDOW_CLASS":
            return False

    if title_filter and title_filter.lower() not in get_window_text(hwnd).lower():
        return False

    return True


def enum_terminal_windows(
    title_filter: str = "", host_window_mode: str = "windows-terminal"
) -> list[int]:
    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd, _lparam):
        if is_terminal_window(hwnd, title_filter, host_window_mode):
            found.append(hwnd)
        return True

    user32.EnumWindows(callback, 0)
    return found


def resolve_terminal_hwnd(
    title_filter: str = "", host_window_mode: str = "windows-terminal"
) -> Optional[int]:
    hwnd = user32.GetForegroundWindow()
    if is_terminal_window(hwnd, title_filter, host_window_mode):
        return hwnd

    terminals = enum_terminal_windows(title_filter, host_window_mode)
    return terminals[0] if terminals else None


def get_client_rect_screen(hwnd: int) -> Optional[Tuple[int, int, int, int]]:
    if not hwnd or not user32.IsWindow(hwnd):
        return None

    rect = RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None

    top_left = POINT(rect.left, rect.top)
    bottom_right = POINT(rect.right, rect.bottom)
    if not user32.ClientToScreen(hwnd, ctypes.byref(top_left)):
        return None
    if not user32.ClientToScreen(hwnd, ctypes.byref(bottom_right)):
        return None

    width = bottom_right.x - top_left.x
    height = bottom_right.y - top_left.y
    if width <= 0 or height <= 0:
        return None
    return top_left.x, top_left.y, width, height


def set_overlay_clickthrough(hwnd: int, enabled: bool) -> None:
    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    ex_style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
    if enabled:
        ex_style |= WS_EX_TRANSPARENT
    else:
        ex_style &= ~WS_EX_TRANSPARENT

    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style)
    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


class WslBridge:
    def __init__(self, display: str, title: str, target_mode: str, distro: str = ""):
        self.display = display
        self.title = title
        self.target_mode = target_mode
        self.distro = distro.strip()
        self._queue: queue.Queue[BridgeEvent] = queue.Queue(maxsize=KEYEVENT_QUEUE_SIZE)
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._window_id: Optional[str] = None
        self._window_id_checked_at = 0.0
        self._thread.start()

    def enqueue(self, event: BridgeEvent) -> None:
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            if event.kind != "move":
                try:
                    self._queue.put(event, timeout=0.1)
                except queue.Full:
                    pass

    def _resolve_window_id(self, force: bool = False) -> Optional[str]:
        now = time.monotonic()
        if self._window_id and not force and (now - self._window_id_checked_at) < 1.0:
            return self._window_id

        script = (
            f"export DISPLAY={shlex.quote(self.display)}; "
            f"xdotool search --onlyvisible --name {shlex.quote(self.title)} | head -n 1"
        )

        try:
            proc = subprocess.run(
                self._wsl_command(script),
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
                creationflags=CREATE_NO_WINDOW,
            )
        except OSError:
            return None

        self._window_id_checked_at = now
        self._window_id = proc.stdout.strip() or None
        return self._window_id

    def _run_script(self, script: str) -> None:
        try:
            subprocess.run(
                self._wsl_command(script),
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
                creationflags=CREATE_NO_WINDOW,
            )
        except OSError:
            pass

    def _wsl_command(self, script: str) -> list[str]:
        command = ["wsl.exe"]
        if self.distro:
            command.extend(["-d", self.distro])
        command.extend(["-e", "sh", "-lc", script])
        return command

    def _with_target(self, *commands: str, activate: bool = False) -> Optional[str]:
        if self.target_mode == "desktop":
            statements = [f"export DISPLAY={shlex.quote(self.display)}"]
            statements.extend(commands)
            return "; ".join(statements)

        window_id = self._resolve_window_id()
        if not window_id:
            return None

        statements = [f"export DISPLAY={shlex.quote(self.display)}"]
        if activate:
            statements.append(f"xdotool windowactivate --sync {window_id}")
        statements.extend(commands)
        return "; ".join(statements)

    def _worker(self) -> None:
        while True:
            event = self._queue.get()
            script = None

            if event.kind == "move":
                x, y = event.payload
                script = self._with_target(f"xdotool mousemove {x} {y}")
            elif event.kind == "press":
                x, y, button = event.payload
                script = self._with_target(
                    f"xdotool mousemove {x} {y}",
                    f"xdotool mousedown {button}",
                    activate=True,
                )
            elif event.kind == "release":
                x, y, button = event.payload
                script = self._with_target(
                    f"xdotool mousemove {x} {y}",
                    f"xdotool mouseup {button}",
                )
            elif event.kind == "scroll":
                x, y, button, repeat = event.payload
                commands = [f"xdotool mousemove {x} {y}"] + [
                    f"xdotool click {button}" for _ in range(repeat)
                ]
                script = self._with_target(*commands, activate=True)
            elif event.kind == "key_down":
                (key_name,) = event.payload
                quoted = shlex.quote(key_name)
                if self.target_mode == "desktop":
                    script = (
                        f"export DISPLAY={shlex.quote(self.display)}; "
                        f"xdotool keydown {quoted}"
                    )
                    if script:
                        self._run_script(script)
                    self._queue.task_done()
                    continue
                window_id = self._resolve_window_id()
                if not window_id:
                    self._queue.task_done()
                    continue
                script = (
                    f"export DISPLAY={shlex.quote(self.display)}; "
                    f"xdotool windowactivate --sync {window_id}; "
                    f"xdotool keydown --window {window_id} {quoted}"
                )
            elif event.kind == "key_up":
                (key_name,) = event.payload
                quoted = shlex.quote(key_name)
                if self.target_mode == "desktop":
                    script = (
                        f"export DISPLAY={shlex.quote(self.display)}; "
                        f"xdotool keyup {quoted}"
                    )
                    if script:
                        self._run_script(script)
                    self._queue.task_done()
                    continue
                window_id = self._resolve_window_id()
                if not window_id:
                    self._queue.task_done()
                    continue
                script = (
                    f"export DISPLAY={shlex.quote(self.display)}; "
                    f"xdotool keyup --window {window_id} {quoted}"
                )

            if script:
                self._run_script(script)
            self._queue.task_done()


class GhostCanvas:
    def __init__(self, args: argparse.Namespace):
        self.display = args.display
        self.window_title = args.title
        self.target_mode = args.target_mode
        self.terminal_title_filter = args.terminal_title_substring
        self.host_window_mode = args.host_window_mode
        self.screen_width, self.screen_height = parse_screen(args.screen)
        self.bridge = WslBridge(
            display=self.display,
            title=self.window_title,
            target_mode=self.target_mode,
            distro=args.distro,
        )
        self.terminal_hwnd: Optional[int] = resolve_terminal_hwnd(
            self.terminal_title_filter, self.host_window_mode
        )

        if not self.terminal_hwnd:
            if self.host_window_mode == "windows-terminal":
                raise SystemExit("Could not find a visible Windows Terminal window.")
            raise SystemExit("Could not find a visible host window matching the requested filter.")

        self.root = tk.Tk()
        self.root.title("ASAP Ghost Canvas")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#00ff00")
        self.root.wm_attributes("-transparentcolor", "#00ff00")
        self.root.geometry("1x1+0+0")

        self.overlay_hwnd = self.root.winfo_id()
        self.capture_enabled = False
        self.current_rect: Optional[Tuple[int, int, int, int]] = None
        self.drag_buttons: set[int] = set()
        self.last_motion_at = 0.0
        self.shutting_down = False
        self.toggle_hotkey_label = ""
        self.exit_hotkey_label = ""
        self.hotkeys_registered = False

        self._register_hotkeys()
        self._bind_events()
        self._set_capture_mode(False)

    def _register_hotkeys(self) -> None:
        for toggle_label, exit_label, toggle_mods, toggle_vk, exit_mods, exit_vk in HOTKEY_PAIRS:
            if not user32.RegisterHotKey(None, 1, toggle_mods, toggle_vk):
                continue
            if not user32.RegisterHotKey(None, 2, exit_mods, exit_vk):
                user32.UnregisterHotKey(None, 1)
                continue

            self.toggle_hotkey_label = toggle_label
            self.exit_hotkey_label = exit_label
            self.hotkeys_registered = True
            return

        raise SystemExit(
            "Failed to register a global hotkey pair. "
            "Close stale ghost_canvas/python processes or free one of: "
            + ", ".join(f"{toggle}/{exit_key}" for toggle, exit_key, *_ in HOTKEY_PAIRS)
            + "."
        )

    def _bind_events(self) -> None:
        self.root.bind("<Motion>", self.on_motion)
        self.root.bind("<ButtonPress-1>", lambda event: self.on_button_press(event, 1))
        self.root.bind("<ButtonRelease-1>", lambda event: self.on_button_release(event, 1))
        self.root.bind("<ButtonPress-3>", lambda event: self.on_button_press(event, 3))
        self.root.bind("<ButtonRelease-3>", lambda event: self.on_button_release(event, 3))
        self.root.bind("<B1-Motion>", self.on_motion)
        self.root.bind("<B3-Motion>", self.on_motion)
        self.root.bind("<MouseWheel>", self.on_mouse_wheel)
        self.root.bind("<KeyPress>", self.on_key_press)
        self.root.bind("<KeyRelease>", self.on_key_release)
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)

    def _set_capture_mode(self, enabled: bool) -> None:
        if self.shutting_down or not self.root.winfo_exists():
            return
        self.capture_enabled = enabled
        set_overlay_clickthrough(self.overlay_hwnd, not enabled)
        if enabled:
            self.root.lift()
            self.root.focus_force()
            print(f"Capture mode: ON ({self.target_mode})", file=sys.stderr)
        else:
            print(f"Capture mode: OFF ({self.target_mode})", file=sys.stderr)
        self.root.update_idletasks()

    def _map_event_to_screen(self, event: tk.Event) -> Optional[Tuple[int, int]]:
        if not self.current_rect:
            return None

        _, _, width, height = self.current_rect
        if width <= 0 or height <= 0:
            return None

        rel_x = min(max(event.x, 0), width - 1)
        rel_y = min(max(event.y, 0), height - 1)
        screen_x = int(round(rel_x * (self.screen_width - 1) / max(width - 1, 1)))
        screen_y = int(round(rel_y * (self.screen_height - 1) / max(height - 1, 1)))
        return screen_x, screen_y

    def on_motion(self, event: tk.Event) -> None:
        if not self.capture_enabled:
            return

        now = time.monotonic()
        if (now - self.last_motion_at) < 0.03 and not self.drag_buttons:
            return
        self.last_motion_at = now

        mapped = self._map_event_to_screen(event)
        if not mapped:
            return
        self.bridge.enqueue(BridgeEvent("move", mapped))

    def on_button_press(self, event: tk.Event, button: int) -> None:
        if not self.capture_enabled:
            return

        mapped = self._map_event_to_screen(event)
        if not mapped:
            return

        self.drag_buttons.add(button)
        self.bridge.enqueue(BridgeEvent("press", mapped + (button,)))

    def on_button_release(self, event: tk.Event, button: int) -> None:
        if not self.capture_enabled:
            return

        mapped = self._map_event_to_screen(event)
        if not mapped:
            return

        self.drag_buttons.discard(button)
        self.bridge.enqueue(BridgeEvent("release", mapped + (button,)))

    def on_mouse_wheel(self, event: tk.Event) -> None:
        if not self.capture_enabled:
            return

        mapped = self._map_event_to_screen(event)
        if not mapped:
            return

        repeat = max(abs(int(event.delta)) // 120, 1)
        button = 4 if event.delta > 0 else 5
        self.bridge.enqueue(BridgeEvent("scroll", mapped + (button, repeat)))

    def _translate_key(self, event: tk.Event) -> Optional[str]:
        keysym = getattr(event, "keysym", "")
        if not keysym:
            return None
        if keysym in SPECIAL_KEYS:
            return SPECIAL_KEYS[keysym]
        if keysym.startswith("F") and keysym[1:].isdigit():
            return keysym
        if len(keysym) == 1 and keysym.isalpha():
            return keysym.lower()
        return keysym

    def on_key_press(self, event: tk.Event) -> None:
        if not self.capture_enabled:
            return
        key_name = self._translate_key(event)
        if key_name:
            self.bridge.enqueue(BridgeEvent("key_down", (key_name,)))

    def on_key_release(self, event: tk.Event) -> None:
        if not self.capture_enabled:
            return
        key_name = self._translate_key(event)
        if key_name:
            self.bridge.enqueue(BridgeEvent("key_up", (key_name,)))

    def poll_hotkeys(self) -> None:
        if self.shutting_down or not self.root.winfo_exists():
            return

        msg = MSG()
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            if msg.message == WM_HOTKEY:
                if msg.wParam == 1:
                    self._set_capture_mode(not self.capture_enabled)
                elif msg.wParam == 2:
                    self.shutdown()
                    return

        try:
            self.root.after(30, self.poll_hotkeys)
        except tk.TclError:
            return

    def sync_terminal(self) -> None:
        if self.shutting_down or not self.root.winfo_exists():
            return

        if not is_terminal_window(
            self.terminal_hwnd or 0, self.terminal_title_filter, self.host_window_mode
        ):
            self.terminal_hwnd = resolve_terminal_hwnd(
                self.terminal_title_filter, self.host_window_mode
            )
            if not self.terminal_hwnd:
                try:
                    self.root.after(250, self.sync_terminal)
                except tk.TclError:
                    return
                return

        rect = get_client_rect_screen(self.terminal_hwnd)
        if rect != self.current_rect and rect is not None:
            self.current_rect = rect
            x, y, width, height = rect
            try:
                self.root.geometry(f"{width}x{height}+{x}+{y}")
            except tk.TclError:
                return

        try:
            self.root.after(16, self.sync_terminal)
        except tk.TclError:
            return

    def shutdown(self) -> None:
        if self.shutting_down:
            return
        self.shutting_down = True
        if self.hotkeys_registered:
            user32.UnregisterHotKey(None, 1)
            user32.UnregisterHotKey(None, 2)
        if self.root.winfo_exists():
            self.root.destroy()

    def run(self) -> None:
        self.poll_hotkeys()
        self.sync_terminal()
        self.root.mainloop()


def main() -> None:
    args = parse_args()
    app = GhostCanvas(args)
    print(
        f"Ghost Canvas ready. Hotkeys: {app.toggle_hotkey_label} toggles capture mode, "
        f"{app.exit_hotkey_label} exits.",
        file=sys.stderr,
    )
    app.run()


if __name__ == "__main__":
    main()
