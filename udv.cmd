@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Runs Ultimate Data Viewer in a Python environment of its own (.venv, beside this file), so nothing depends on
rem the packages installed on this computer. The first run makes the environment and installs what pyproject.toml
rem lists (that needs the internet once); later runs reuse it, and reinstall only when pyproject.toml changes.
rem
rem   udv info        udv convert mario        udv serve        udv --help     (udv finds udv.cmd)
setlocal
set "HERE=%~dp0"
set "VENV=%HERE%.venv"
set "PY=%VENV%\Scripts\python.exe"

if exist "%PY%" goto have_env
echo udv: making its Python environment in .venv, once... 1>&2
where py >nul 2>nul
if %errorlevel%==0 (py -3 -m venv "%VENV%") else (python -m venv "%VENV%")
if not exist "%PY%" (
    echo udv: needs Python 3.10 or later from python.org, with the py launcher. 1>&2
    exit /b 1
)
:have_env

set "WANT="
for /f "skip=1 delims=" %%h in ('certutil -hashfile "%HERE%pyproject.toml" SHA1') do if not defined WANT set "WANT=%%h"
set "HAVE="
if exist "%VENV%\.udv-installed" set /p HAVE=<"%VENV%\.udv-installed"
if not "%HAVE%"=="%WANT%" (
    echo udv: installing what it needs into .venv... 1>&2
    "%PY%" -m pip install --quiet --disable-pip-version-check -e "%HERE%."
    if errorlevel 1 exit /b 1
    >"%VENV%\.udv-installed" echo %WANT%
)

"%PY%" -m udv %*
