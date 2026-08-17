[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

python (Join-Path $PSScriptRoot "tools\validate_repo.py")
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$module = Join-Path $PSScriptRoot "ppt-knowledge-studio\scripts\rebuild\build_deck_from_maps.mjs"
if (Get-Command node -ErrorAction SilentlyContinue) {
    node --check $module
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    Write-Host "Node syntax: PASS"
}
else {
    Write-Warning "Node.js is not installed; skipped JavaScript syntax validation."
}
