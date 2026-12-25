@echo off
rem Double-click to run MandiScreen on this computer. The first start sets things up and takes a few minutes.
setlocal
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  if exist "%USERPROFILE%\.local\bin\uv.exe" ( set "PATH=%USERPROFILE%\.local\bin;%PATH%" ) else (
    echo First start: getting the setup tool uv from astral.sh ...
    set "PSModulePath=" & powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%PATH%"
  )
)
fc /b requirements-site.txt .venv-app\ready.txt >nul 2>nul
if errorlevel 1 (
  echo Setting up Python 3.12 and the app's packages. This happens once.
  call uv venv --clear --python 3.12 .venv-app || goto :fail
  call uv pip install --python .venv-app\Scripts\python.exe -r requirements-site.txt -c requirements-v3.txt || goto :fail
  copy /y requirements-site.txt .venv-app\ready.txt >nul
)
.venv-app\Scripts\python.exe tools\start_app.py %*
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo MandiScreen did not start. Read the lines above, check the internet connection, and double-click this file again.
if not "%~1"=="--check" pause
exit /b 1
