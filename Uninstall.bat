@echo off
title Uninstall BabelBuddy
cd /d "%~dp0"
echo === Uninstall BabelBuddy (folder version) ===
echo.
echo This removes BabelBuddy's shortcuts. Close BabelBuddy before continuing.
echo.
pause
del "%USERPROFILE%\Desktop\BabelBuddy.lnk" >nul 2>nul
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\BabelBuddy.lnk" >nul 2>nul
powershell -NoProfile -Command "$d=[Environment]::GetFolderPath('Desktop'); Remove-Item -ErrorAction SilentlyContinue (Join-Path $d 'BabelBuddy.lnk')" >nul 2>nul
echo Shortcuts removed.
echo.
choice /C YN /M "Also remove your settings, voice sample and downloaded AI models (frees the most space)"
if errorlevel 2 goto :keep
rmdir /S /Q "%APPDATA%\BabelBuddy" >nul 2>nul
rmdir /S /Q "%LOCALAPPDATA%\BabelBuddy" >nul 2>nul
echo Settings, voice sample and AI models removed.
goto :folder
:keep
echo Kept your settings and AI models.
:folder
echo.
echo Last step: close this window and delete this folder:
echo   %~dp0
echo.
pause
exit /b 0
