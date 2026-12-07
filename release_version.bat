@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set /p CUR_VER=<VERSION
echo ========================================================================
echo   TikTok Studio Pro - Build and Publish New GitHub Release (Option 1)
echo ========================================================================
echo   Current Version : v%CUR_VER%
echo.
set /p NEW_VER="Enter new version number (e.g. 1.1.0): "
if "%NEW_VER%"=="" (
    echo [ERROR] Version cannot be empty.
    pause
    exit /b 1
)
set "NEW_VER=%NEW_VER:v=%"
set "NEW_VER=%NEW_VER:V=%"

set /p REL_NOTES="Short release note (e.g. Added new templates and speed fixes): "
if "%REL_NOTES%"=="" set "REL_NOTES=Release v%NEW_VER%"

echo.
echo [1/4] Updating VERSION file to %NEW_VER%...
>VERSION echo %NEW_VER%

echo.
echo [2/4] Building Windows Launcher and Setup Installer for v%NEW_VER%...
call build_exe.bat --nopause
if errorlevel 1 (
    echo [ERROR] EXE build failed! Restoring previous VERSION (%CUR_VER%).
    >VERSION echo %CUR_VER%
    pause
    exit /b 1
)

echo.
echo [3/4] Committing VERSION bump and creating git tag v%NEW_VER%...
git add VERSION
git commit -m "release: v%NEW_VER% - %REL_NOTES%"
if errorlevel 1 (
    echo [ERROR] git commit failed. Make sure working tree is clean or has staged changes.
    pause
    exit /b 1
)

git tag -a "v%NEW_VER%" -m "%REL_NOTES%"
if errorlevel 1 (
    echo [ERROR] git tag v%NEW_VER% failed (tag may already exist).
    pause
    exit /b 1
)

echo.
echo [4/4] Pushing branch and tag v%NEW_VER% to GitHub...
git push origin main --tags
if errorlevel 1 (
    echo [WARNING] git push failed. Check your internet connection or GitHub auth.
    pause
    exit /b 1
)

echo.
echo ========================================================================
echo   Release v%NEW_VER% pushed to GitHub!
echo   Installer ready: dist\TikTokStudioPro-Setup-%NEW_VER%.exe
echo.
echo   Opening GitHub Release page + dist\ folder.
echo   Drag-and-drop "TikTokStudioPro-Setup-%NEW_VER%.exe" onto the release
echo   and click "Publish release" so ALL installed PCs get one-click Update!
echo ========================================================================
start "" "https://github.com/AshanDilakshana/sinhala-lyrics-video-generator/releases/new?tag=v%NEW_VER%&title=v%NEW_VER%"
explorer "%~dp0dist"
pause
