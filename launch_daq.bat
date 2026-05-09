@echo off
title Pi Pico DAQ Launcher

echo.
echo  ========================================
echo   Pi Pico DAQ -- Web Dashboard Launcher
echo  ========================================
echo.
echo  [1/3] Checking Pico is connected...
echo        Make sure your Pico is plugged in
echo        and the LED is blinking!
echo.
pause Press any key when Pico is plugged in...

echo.
echo  [2/3] Starting Flask web server...
echo        Leave this window open!
echo.

:: Open the browser after 3 seconds
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://localhost:5000"

:: Start the Flask server
:: !! CHANGE THIS PATH if you saved web_server.py somewhere else !!
python "C:\Users\91779\Documents\web_server.py"

echo.
echo  Server stopped. Press any key to close.
pause >nul