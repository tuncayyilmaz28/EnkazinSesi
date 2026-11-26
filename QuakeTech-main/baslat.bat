@echo off
title QuakeTech - Deprem Izleme ve Yonetim Sistemi
cd /d "%~dp0"
echo ========================================================
echo   QuakeTech - Deprem ve Yapi Sagligi Izleme Sistemi
echo ========================================================
echo.
echo Dashboard baslatiliyor...
python QuakeTech_Dashboard.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Bir hata olustu. Hata kodunu yukaridan inceleyebilirsiniz.
    pause
)
