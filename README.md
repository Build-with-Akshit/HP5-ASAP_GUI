# ASAP GUI Terminal

This repository is a Windows + WSL proof-of-concept that:

- runs a lightweight Linux desktop session inside `Xvfb`
- captures that virtual display from WSL
- renders the frames into a terminal
- forwards mouse and keyboard input from Windows back into the WSL X11 session

The current verified path is:

- Windows host
- WSL1
- Ubuntu 22.04
- LXDE session inside `Xvfb`
- `render.py --backend ansi` inside Windows Terminal
- `ghost_canvas.py` on Windows for input forwarding

This is a terminal-casting experiment, not a native GUI stack. The Windows Terminal path works, but it will always look blocky because the renderer is converting desktop frames into terminal cells.

## Current backend stack

Inside Ubuntu/WSL, the desktop stack currently used by `start_desktop.sh` is:

- `lxsession -s LXDE -e LXDE`
- `openbox` as the window manager
- `lxpanel`
- `pcmanfm --desktop`
- `xterm` as a visible test window

## Repository files

- `start_display.sh`
  Starts `Xvfb :99`, launches one tracked X11 command, stores PIDs, and manages `start|stop|status`.
- `start_desktop.sh`
  Starts a lightweight desktop session inside `Xvfb`. If LXDE is installed, it prefers `startlxde`.
- `desktop_session.sh`
  Supervises the desktop session, panel, background, and autostart commands.
- `render.py`
  Captures the `Xvfb` screen and renders it into a terminal. Supports `ansi` and `kitty` backends.
- `ghost_canvas.py`
  Creates a transparent Windows overlay and forwards input into WSL using `xdotool`.

## Important constraints

- Recommended distro for WSL1: `Ubuntu 22.04`
- Avoid `Ubuntu 24.04` on WSL1 for this project. Package configuration issues were observed during setup.
- Recommended virtual screen size: `1280x800`
- Recommended FPS: `10`
- The supported Windows host flow in this README is `Windows Terminal + ANSI backend`
- The `kitty` backend exists in `render.py`, but it requires a terminal that actually implements the kitty graphics protocol. Do not expect `Windows Terminal` to display kitty frames.

## Fresh setup from zero

### 1. Prepare Windows and WSL

Open PowerShell as Administrator.

If WSL is not installed yet:

```powershell
wsl --install -d Ubuntu
```

Set WSL1 as the default for new installs:

```powershell
wsl --set-default-version 1
```

If Ubuntu was installed as WSL2, convert it:

```powershell
wsl --set-version Ubuntu 1
```

Verify:

```powershell
wsl -l -v
```

Expected result:

- a distro named `Ubuntu`
- version `1`

If your distro name is not exactly `Ubuntu`, use the exact name shown by `wsl -l -v` later in the `--distro` flag for `ghost_canvas.py`.

### 2. First boot Ubuntu

Launch Ubuntu once from Start Menu or with:

```powershell
wsl -d Ubuntu
```

Create your Linux username and password when prompted.

Inside Ubuntu, verify:

```bash
lsb_release -a
uname -a
```

Recommended target:

- Ubuntu 22.04
- WSL1

### 3. Put this repository on the Windows filesystem

This project is designed to be run from a Windows path that WSL can also access.

Example path used below:

```text
C:\Users\<YourUser>\OneDrive\Desktop\asap_gui
```

The same path from Ubuntu becomes:

```text
/mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
```

All commands in this README assume the repo lives there. Adjust the path if you placed it somewhere else.

### 4. Install Ubuntu-side dependencies

Open Ubuntu and run:

```bash
sudo apt update
sudo apt install -y \
  xvfb xdotool x11-apps x11-xserver-utils dbus-x11 \
  python3 python3-pip python3-tk \
  lxde-core openbox pcmanfm xterm tint2 menu python3-xdg
python3 -m pip install --user mss Pillow
```

Notes:

- `lxde-core` gives the lightweight session used by `start_desktop.sh`
- `python3-xdg` and `menu` are needed by the LXDE/Openbox session
- `mss` and `Pillow` are required by `render.py`

### 5. Make the shell scripts executable

Inside Ubuntu:

```bash
cd /mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
chmod +x start_display.sh start_desktop.sh desktop_session.sh
```

### 6. Verify the project files

Inside Ubuntu:

