# Build ytauto. Chạy trong PowerShell tại thư mục dự án:
#   powershell -ExecutionPolicy Bypass -File .\build.ps1            # wheel + exe
#   powershell -ExecutionPolicy Bypass -File .\build.ps1 -WheelOnly
param([switch]$WheelOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv }
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -q -U pip build pyinstaller
& $py -m pip install -q -e ".[all,dev]"

Write-Host "== Test ==" -ForegroundColor Cyan
& $py -m pytest -q tests
if ($LASTEXITCODE -ne 0) { throw "Test lỗi, dừng build" }

Write-Host "== Wheel ==" -ForegroundColor Cyan
& $py -m build --wheel --outdir dist
if ($WheelOnly) { return }

Write-Host "== EXE (PyInstaller onedir) ==" -ForegroundColor Cyan
$ver = (& $py -c "import ytauto;print(ytauto.__version__)").Trim()
& $py -m PyInstaller --noconfirm --clean --onedir --name ytauto `
    --collect-all playwright --collect-all nicegui --collect-submodules googleapiclient --collect-data googleapiclient `
    --add-data "config;config" ytauto_entry.py
Copy-Item HUONG_DAN.md, run-daemon.bat, start-coccoc-cdp.bat, start-ui.bat dist\ytauto\ -Force
# run-daemon cho bản exe
"@echo off`r`ncd /d ""%~dp0""`r`nytauto.exe daemon >> logs\daemon.out.log 2>&1" | Set-Content dist\ytauto\run-daemon.bat -Encoding ASCII
$zip = "dist\ytauto-$ver-win64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive dist\ytauto\* $zip
Write-Host "Xong: dist\*.whl và $zip" -ForegroundColor Green
