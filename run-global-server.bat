@echo off
title Loader Store - GLOBAL ONLINE MODE
echo ====================================================
echo    LOADER STORE - STARTING GLOBAL SERVER
echo ====================================================
echo.
echo [0/3] Checking the admin password...
python server.py --check-publish
if errorlevel 1 goto blocked
echo.
echo [1/3] Starting local server...
start /b python server.py
timeout /t 3 >nul
echo.
echo [2/3] Creating Global Public Link...
echo ----------------------------------------------------
echo Copy the link that appears below (ends with lhr.life)
echo It works from ANY internet. Keep this window open.
echo ----------------------------------------------------
echo.
ssh -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -R 80:localhost:8000 nokey@localhost.run
echo.
echo Tunnel closed. Close this window to stop the server too.
pause
exit /b 0

:blocked
echo.
echo ====================================================
echo    STOPPED: the admin password is still the default.
echo    Set a real password first (message above),
echo    then run this file again.
echo ====================================================
echo.
pause
exit /b 1
