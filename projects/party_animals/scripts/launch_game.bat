@echo off
rem [SCRIPT_FRAMEWORK] Launch Party Animals with region (Steam keep running).
rem %1 = region (default cn-northwest-1, e.g. ap-northeast-1)
rem Optional: set STEAM_PATH to your steam.exe before running.

set REGION=%1
if "%REGION%"=="" set REGION=cn-northwest-1

if "%STEAM_PATH%"=="" set STEAM_PATH=C:\Program Files (x86)\Steam\steam.exe

start "" "%STEAM_PATH%" -applaunch 1260320 -region %REGION%
echo game launching with region %REGION%
