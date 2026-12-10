@echo off
rem builds dist\Grab.exe (one file, nothing else needed)
cd /d "%~dp0"

set "PY=python"
where py >nul 2>nul && set "PY=py"

if not exist .build-venv (
    %PY% -m venv .build-venv || goto :fail
)
set "VPY=.build-venv\Scripts\python.exe"
%VPY% -m pip install -q -U pip
%VPY% -m pip install -q -U -r requirements.txt pyinstaller || goto :fail

if not exist build mkdir build
%VPY% -c "import art; art.write_ico(r'build\grab.ico')" || goto :fail

%VPY% -m PyInstaller --noconfirm --clean --onefile --windowed --name Grab --icon build\grab.ico ^
    --collect-data customtkinter --collect-all yt_dlp_ejs --collect-all imageio_ffmpeg ^
    grab.py || goto :fail

echo.
echo done: dist\Grab.exe
exit /b 0

:fail
echo.
echo build failed
exit /b 1
