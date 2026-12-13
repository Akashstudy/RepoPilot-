@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "docker-compose.yml" goto extract
docker info >nul 2>&1
if errorlevel 1 goto docker
docker compose version >nul 2>&1
if errorlevel 1 goto docker
if exist ".env" goto launch
echo Use a private Gemini key from https://aistudio.google.com/apikey
echo The key will be saved in plain text in .env in this folder. Keep this folder private.
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $s=Read-Host 'Gemini API key' -AsSecureString; $k=([System.Net.NetworkCredential]::new('', $s)).Password.Trim(); if ($k -notmatch '^[A-Za-z0-9._-]{16,256}$') {throw 'Invalid key format'}; $t=[IO.File]::ReadAllText((Resolve-Path '.env.example').Path); [IO.File]::WriteAllText((Join-Path $PWD '.env'), $t.Replace('GEMINI_API_KEY=', 'GEMINI_API_KEY='+$k))"
if errorlevel 1 goto failed
:launch
echo Starting RepoPilot. The first build can take several minutes.
docker compose -p repopilot-local up -d --build
if errorlevel 1 goto failed
powershell.exe -NoProfile -Command "for ($i=0; $i -lt 60; $i++) {try { $r=Invoke-RestMethod 'http://127.0.0.1:3000/backend/health' -TimeoutSec 3; if ($r.status -eq 'healthy') {exit 0} } catch {}; Start-Sleep 2}; exit 1"
if errorlevel 1 goto failed
start "" "http://localhost:3000/"
exit /b 0
:extract
echo Extract the entire ZIP first and run Start-RepoPilot.cmd from the extracted folder.
goto failed
:docker
echo Install and start Docker Desktop for Windows using Linux containers. Wait for Docker to be ready and try again.
:failed
echo RepoPilot could not start. Review the message above.
pause
exit /b 1
