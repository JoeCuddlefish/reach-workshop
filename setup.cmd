@echo off
rem Checks what Reach Workshop needs, gets what is missing, and updates it. Options: --check, --yes
setlocal
rem It runs on a Python of its own in build\python, so nobody has to install one.
if not defined REACH_PYTHON set "REACH_PYTHON=%~dp0build\python\python.exe"
set "PY=%REACH_PYTHON%"
"%PY%" -c "" >nul 2>nul && goto run
rem Without it, the PC's own Python is fine for now: tools\setup.py gets ours with everything else.
set "PY=python"
"%PY%" -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && goto run
echo Reach Workshop needs Python, which is not here yet.
if "%~1"=="--check" exit /b 1
if "%~1"=="--yes" goto get
set "ANSWER="
set /p "ANSWER=Download it into this folder now (11 MB, from python.org)? Nothing is installed on your PC. [Y/n] "
if /i "%ANSWER:~0,1%"=="n" exit /b 1
:get
rem The same file as PYTHON in tools\setup.py. The full paths are Windows' own programs, whatever else is on PATH.
set "URL=https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip"
set "SHA=9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
set "SYS=%SystemRoot%\System32"
set "PY=%~dp0build\python\python.exe"
mkdir "%~dp0build\python" 2>nul
pushd "%~dp0build\python" || goto failed
"%SYS%\curl.exe" -fL# -o python.zip "%URL%" && "%SYS%\certutil.exe" -hashfile python.zip SHA256 | "%SYS%\findstr.exe" /i "%SHA%" >nul && "%SYS%\tar.exe" -xf python.zip
del python.zip 2>nul
popd
"%PY%" -c "" >nul 2>nul && goto run
:failed
echo That did not work. Check your internet connection and run this again, or install Python from https://www.python.org/downloads/ yourself.
if "%~1"=="" pause
exit /b 1
:run
rem An update can replace this file while it runs, and Windows reads it line by line. So everything from here is one line.
"%PY%" "%~dp0tools\setup.py" %* && ((if "%~1"=="" pause) & exit /b 0) || ((if "%~1"=="" pause) & exit /b 1)
