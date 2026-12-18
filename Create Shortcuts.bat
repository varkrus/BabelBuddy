@echo off
title BabelBuddy - create shortcuts
cd /d "%~dp0"
set "HERE=%~dp0"
if not "%HERE:\Temp\=%"=="%HERE%" goto :inzip
if not "%HERE:.zip\=%"=="%HERE%" goto :inzip
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_shortcuts.ps1"
echo.
pause
exit /b 0
:inzip
echo.
echo  Extract the ZIP first (right-click it, Extract All), then run this from the extracted folder.
echo.
pause
exit /b 1
