@echo off
REM Mở giao diện ytauto: http://localhost:8080
cd /d "%~dp0"
if exist ytauto.exe ( ytauto.exe ui ) else ( call .venv\Scripts\activate.bat && ytauto ui )
