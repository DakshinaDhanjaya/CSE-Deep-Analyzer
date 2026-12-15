@echo off
setlocal
cd /d "%~dp0"
set "CSE_API_PORT=8000"
set "CSE_SERVE_STATIC=1"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Virtual environment not found at .venv\Scripts\python.exe
  exit /b 1
)
set "NEED_BUILD=0"
if /I "%~1"=="--build" set "NEED_BUILD=1"
if not exist "%~dp0dist\index.html" set "NEED_BUILD=1"
if "%NEED_BUILD%"=="1" (
  if exist "C:\Program Files\nodejs\npm.cmd" set "PATH=C:\Program Files\nodejs;%PATH%"
  if not exist "%~dp0node_modules" (
    call npm.cmd install
    if errorlevel 1 exit /b %errorlevel%
  )
  call npm.cmd run build
  if errorlevel 1 exit /b %errorlevel%
)
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000"
"%~dp0.venv\Scripts\python.exe" -m server.main
