@echo off
rem Compile a Megalo script into a gametype and send it to MCC's hot reload folder.
rem Usage: compile-hot-reload.cmd <gametype.bin> <script> [--dst <out.bin>] [--settings <json>] [--no-hot-reload]
setlocal
"%~dp0..\build\python\python.exe" "%~dp0..\mcp\rvt_mcp_server.py" compile %*
