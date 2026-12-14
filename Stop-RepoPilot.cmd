@echo off
cd /d "%~dp0" || exit /b 1
docker compose -p repopilot-local down
if errorlevel 1 pause
