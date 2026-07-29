param(
    [string]$Distro = "Ubuntu",
    [string]$Display = ":99",
    [string]$Screen = "1280x800",
    [double]$Fps = 10,
    [string]$Workspace = "C:\Users\akshi\OneDrive\Desktop\asap_gui",
    [string]$KittyTitle = "ASAP Kitty Cast"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Convert-ToWslPath {
    param([Parameter(Mandatory = $true)][string]$WindowsPath)

    $full = [System.IO.Path]::GetFullPath($WindowsPath)
    if ($full -notmatch '^([A-Za-z]):\\') {
        throw "Workspace must be on a Windows drive path."
    }

    $drive = $Matches[1].ToLowerInvariant()
    $rest = $full.Substring(2).Replace('\', '/')
    return "/mnt/$drive$rest"
}

$kitty = Get-Command kitty.exe -ErrorAction SilentlyContinue
if (-not $kitty) {
    $kitty = Get-Command kitty -ErrorAction SilentlyContinue
}
if (-not $kitty) {
    throw "kitty.exe was not found on Windows PATH. Install kitty for Windows first."
}

$wslWorkspace = Convert-ToWslPath -WindowsPath $Workspace
$bashCommand = @"
cd '$wslWorkspace' &&
./start_desktop.sh stop >/dev/null 2>&1 || true &&
./start_desktop.sh start &&
python3 render.py --backend kitty --display $Display --screen $Screen --fps $Fps
"@

Start-Process -FilePath $kitty.Source -ArgumentList @(
    "--title", $KittyTitle,
    "--single-instance",
    "wsl.exe", "-d", $Distro, "-e", "bash", "-lc", $bashCommand
)

