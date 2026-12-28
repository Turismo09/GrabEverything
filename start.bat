@echo off
title Grab
cd /d "%~dp0"

rem find python
set "PY=python"
set "PYW=pythonw"
where py >nul 2>nul && (set "PY=py" & set "PYW=pyw")
%PY% --version >nul 2>nul || (
    echo Python not found. Install it from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH".
    pause
    exit /b
)

rem update deps once a day (delete .updated to force it)
set "STAMP=%~dp0.updated"
set "LAST="
if exist "%STAMP%" set /p LAST=<"%STAMP%"
%PY% -c "import yt_dlp, customtkinter, PIL, imageio_ffmpeg, openpyxl, pikepdf, pillow_heif, py7zr, pypdfium2, resvg_py, tkinterdnd2" >nul 2>nul || set "LAST=missing"
if not "%LAST%"=="%DATE%" (
    echo Updating yt-dlp etc...
    %PY% -m pip install -U -q -r requirements.txt
    if errorlevel 1 (
        echo Update failed, starting anyway.
    ) else (
        >"%STAMP%" echo %DATE%
    )
)

rem deno, youtube needs it
where deno >nul 2>nul
if errorlevel 1 if not exist "%USERPROFILE%\.deno\bin\deno.exe" if not exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\deno.exe" (
    echo.
    echo Deno not found, YouTube needs it.
    choice /m "Install Deno now with winget"
    if not errorlevel 2 winget install -e --id DenoLand.Deno --accept-source-agreements --accept-package-agreements
)

start "" %PYW% grab.py
