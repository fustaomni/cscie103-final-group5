# script/bootstrap.ps1
# One command sets this project up on Windows (D.528). The project runs inside WSL2, never on
# Windows itself: this brings Windows to WSL2 with Ubuntu, clones the project into the Linux
# home, and runs script/bootstrap.sh there. Safe to rerun after the restart WSL asks for.
#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
$Distro = 'Ubuntu-24.04'
$env:WSL_UTF8 = '1'

function Stop-Bootstrap([string]$Message) {
    Write-Host "bootstrap: $Message" -ForegroundColor Red
    exit 1
}

if ([Environment]::OSVersion.Version.Build -lt 19041) {
    Stop-Bootstrap 'WSL2 needs Windows 11, or Windows 10 version 2004 (build 19041) or newer'
}

$origin = git -C $PSScriptRoot remote get-url origin 2>$null
if (-not $origin) { Stop-Bootstrap 'run this from the clone gh made, as .\<name>\script\bootstrap.ps1' }
$name = [IO.Path]::GetFileNameWithoutExtension($origin.TrimEnd('/'))

$ready = $false
wsl --status *> $null
if ($LASTEXITCODE -eq 0) {
    $ready = [bool]((wsl --list --quiet) -match [regex]::Escape($Distro))
}
if (-not $ready) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $role = [Security.Principal.WindowsBuiltInRole]::Administrator
    if (-not ([Security.Principal.WindowsPrincipal]$identity).IsInRole($role)) {
        Stop-Bootstrap "WSL2 with $Distro is missing: rerun this in PowerShell opened as Administrator"
    }
    wsl --install -d $Distro
    Write-Host "Restart Windows, open $Distro once to choose a Linux username, then rerun this."
    exit 0
}

$check = "command -v gh >/dev/null || { echo 'inside Ubuntu: sudo apt install gh, then gh auth login'; exit 1; }"
wsl -d $Distro -- bash -lc $check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$inner = "set -e; mkdir -p ~/code; cd ~/code; [ -d '$name' ] || gh repo clone '$origin' '$name'; cd '$name'; sh script/bootstrap.sh"
wsl -d $Distro -- bash -lc $inner
exit $LASTEXITCODE