```bash
cd /mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
bash -n start_display.sh start_desktop.sh desktop_session.sh
python3 -m py_compile render.py
```

On Windows:

```powershell
cd C:\Users\<YourUser>\OneDrive\Desktop\asap_gui
python -m py_compile .\ghost_canvas.py
```

## Standard run flow

### 1. Start the Linux desktop session in WSL

Inside Ubuntu:

```bash
cd /mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
./start_desktop.sh stop || true
./start_desktop.sh start
```

Expected output looks like:

```text
DISPLAY=:99
SCREEN=1280x800x24
APP_CMD=".../desktop_session.sh" ":99"
APP_TITLE=ASAP-XTerm
WINDOW_ID=...
XVFB_PID=...
APP_PID=...
STATE_DIR=/tmp/asap_gui_terminal
```

This means:

- `Xvfb` is running on `:99`
- the LXDE session started
- at least one visible X11 window exists

### 2. Verify the X11 desktop really exists

Inside Ubuntu:

```bash
DISPLAY=:99 xwininfo -tree -root | head -120
```

You should see entries similar to:

- `lxsession`
- `openbox`
- `lxpanel`
- `pcmanfm`
- `ASAP-XTerm`

### 3. Render the WSL desktop into Windows Terminal

Keep the desktop session running. In another Ubuntu shell:

```bash
cd /mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
python3 render.py --backend ansi --display :99 --screen 1280x800 --fps 10
```

What this does:

- captures the whole `Xvfb` desktop
- downsamples it to the current terminal cell grid
- uses ANSI TrueColor plus block characters
- only redraws changed cells

Notes:

- lower `--fps` reduces CPU usage
- resizing Windows Terminal changes the render grid
- this output will look coarse because it is still terminal text

### 4. Start the Windows input overlay

Open PowerShell on Windows:

```powershell
cd C:\Users\<YourUser>\OneDrive\Desktop\asap_gui
python ghost_canvas.py --distro Ubuntu --display :99 --screen 1280x800 --target-mode desktop
```

If your WSL distro name is not exactly `Ubuntu`, replace it with the exact value shown by:

```powershell
wsl -l -v
```

Expected startup output:

```text
Capture mode: OFF (desktop)
Ghost Canvas ready. Hotkeys: Alt+Shift+F8 toggles capture mode, Alt+Shift+F12 exits.
```

### 5. Use the overlay

- `Alt+Shift+F8`
  Toggles capture mode on or off
- `Alt+Shift+F12`
  Exits the overlay

When capture mode is on:

- mouse move is forwarded to WSL
- left click, right click, drag, and wheel are forwarded
- keyboard events are forwarded to the focused X11 window

## Optional: simple smoke test without the desktop session

If you want to test only `Xvfb + xdotool + renderer`, use:

```bash
cd /mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
./start_display.sh start
./start_display.sh status
python3 render.py --display :99 --screen 1024x768 --fps 10 --title xclock
```

This path is only for basic validation. The real desktop path is `start_desktop.sh`.

## Stopping and resetting

### Stop the desktop session

Inside Ubuntu:

```bash
cd /mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
./start_desktop.sh stop
```

### Stop only the basic test display

Inside Ubuntu:

```bash
cd /mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
./start_display.sh stop
```

### Kill a stale overlay on Windows

If the hotkey is already taken or an old overlay is still alive:

```powershell
Get-Process python -ErrorAction SilentlyContinue
```

Then stop only the stale Python process you do not need:

```powershell
Stop-Process -Id <PID> -Force
```

### Hard reset stale Xvfb state

Inside Ubuntu:

```bash
pkill -f "Xvfb :99" || true
rm -f /tmp/.X99-lock
./start_desktop.sh stop || true
```

## Troubleshooting

### `No Xrandr extension found`

Cause:

- old `Xvfb` instance still running

Fix:

```bash
./start_display.sh stop
pkill -f "Xvfb :99" || true
./start_display.sh start
```

The current scripts already start `Xvfb` with `+extension RANDR`.

### `Failed to register ... hotkey`

Cause:

- old `ghost_canvas.py` process is still running
- another app already owns the hotkey

Fix:

```powershell
Get-Process python -ErrorAction SilentlyContinue
Stop-Process -Id <PID> -Force
```

Then start `ghost_canvas.py` again.

