<#
    setup_env.ps1 - create asr\.venv, install dependencies, download models.

    Usage (PowerShell 7, from anywhere):
        .\scripts\setup_env.ps1
        .\scripts\setup_env.ps1 -Lang ja,zh,en,ko
        .\scripts\setup_env.ps1 -SkipModels

    Steps:
      1. python -m venv asr\.venv
      2. pip install -r requirements-torch.txt   (torch, CUDA 12.8 wheels)
      3. pip install -r requirements.txt         (everything else, pinned)
      4. python scripts\fetch_models.py --lang <Lang>

    Windows only: it calls asr\.venv\Scripts\python.exe.  On Linux/macOS run the
    same four commands by hand - the ASR code itself is cross platform.
#>
param(
    [string]$Python = 'python',
    [string]$Lang = 'ja,zh,en,ko',
    [switch]$SkipModels
)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root 'asr\.venv'
$py = Join-Path $venv 'Scripts\python.exe'

if (-not (Test-Path -LiteralPath $py)) {
    Write-Host "[1/4] creating virtualenv: $venv" -ForegroundColor Cyan
    & $Python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed (is '$Python' on PATH?)" }
} else {
    Write-Host "[1/4] virtualenv already exists: $venv" -ForegroundColor DarkGray
}

Write-Host '[2/4] installing torch (cu128)' -ForegroundColor Cyan
& $py -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed' }
& $py -m pip install -r (Join-Path $root 'requirements-torch.txt')
if ($LASTEXITCODE -ne 0) { throw 'torch install failed' }

Write-Host '[3/4] installing pinned dependencies' -ForegroundColor Cyan
& $py -m pip install -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'requirements install failed' }

if ($SkipModels) {
    Write-Host '[4/4] model download skipped (-SkipModels)' -ForegroundColor Yellow
    return
}

Write-Host "[4/4] downloading models (lang=$Lang)" -ForegroundColor Cyan
& $py (Join-Path $PSScriptRoot 'fetch_models.py') --lang $Lang
if ($LASTEXITCODE -ne 0) { throw 'model download failed' }

Write-Host ''
Write-Host 'Done. Try:' -ForegroundColor Green
Write-Host '    .\asr\sub.ps1 "D:\your\video.mp4"'
