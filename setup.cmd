@echo off
rem Checks what Reach Workshop needs, gets what is missing, and updates it. Options: --check, --yes
setlocal
rem The program that does all of it. The download from GitHub's Releases page has it. These three are filled in by tools\release.py.
set "VERSION=0.5.1"
set "URL=https://github.com/JoeCuddlefish/reach-workshop/releases/download/v0.5.1-beta.1/reach-workshop.exe"
set "SHA=abbca471838e5060b655dafe90ca4af8bfe8a72083465a68b23ced6a19def316"
set "EXE=%~dp0build\reach-workshop.exe"
"%EXE%" --is %VERSION% >nul 2>nul && goto run
echo Reach Workshop's program is not here yet.
if "%~1"=="--check" exit /b 1
if "%~1"=="--yes" goto get
set "ANSWER="
set /p "ANSWER=Download it into this folder now (4 MB, from GitHub)? Nothing is installed on your PC. [Y/n] "
if /i "%ANSWER:~0,1%"=="n" exit /b 1
:get
rem The full paths are Windows' own programs, whatever else is on PATH.
set "SYS=%SystemRoot%\System32"
set "NEW=reach-workshop.new"
mkdir "%~dp0build" 2>nul
pushd "%~dp0build" || goto failed
"%SYS%\curl.exe" -fL# -o %NEW% "%URL%" && "%SYS%\certutil.exe" -hashfile %NEW% SHA256 | "%SYS%\findstr.exe" /i "%SHA%" >nul || goto damaged
rem Windows does not let a program be replaced while it runs, but it can be renamed. Setup deletes the old one later.
if exist reach-workshop.exe ren reach-workshop.exe reach-workshop.old-%RANDOM%.exe
ren %NEW% reach-workshop.exe
:damaged
del %NEW% 2>nul
popd
"%EXE%" --version >nul 2>nul && goto run
:failed
echo That did not work. Check your internet connection and run this again, or download ReachWorkshop.zip from https://github.com/JoeCuddlefish/reach-workshop/releases
if "%~1"=="" pause
exit /b 1
:run
rem An update can replace this file while it runs, and Windows reads it line by line. So everything from here is one line.
"%EXE%" setup %* && ((if "%~1"=="" pause) & exit /b 0) || ((if "%~1"=="" pause) & exit /b 1)
