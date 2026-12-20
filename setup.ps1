# Cài đặt ytauto trên Windows. Chạy: powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { py -3.11 -m venv .venv 2>$null; if (-not $?) { python -m venv .venv } }
.\.venv\Scripts\python -m pip install -U pip
.\.venv\Scripts\pip install -e ".[all,dev]"
.\.venv\Scripts\python -m playwright install chromium
.\.venv\Scripts\ytauto init
Write-Host "`nXong. Kích hoạt môi trường: .\.venv\Scripts\Activate.ps1  rồi chạy: ytauto --help" -ForegroundColor Green
