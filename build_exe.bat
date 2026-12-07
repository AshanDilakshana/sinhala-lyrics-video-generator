@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "APP_VER=1.0.0"
if exist "VERSION" set /p APP_VER=<VERSION

echo.
echo ========================================================================
echo   TikTok Studio Pro - Native Windows EXE and Installer Builder (v%APP_VER%)
echo ========================================================================
echo.

set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
    echo [ERROR] .NET Framework C# compiler not found at %CSC%.
    pause
    exit /b 1
)

set "PY_BIN=venv\Scripts\python.exe"
if not exist "%PY_BIN%" set "PY_BIN=python"

echo [1/5] Generating multi-resolution app icon (desktop\app.ico)...
"%PY_BIN%" desktop\generate_icon.py
if errorlevel 1 (
    echo [ERROR] Failed to generate app icon.
    pause
    exit /b 1
)

echo.
echo [2/5] Building production frontend static bundle (frontend\out)...
pushd frontend
call npm.cmd run build
set "BUILD_RC=%errorlevel%"
popd
if not "%BUILD_RC%"=="0" (
    echo [ERROR] Frontend build failed!
    if /I not "%~1"=="--nopause" pause
    exit /b 1
)

echo.
echo [3/5] Compiling native Windows launcher (TikTokStudioPro.exe)...
"%CSC%" /nologo /target:winexe /optimize+ /win32icon:desktop\app.ico ^
    /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll ^
    /out:TikTokStudioPro.exe desktop\TikTokStudioProLauncher.cs
if errorlevel 1 (
    echo [ERROR] Failed to compile TikTokStudioPro.exe.
    pause
    exit /b 1
)

echo.
echo [4/5] Packing clean production payload (dist\payload.zip)...
if not exist "dist" mkdir dist
"%PY_BIN%" desktop\build_payload.py
if errorlevel 1 (
    echo [ERROR] Failed to pack payload.zip.
    pause
    exit /b 1
)

echo.
echo [5/5] Compiling standalone Windows Installer (dist\TikTokStudioPro-Setup-%APP_VER%.exe)...
set "OUT_SETUP=dist\TikTokStudioPro-Setup-%APP_VER%.exe"
"%CSC%" /nologo /target:winexe /optimize+ /win32icon:desktop\app.ico ^
    /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll ^
    /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll ^
    /resource:dist\payload.zip,TikTokStudioPro.payload.zip ^
    /resource:VERSION,TikTokStudioPro.VERSION ^
    /out:"%OUT_SETUP%" desktop\TikTokStudioProSetup.cs
if errorlevel 1 (
    echo [ERROR] Failed to compile Windows Setup .exe.
    pause
    exit /b 1
)

del /F /Q "dist\payload.zip" >nul 2>&1

echo.
echo ========================================================================
echo   BUILD COMPLETE!
echo   1. Native App Launcher : %~dp0TikTokStudioPro.exe
echo   2. Windows Installer   : %~dp0%OUT_SETUP%
echo.
echo   Share "%OUT_SETUP%" with any Windows PC (or upload to GitHub Releases)!
echo ========================================================================
echo.
exit /b 0
