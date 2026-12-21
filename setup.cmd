@echo off
rem Checks what Reach Workshop needs, gets what is missing, and updates it. Options: --check, --yes
setlocal
set "PY=python"
"%PY%" -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && goto run
echo Reach Workshop needs Python 3.10 or newer, and it was not found.
if "%~1"=="--check" goto nopython
where winget >nul 2>nul || goto nopython
if "%~1"=="--yes" goto install
set "ANSWER="
set /p "ANSWER=Install Python 3.13 from python.org now? [Y/n] "
if /i "%ANSWER:~0,1%"=="n" goto nopython
:install
call winget install --id Python.Python.3.13 --exact --source winget --override "/passive InstallAllUsers=0 PrependPath=1"
set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
"%PY%" -c "import sys" >nul 2>nul || goto nopython
echo.
echo Python is installed. Close and reopen VS Code or your AI app if it is open, so it finds Python.
goto run
:nopython
echo Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH" in the installer, then run this again.
if "%~1"=="" pause
exit /b 1
:run
rem An update can replace this file while it runs, and Windows reads it line by line. So everything from here is one line.
"%PY%" "%~dp0tools\setup.py" %* && ((if "%~1"=="" pause) & exit /b 0) || ((if "%~1"=="" pause) & exit /b 1)
