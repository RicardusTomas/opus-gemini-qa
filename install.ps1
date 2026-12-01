param(
    [switch]$ClaudeOnly,
    [switch]$AntigravityOnly
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillSrc = Join-Path $RepoRoot "skills\opus-gemini-qa"

if (-not $AntigravityOnly) {
    $ClaudeDest = Join-Path $env:USERPROFILE ".claude\skills\opus-gemini-qa"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $ClaudeDest) | Out-Null
    if (Test-Path $ClaudeDest) { Remove-Item -Recurse -Force $ClaudeDest }
    Copy-Item -Recurse -Force $SkillSrc $ClaudeDest
    Write-Host "[OK] Skill instalada para Claude Code em: $ClaudeDest" -ForegroundColor Green
}

if (-not $ClaudeOnly) {
    $AgyDest = Join-Path $env:USERPROFILE ".gemini\config\plugins\opus-gemini-qa"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $AgyDest) | Out-Null
    if (Test-Path $AgyDest) { Remove-Item -Recurse -Force $AgyDest }
    New-Item -ItemType Directory -Force -Path $AgyDest | Out-Null
    Copy-Item -Force (Join-Path $RepoRoot "plugin.json") $AgyDest
    Copy-Item -Force (Join-Path $RepoRoot "README.md") $AgyDest
    Copy-Item -Recurse -Force (Join-Path $RepoRoot "skills") $AgyDest
    Write-Host "[OK] Plugin instalado para Antigravity em: $AgyDest" -ForegroundColor Green
}

Write-Host ""
Write-Host "Proximo passo: valide o ambiente executando:" -ForegroundColor Cyan
Write-Host "  python `"$SkillSrc\scripts\run_executor.py`" doctor"
