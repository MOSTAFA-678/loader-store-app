@echo off
title Loader Store - GLOBAL ONLINE MODE
echo ====================================================
echo    LOADER STORE - STARTING GLOBAL SERVER
echo ====================================================
echo.
echo [1/2] Starting local server...
start /b python server.py
timeout /t 3 >nul
echo.
echo [2/2] Creating Global Public Link...
echo ----------------------------------------------------
echo Copy the link that appears below (ends with lhr.life)
echo It works from ANY internet. Keep this window open.
echo ----------------------------------------------------
echo.
ssh -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -R 80:localhost:8000 nokey@localhost.run
echo.
echo Tunnel closed. Close this window to stop the server too.
pause
