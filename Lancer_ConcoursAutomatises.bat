@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title Chancelio - ancienne interface
cd /d "%~dp0"

rem --- Recherche d'un Python 3.10+ complet (avec Tkinter et SQLite) ---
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
    for /f "delims=" %%E in ('python -c "import sys, tkinter, sqlite3, cryptography; print(sys.executable)" 2^>nul') do set "PYEXE=%%E"
)
if not defined PYEXE (
    echo.
    echo  Python 3.10 ou plus recent est introuvable sur cet ordinateur.
    echo  Installez-le gratuitement depuis https://www.python.org/downloads/
    echo  ^(cochez "tcl/tk and IDLE" lors de l'installation^), puis relancez ce fichier.
    echo.
    echo  Si Python est deja installe, il manque les bibliotheques. Dans ce dossier, lancez :
    echo  py -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

for %%D in ("%PYEXE%") do set "PYDIR=%%~dpD"
set "PYWEXE=%PYDIR%pythonw.exe"
if not exist "%PYWEXE%" set "PYWEXE=%PYEXE%"

rem --- Lancement sans fenetre console ---
start "" "%PYWEXE%" "%~dp0main.pyw" --ancienne
exit /b 0
