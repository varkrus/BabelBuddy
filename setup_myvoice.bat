@echo off
title BabelBuddy - voice add-on
cd /d "%~dp0"
set "HERE=%~dp0"
if not "%HERE:\Temp\=%"=="%HERE%" goto :inzip
if not "%HERE:.zip\=%"=="%HERE%" goto :inzip
if not exist ".venv\Scripts\python.exe" goto :nosetup
echo === Adds AI voices and 'My voice' (XTTS-v2). Best with an NVIDIA GPU. ===
echo === Close BabelBuddy first. ===
echo === Downloads about 3-4 GB. ===
".venv\Scripts\python.exe" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
if errorlevel 1 goto :pipfail
".venv\Scripts\python.exe" -m pip install coqui-tts "transformers>=4.43,<5" pypinyin cutlet "fugashi[unidic-lite]"
if errorlevel 1 goto :pipfail
echo.
echo === Done. In BabelBuddy, step 2: choose AI voices or My voice. ===
pause
exit /b 0
:nosetup
echo.
echo  Run setup.bat first (from this same folder) and wait for 'Done!'.
echo.
pause
exit /b 1
:pipfail
echo.
echo  Something failed to install. Copy the red error text and post it in the Issues tab on the BabelBuddy GitHub page.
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
