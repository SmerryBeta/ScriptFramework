@echo off
rem [SCRIPT_FRAMEWORK] Restart Steam then launch Party Animals with region.
rem %1 = region (default cn-northwest-1, e.g. ap-northeast-1)
rem Optional: set STEAM_PATH to your steam.exe before running.
rem timeout must redirect stdin (< nul) or it hangs under piped/hidden shells.

set REGION=%1
if "%REGION%"=="" set REGION=cn-northwest-1

if "%STEAM_PATH%"=="" set STEAM_PATH=C:\Program Files (x86)\Steam\steam.exe

taskkill /F /IM PartyAnimals.exe >nul 2>&1
timeout /t 3 /nobreak < nul >nul
taskkill /F /IM steam.exe >nul 2>&1
timeout /t 5 /nobreak < nul >nul

start "" "%STEAM_PATH%" -applaunch 1260320 -region %REGION%
echo game launching with region %REGION%
