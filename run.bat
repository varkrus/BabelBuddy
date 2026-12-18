@echo off
title BabelBuddy
cd /d "%~dp0"
set "HERE=%~dp0"
if not "%HERE:\Temp\=%"=="%HERE%" goto :inzip
if not "%HERE:.zip\=%"=="%HERE%" goto :inzip
if not exist ".venv\Scripts\python.exe" goto :nosetup
".venv\Scripts\python.exe" babelbuddy.py
if errorlevel 1 pause
exit /b 0
:nosetup
echo.
echo  Setup hasn't finished in THIS folder:
echo    %~dp0
echo  Run setup.bat from this same folder and wait for 'Done!'.
echo  If setup showed red errors, copy them and post them in the Issues tab on the BabelBuddy GitHub page.
echo.
pause
exit /b 1
:inzip
echo.
echo  It looks like this is running straight from inside the ZIP file.
echo  Windows runs it in a temporary folder that disappears.
echo.
echo  Fix: close this, right-click BabelBuddy.zip, choose Extract All,
echo  open the extracted BabelBuddy folder, and run it from there.
echo.
pause
exit /b 1
