@echo off
rem Puts MandiScreen on the Desktop and in the Start menu, with its own icon and window.
rem It opens the online app. To run it on this computer without the website, use START_APP.bat.
setlocal
set "PSModulePath=" & powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_shortcut.ps1" %*
if errorlevel 1 ( echo Could not add the shortcut. & pause & exit /b 1 )
echo MandiScreen is installed. Find it on your Desktop or in the Start menu.
