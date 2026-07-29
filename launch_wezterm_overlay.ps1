param(
    [string]$Distro = "Ubuntu",
    [string]$Display = ":99",
    [string]$Screen = "1280x800",
    [string]$WindowTitle = "ASAP WezTerm Cast"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

python .\ghost_canvas.py `
    --distro $Distro `
    --display $Display `
    --screen $Screen `
    --target-mode desktop `
    --host-window-mode generic `
    --terminal-title-substring $WindowTitle

