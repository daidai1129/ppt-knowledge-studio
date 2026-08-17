[CmdletBinding()]
param(
    [string]$CodexHome
)

$ErrorActionPreference = "Stop"

if (-not $CodexHome) {
    if ($env:CODEX_HOME) {
        $CodexHome = $env:CODEX_HOME
    }
    else {
        $CodexHome = Join-Path $env:USERPROFILE ".codex"
    }
}

$source = Join-Path $PSScriptRoot "ppt-knowledge-studio"
$skillsDirectory = Join-Path $CodexHome "skills"
$destination = Join-Path $skillsDirectory "ppt-knowledge-studio"

if (-not (Test-Path -LiteralPath $source -PathType Container)) {
    throw "Skill source directory not found: $source"
}

if (Test-Path -LiteralPath $destination) {
    throw "Destination already exists: $destination. Back it up or remove it explicitly before installing."
}

New-Item -ItemType Directory -Path $skillsDirectory -Force | Out-Null
Copy-Item -LiteralPath $source -Destination $destination -Recurse

Write-Host "Installed PPT Knowledge Studio to: $destination"
Write-Host "Restart Codex or create a new task to reload the Skill list."
Write-Host "Next: run the bootstrap and configuration commands from README.md."
