@echo off
rem builds dist\Grab\Grab.exe and zips the folder
rem a folder and not one big exe on purpose: single file exes unpack to temp, antivirus hates that
cd /d "%~dp0"

set "PY=python"
where py >nul 2>nul && set "PY=py"

if not exist .build-venv (
    %PY% -m venv .build-venv || goto :fail
)
set "VPY=.build-venv\Scripts\python.exe"
%VPY% -m pip install -q -U pip
%VPY% -m pip install -q -U -r requirements.txt pyinstaller || goto :fail

set "VER="
for /f %%v in ('%VPY% prebuild.py') do set "VER=%%v"
if not defined VER goto :fail

%VPY% -m PyInstaller --noconfirm --clean --onedir --windowed --noupx --name Grab ^
    --icon build\grab.ico --version-file build\version.txt --add-data "build\ytdlp.txt;." ^
    --collect-data customtkinter --collect-all yt_dlp_ejs --collect-all imageio_ffmpeg ^
    grab.py || goto :fail

%VPY% -c "import shutil; shutil.make_archive(r'dist\Grab-%VER%-windows', 'zip', 'dist', 'Grab')" || goto :fail

echo.
echo done: dist\Grab-%VER%-windows.zip
exit /b 0

:fail
echo.
echo build failed
exit /b 1
