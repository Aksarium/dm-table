@echo off
title Aksarium DND Master App
echo ============================================
echo   AKSARIUM DND MASTER APP
echo ============================================
echo.

cd /d "%~dp0"

echo Checking dependencies...
python -c "import cv2, serial, pygame, fastapi, numpy, uvicorn, webview" 2>nul
if errorlevel 1 (
    echo [!] Installing dependencies from requirements.txt...
    echo     This may take a few minutes on first run...
    echo.
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [!] Failed to install dependencies.
        echo     Try manually: pip install -r requirements.txt
        pause
        exit /b 1
    )
    echo.
    echo [OK] Dependencies installed successfully.
    echo.
)

python main.py %*

if errorlevel 1 (
    echo.
    echo [!] Application exited with errors.
    pause
)