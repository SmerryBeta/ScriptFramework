@echo off
rem [SCRIPT_FRAMEWORK] Restart Steam then launch Party Animals with region.
rem %1 = region (default cn-northwest-1, e.g. ap-northeast-1)
rem timeout 必须重定向 stdin（< nul），否则在隐藏/管道子进程里会挂死

set REGION=%1
if "%REGION%"=="" set REGION=cn-northwest-1

taskkill /F /IM PartyAnimals.exe >nul 2>&1
timeout /t 3 /nobreak < nul >nul
taskkill /F /IM steam.exe >nul 2>&1
timeout /t 5 /nobreak < nul >nul

start "" "G:\steam\steam.exe" -applaunch 1260320 -region %REGION%
echo game launching with region %REGION%
