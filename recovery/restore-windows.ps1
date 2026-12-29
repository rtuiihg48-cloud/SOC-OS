[CmdletBinding()]
param(
  [string]$Destination = (Join-Path (Get-Location) "SOC-OS-recovery")
)
$ErrorActionPreference = "Stop"
$Repo = "https://github.com/rtuiihg48-cloud/SOC-OS.git"
$Branch = "recovery/meta-cube-restore-2026-12-29"

if (Test-Path -LiteralPath $Destination) {
  $items = Get-ChildItem -LiteralPath $Destination -Force -ErrorAction SilentlyContinue
  if ($items) { throw "Destination exists and is not empty; refusing to overwrite: $Destination" }
  throw "Destination directory already exists; choose a new empty path to preserve all existing data: $Destination"
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  throw "Git is required. Install Git for Windows, then rerun."
}
git clone --branch $Branch --single-branch $Repo $Destination
if ($LASTEXITCODE -ne 0) { throw "Git clone failed with exit code $LASTEXITCODE" }
$Head = git -C $Destination rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw "Unable to verify cloned HEAD." }
Write-Host "Recovery source cloned successfully."
Write-Host "Branch: $Branch"
Write-Host "HEAD: $Head"
Write-Host "Path: $Destination"
Write-Host "No dependencies installed, migrations applied, services started, or deployments performed."
