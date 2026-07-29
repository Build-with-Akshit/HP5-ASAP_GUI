param(
    [string]$Distro = "Ubuntu",
    [string]$Display = ":99",
    [string]$Screen = "1280x800",
    [double]$Fps = 10,
    [string]$Workspace = "C:\Users\akshi\OneDrive\Desktop\asap_gui",
    [string]$WindowTitle = "ASAP WezTerm Cast",
    [ValidateSet("Software","OpenGL","WebGpu")]
    [string]$FrontEnd = "WebGpu"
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

function Resolve-WezTerm {
    $command = Get-Command wezterm.exe -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }

    $command = Get-Command wezterm -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }

    $candidates = @(
        (Join-Path $env:ProgramFiles 'WezTerm\wezterm.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'WezTerm\wezterm.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\WezTerm\wezterm.exe')
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }

    throw "wezterm.exe was not found on PATH or in common install locations. Install it with: winget install wez.wezterm"
}

$wezterm = Resolve-WezTerm
$wslWorkspace = Convert-ToWslPath -WindowsPath $Workspace
$bashCommand = @"
printf '\033]2;$WindowTitle\007' &&
cd '$wslWorkspace' &&
./start_desktop.sh stop >/dev/null 2>&1 || true &&
./start_desktop.sh start &&
python3 render.py --backend kitty --display $Display --screen $Screen --fps $Fps
"@

Start-Process -FilePath $wezterm -ArgumentList @(
    "--config", "front_end='$FrontEnd'",
    "--config", "webgpu_force_fallback_adapter=true",
    "start",
    "--always-new-process",
    "--cwd", $Workspace,
    "wsl.exe", "-d", $Distro, "-e", "bash", "-lc", $bashCommand
)
