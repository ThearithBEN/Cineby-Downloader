@echo off
setlocal enabledelayedexpansion
title Cineby Downloader

echo ========================================================
echo                 Cineby Downloader
echo ========================================================
echo.

set /p "URL=Enter Cineby Watch URL: "
if "%URL%"=="" (
    echo [!] URL cannot be empty.
    goto end
)

echo.
echo Select Quality:
echo [1] Best (Highest Available)
echo [2] 1080p
echo [3] 720p
echo [4] 480p
set /p "QCHOICE=Choose quality [Default: 1]: "

set QUALITY=best
if "%QCHOICE%"=="2" set QUALITY=1080
if "%QCHOICE%"=="3" set QUALITY=720
if "%QCHOICE%"=="4" set QUALITY=480

echo.
echo ========================================================
echo Starting download for: %URL%
echo Quality: %QUALITY%
echo ========================================================
echo.

python "%~dp0cineby_downloader.py" "%URL%" -q %QUALITY%

:end
echo.
echo ========================================================
pause
