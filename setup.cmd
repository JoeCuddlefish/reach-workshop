@echo off
rem Checks what Reach Workshop needs, gets what is missing, and updates it. Options: --check, --yes
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 (
  echo Reach Workshop needs Python 3.10 or newer, and it was not found.
  echo Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH" in the installer, then run this again.
  if "%~1"=="" pause
  exit /b 1
)
rem An update can replace this file while it runs, and Windows reads it line by line. So everything from here is one line.
python "%~dp0tools\setup.py" %* && ((if "%~1"=="" pause) & exit /b 0) || ((if "%~1"=="" pause) & exit /b 1)
