@echo off
setlocal
title BabelBuddy setup
cd /d "%~dp0"
set "HERE=%~dp0"
if not "%HERE:\Temp\=%"=="%HERE%" goto :inzip
if not "%HERE:.zip\=%"=="%HERE%" goto :inzip
echo === BabelBuddy setup (one time, needs internet) ===
echo Folder: %~dp0
echo.
set "PY="
py -3.11 -c "pass" >nul 2>nul && set "PY=py -3.11"
if defined PY goto :havepy
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python"
if defined PY goto :havepy
goto :nopython
:havepy
echo Using Python: %PY%
%PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" goto :venvfail
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :pipfail
echo.
echo === Done! Double-click run.bat, or run Create Shortcuts.bat for a Start menu icon. ===
pause
exit /b 0
:nopython
echo.
echo  Couldn't find a real Python 3.11 install.
echo  Install Python 3.11 from python.org and tick 'Add python.exe to PATH',
echo  then run setup.bat again. (The 'python' that opens the Microsoft Store doesn't count.)
echo.
pause
exit /b 1
:venvfail
echo.
echo  Python was found but couldn't create the .venv folder here.
echo  Try moving the BabelBuddy folder to Documents (not OneDrive or Downloads) and run setup.bat again.
echo.
pause
exit /b 1
:pipfail
echo.
echo  Something failed to install. Scroll up, copy the red error text and post it in the Issues tab on the BabelBuddy GitHub page.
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
