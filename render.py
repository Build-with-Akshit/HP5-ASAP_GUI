#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import io
import os
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

try:
    from mss import mss
except ImportError as exc:  # pragma: no cover - runtime dependency check
    raise SystemExit(
        "Missing dependency: mss. Install it with `python3 -m pip install mss Pillow`."
    ) from exc

try:
    from PIL import Image
except ImportError as exc:  # pragma: no cover - runtime dependency check
    raise SystemExit(
        "Missing dependency: Pillow. Install it with `python3 -m pip install mss Pillow`."
    ) from exc

try:
    RESAMPLING_BILINEAR = Image.Resampling.BILINEAR
except AttributeError:  # pragma: no cover - Pillow < 9.1 fallback
    RESAMPLING_BILINEAR = Image.BILINEAR


CSI = "\x1b["
RESET = "\x1b[0m"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"
CLEAR_SCREEN = "\x1b[2J"
ALT_SCREEN = "\x1b[?1049h"
EXIT_ALT_SCREEN = "\x1b[?1049l"
HOME_CURSOR = "\x1b[H"


@dataclass(frozen=True)
class Cell:
    fg: Tuple[int, int, int]
    bg: Tuple[int, int, int]
    ch: str = "▀"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render an Xvfb display into ANSI TrueColor block cells."
    )
    parser.add_argument(
        "--backend",
        choices=("ansi", "kitty", "sixel"),
        default="ansi",
        help="Image output backend. `kitty` requires a terminal that supports the kitty graphics protocol. `sixel` requires a terminal with SIXEL image support.",
    )
    parser.add_argument("--display", default=":99", help="X11 display identifier.")
    parser.add_argument(
        "--fps",
        type=float,
        default=10.0,
        help="Target render FPS. Lower values reduce CPU usage.",
    )
    parser.add_argument(
        "--screen",
        default="1024x768",
        help="Virtual screen size as WIDTHxHEIGHT.",
    )
    parser.add_argument(
        "--title",
        default="",
        help="Optional visible X11 window title to sanity-check with xdotool.",
    )
    parser.add_argument(
        "--no-alt-screen",
        action="store_true",
        help="Render in the current terminal buffer instead of switching to the alternate screen.",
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


def get_terminal_cells() -> Tuple[int, int]:
    size = shutil.get_terminal_size(fallback=(80, 24))
    cols = max(size.columns, 1)
    rows = max(size.lines, 1)
    return cols, rows


def build_cells(image: Image.Image, cols: int, rows: int) -> List[Cell]:
    pixels = image.load()
    cells: List[Cell] = []

    for row in range(rows):
        top_y = row * 2
        bottom_y = min(top_y + 1, image.height - 1)
        for col in range(cols):
            fg = pixels[col, top_y]
            bg = pixels[col, bottom_y]
            cells.append(Cell(fg=fg, bg=bg))

    return cells


def sgr_for(cell: Cell) -> str:
    fr, fg, fb = cell.fg
    br, bg, bb = cell.bg
    return f"{CSI}38;2;{fr};{fg};{fb}m{CSI}48;2;{br};{bg};{bb}m"


def encode_segment(segment: Sequence[Cell]) -> str:
    parts: List[str] = []
    current_colors: Optional[Tuple[Tuple[int, int, int], Tuple[int, int, int]]] = None

    for cell in segment:
        colors = (cell.fg, cell.bg)
        if colors != current_colors:
            parts.append(sgr_for(cell))
            current_colors = colors
        parts.append(cell.ch)
    return "".join(parts)


def diff_to_ansi(
    previous: Optional[Sequence[Cell]], current: Sequence[Cell], cols: int, rows: int
) -> str:
    parts: List[str] = []

    for row in range(rows):
        row_start = row * cols
        col = 0
        while col < cols:
            idx = row_start + col
            if previous is not None and previous[idx] == current[idx]:
                col += 1
                continue

            segment_start = col
            segment: List[Cell] = []
            while col < cols:
                idx = row_start + col
                if previous is not None and previous[idx] == current[idx]:
                    break
                segment.append(current[idx])
                col += 1

            parts.append(f"{CSI}{row + 1};{segment_start + 1}H")
            parts.append(encode_segment(segment))

    if parts:
        parts.append(RESET)
    return "".join(parts)


def verify_target_window(display: str, title: str) -> None:
    if not title:
        return

    command = (
        f"export DISPLAY={shlex.quote(display)}; "
        f"xdotool search --onlyvisible --name {shlex.quote(title)} | head -n 1"
    )
    try:
        proc = subprocess.run(
            ["sh", "-lc", command],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except OSError:
        return

    if not proc.stdout.strip():
        print(
            f"Warning: no visible X11 window matching title '{title}' was found yet.",
            file=sys.stderr,
        )


def open_capture(display: str):
    os.environ["DISPLAY"] = display
    return mss(display=display)


def capture_image(capture, width: int, height: int) -> Image.Image:
    monitor = {"top": 0, "left": 0, "width": width, "height": height}
    shot = capture.grab(monitor)
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def frame_to_cells(capture, width: int, height: int, cols: int, rows: int) -> List[Cell]:
    image = capture_image(capture, width, height)
    target_size = (cols, rows * 2)
    resized = image.resize(target_size, RESAMPLING_BILINEAR)
    return build_cells(resized, cols, rows)


def write_frame(payload: str | bytes) -> None:
    if not payload:
        return
    if isinstance(payload, bytes):
        sys.stdout.buffer.write(payload)
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(payload)
        sys.stdout.flush()


def terminal_supports_kitty() -> bool:
    term = os.environ.get("TERM", "")
    return (
        term == "xterm-kitty"
        or term == "wezterm"
        or bool(os.environ.get("KITTY_WINDOW_ID"))
        or bool(os.environ.get("WEZTERM_EXECUTABLE"))
        or bool(os.environ.get("WEZTERM_PANE"))
        or os.environ.get("TERM_PROGRAM", "").lower() == "wezterm"
    )


def kitty_delete_visible_images() -> bytes:
    return b"\x1b_Ga=d,q=2;\x1b\\"


def kitty_frame_payload(image: Image.Image, cols: int, rows: int) -> bytes:
    png_buffer = io.BytesIO()
    image.save(png_buffer, format="PNG")
    encoded = base64.standard_b64encode(png_buffer.getvalue())

    parts = [kitty_delete_visible_images(), b"\x1b[H"]
    chunk_size = 4096
    first = True

    for offset in range(0, len(encoded), chunk_size):
        chunk = encoded[offset : offset + chunk_size]
        final = offset + chunk_size >= len(encoded)
        metadata = f"a=T,f=100,c={cols},r={rows},C=1,q=2,z=-1,i=1," if first else ""
        parts.append(f"\x1b_G{metadata}m={0 if final else 1};".encode("ascii"))
        parts.append(chunk)
        parts.append(b"\x1b\\")
        first = False

    return b"".join(parts)


def sixel_frame_payload(image: Image.Image, cols: int, rows: int) -> bytes:
    target_width = max(cols * 9, 1)
    target_height = max(rows * 18, 1)

    png_buffer = io.BytesIO()
    image.save(png_buffer, format="PNG")

    try:
        proc = subprocess.run(
            [
                "img2sixel",
                "-I",
                "-p",
                "256",
                "-q",
                "low",
                "-w",
                str(target_width),
                "-h",
                str(target_height),
            ],
            input=png_buffer.getvalue(),
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise SystemExit(
            "The sixel backend requires `img2sixel`. Install it with `sudo apt install -y libsixel-bin`."
        ) from exc

    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(f"img2sixel failed: {stderr or 'unknown error'}")

    return CLEAR_SCREEN.encode("ascii") + HOME_CURSOR.encode("ascii") + proc.stdout


def render_loop_ansi(args: argparse.Namespace) -> None:
    screen_width, screen_height = parse_screen(args.screen)
    verify_target_window(args.display, args.title)
    frame_interval = 1.0 / max(args.fps, 1.0)
    previous_cells: Optional[List[Cell]] = None
    previous_size: Optional[Tuple[int, int]] = None

    capture = open_capture(args.display)
    try:
        if args.no_alt_screen:
            sys.stdout.write(HIDE_CURSOR)
        else:
            sys.stdout.write(ALT_SCREEN + HIDE_CURSOR)
        sys.stdout.write(CLEAR_SCREEN)
        sys.stdout.flush()

        while True:
            frame_started = time.perf_counter()
            cols, rows = get_terminal_cells()
            cells = frame_to_cells(capture, screen_width, screen_height, cols, rows)

            if previous_size != (cols, rows):
                previous_cells = None
                previous_size = (cols, rows)
                write_frame(CLEAR_SCREEN)

            payload = diff_to_ansi(previous_cells, cells, cols, rows)
            write_frame(payload)
            previous_cells = cells

            elapsed = time.perf_counter() - frame_started
            sleep_time = frame_interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)
    finally:
        sys.stdout.write(RESET + SHOW_CURSOR)
        if not args.no_alt_screen:
            sys.stdout.write(EXIT_ALT_SCREEN)
        sys.stdout.flush()
        capture.close()


def render_loop_kitty(args: argparse.Namespace) -> None:
    if not terminal_supports_kitty():
        raise SystemExit(
            "The kitty backend requires a terminal that supports the kitty graphics protocol. "
            "Windows Terminal will not display these frames."
        )

    screen_width, screen_height = parse_screen(args.screen)
    verify_target_window(args.display, args.title)
    frame_interval = 1.0 / max(args.fps, 1.0)

    capture = open_capture(args.display)
    try:
        if args.no_alt_screen:
            write_frame(HIDE_CURSOR.encode("ascii"))
        else:
            write_frame((ALT_SCREEN + HIDE_CURSOR).encode("ascii"))
        write_frame(CLEAR_SCREEN.encode("ascii"))

        while True:
            frame_started = time.perf_counter()
            cols, rows = get_terminal_cells()
            image = capture_image(capture, screen_width, screen_height)
            payload = kitty_frame_payload(image, cols, rows)
            write_frame(payload)

            elapsed = time.perf_counter() - frame_started
            sleep_time = frame_interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)
    finally:
        write_frame(kitty_delete_visible_images())
        write_frame(RESET.encode("ascii") + SHOW_CURSOR.encode("ascii"))
        if not args.no_alt_screen:
            write_frame(EXIT_ALT_SCREEN.encode("ascii"))
        capture.close()


def render_loop_sixel(args: argparse.Namespace) -> None:
    screen_width, screen_height = parse_screen(args.screen)
    verify_target_window(args.display, args.title)
    frame_interval = 1.0 / max(args.fps, 1.0)

    capture = open_capture(args.display)
    try:
        if args.no_alt_screen:
            write_frame(HIDE_CURSOR.encode("ascii"))
        else:
            write_frame((ALT_SCREEN + HIDE_CURSOR).encode("ascii"))
        write_frame(CLEAR_SCREEN.encode("ascii"))

        while True:
            frame_started = time.perf_counter()
            cols, rows = get_terminal_cells()
            image = capture_image(capture, screen_width, screen_height)
            payload = sixel_frame_payload(image, cols, rows)
            write_frame(payload)

            elapsed = time.perf_counter() - frame_started
            sleep_time = frame_interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)
    finally:
        write_frame(RESET.encode("ascii") + SHOW_CURSOR.encode("ascii"))
        if not args.no_alt_screen:
            write_frame(EXIT_ALT_SCREEN.encode("ascii"))
        capture.close()


def main() -> None:
    args = parse_args()
    try:
        if args.backend == "kitty":
            render_loop_kitty(args)
        elif args.backend == "sixel":
            render_loop_sixel(args)
        else:
            render_loop_ansi(args)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
