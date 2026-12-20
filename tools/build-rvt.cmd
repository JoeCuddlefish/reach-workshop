@echo off
rem Configure + build ReachVariantTool (Release) with MSVC + Ninja via the out-of-tree CMake harness.
setlocal
set ROOT=%~dp0..
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if not exist "%ROOT%\build\rvt\build.ninja" (
  cmake -G Ninja -S "%ROOT%\rvt-cmake" -B "%ROOT%\build\rvt" -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="%ROOT%\deps\Qt" || exit /b 1
)
cmake --build "%ROOT%\build\rvt" %* || exit /b 1
rem Copy the Qt DLLs and plugins next to the exe, so it also runs from a double-click (once; safe to repeat).
if not exist "%ROOT%\build\rvt\Qt6Widgets.dll" (
  "%ROOT%\deps\Qt\bin\windeployqt.exe" --release --no-translations --no-compiler-runtime --no-system-d3d-compiler --no-opengl-sw "%ROOT%\build\rvt\ReachVariantTool.exe" >nul || exit /b 1
)
endlocal
