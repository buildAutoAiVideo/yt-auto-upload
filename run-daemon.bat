@echo off
REM Chạy nền ytauto: dùng cho Task Scheduler (Trigger: At log on)
cd /d "%~dp0"
call .venv\Scripts\activate.bat
ytauto daemon >> logs\daemon.out.log 2>&1
