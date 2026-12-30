@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title ConcoursAutomatises - tests
cd /d "%~dp0"

set "PYEXE="
for %%P in ("%~dp0..\venv\Scripts\python.exe" "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe") do (
    if not defined PYEXE if exist "%%~P" (
        "%%~P" -c "import tkinter, sqlite3, cryptography" >nul 2>&1 && set "PYEXE=%%~P"
    )
)
if not defined PYEXE (
    for %%V in (3.13 3.12 3.11 3.10 3) do (
        if not defined PYEXE (
            for /f "delims=" %%E in ('py -%%V -c "import sys, tkinter, sqlite3, cryptography; print(sys.executable)" 2^>nul') do set "PYEXE=%%E"
        )
    )
)
if not defined PYEXE (
    echo Python 3.10 ou plus recent est introuvable.
    pause
    exit /b 1
)

echo Python utilise : %PYEXE%
echo Les tests utilisent un dossier temporaire : vos donnees ne sont pas touchees.
echo.
"%PYEXE%" -X utf8 -m unittest discover -s tests -v
echo.
pause