The current script also tries fallback hotkey pairs automatically.

### Mouse or keyboard input does not reach WSL

Check all of the following:

- `ghost_canvas.py` is running on Windows
- capture mode is `ON`
- `render.py` is running against the same `--display` and `--screen`
- `ghost_canvas.py` uses the correct `--distro`

The most common mistake is sending input into the wrong WSL distro.

### The desktop session starts but the screen is mostly white

That usually means the frontmost X11 window is a large `xterm`. The desktop is still running under it.

Verify with:

```bash
DISPLAY=:99 xwininfo -tree -root | head -120
```

You should see `lxsession`, `openbox`, `lxpanel`, and `pcmanfm`.

### `Timed out waiting for a window`

Inspect the session logs:

```bash
cat /tmp/asap_gui_terminal/desktop-session.log
cat /tmp/asap_gui_terminal/desktop-autostart.log
cat /tmp/asap_gui_terminal/desktop-panel.log
```

Then verify the root tree:

```bash
DISPLAY=:99 xwininfo -tree -root | head -120
```

### Ubuntu package setup fails on WSL1

Use Ubuntu 22.04. Do not build this flow on Ubuntu 24.04 under WSL1 unless you are prepared to debug package-management issues.

### The renderer is blank or black

Check the steps in this order:

1. `./start_desktop.sh start` succeeds
2. `DISPLAY=:99 xwininfo -tree -root | head -120` shows real X11 windows
3. `python3 render.py --backend ansi --display :99 --screen 1280x800 --fps 10` is still running
4. the Windows terminal window stayed open and visible

### CPU usage is too high

Reduce:

- screen size
- FPS
- terminal window size

Example:

```bash
python3 render.py --backend ansi --display :99 --screen 1024x640 --fps 8
```

## About the kitty backend

`render.py` supports:

- `--backend ansi`
- `--backend kitty`

The `kitty` backend sends full PNG frames using the kitty graphics protocol.

Important:

- `Windows Terminal` does not render kitty graphics
- this README does not treat the kitty path as the primary Windows setup
- on this project, the verified Windows host path is still the ANSI backend

Example kitty command from Linux:

```bash
python3 render.py --backend kitty --display :99 --screen 1280x800 --fps 10
```

Use that only in a real terminal that implements the kitty graphics protocol.

## WezTerm path on Windows

If you want a higher-fidelity terminal host on Windows, use WezTerm instead of Windows Terminal.

Why:

- WezTerm runs on Windows
- WezTerm supports the kitty graphics protocol
- the existing `render.py --backend kitty` path can be reused without changing the renderer

Install WezTerm on Windows:

```powershell
winget install wez.wezterm
```

Then launch the cast window:

```powershell
cd C:\Users\<YourUser>\OneDrive\Desktop\asap_gui
.\launch_wezterm_cast.ps1
```

Then launch the input overlay:

```powershell
cd C:\Users\<YourUser>\OneDrive\Desktop\asap_gui
.\launch_wezterm_overlay.ps1
```

What these scripts do:

- `launch_wezterm_cast.ps1`
  Starts a new WezTerm window on Windows, launches the WSL desktop session, and runs `render.py --backend kitty`.
- `launch_wezterm_overlay.ps1`
  Starts `ghost_canvas.py` in generic host-window mode and attaches it to the WezTerm window by title.

Optional parameters:

```powershell
.\launch_wezterm_cast.ps1 -Distro Ubuntu -Screen 1600x900 -Fps 12
.\launch_wezterm_overlay.ps1 -Distro Ubuntu -Screen 1600x900
```

Notes:

- use the exact distro name from `wsl -l -v`
- the overlay hotkeys remain the same
- this path is still a terminal-based renderer, not a native GUI compositor

## Recommended baseline command set

After a fresh setup, the shortest working flow is:

Inside Ubuntu:

```bash
cd /mnt/c/Users/<YourUser>/OneDrive/Desktop/asap_gui
./start_desktop.sh start
python3 render.py --backend ansi --display :99 --screen 1280x800 --fps 10
```

On Windows:

```powershell
cd C:\Users\<YourUser>\OneDrive\Desktop\asap_gui
python ghost_canvas.py --distro Ubuntu --display :99 --screen 1280x800 --target-mode desktop
```

That is the current clean starting point for a fresh WSL machine.
