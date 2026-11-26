@echo off
title QuakeTech Baslatici
cd /d "%~dp0QuakeTech-main"
echo ========================================================
echo   SismoAg / QuakeTech Afet ve Deprem Takip Sistemi
echo ========================================================
echo.
echo Panel aciliyor, lutfen bekleyin...
python QuakeTech_Dashboard.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Bir hata olustu. Hata kodunu yukaridan inceleyebilirsiniz.
    pause
)
