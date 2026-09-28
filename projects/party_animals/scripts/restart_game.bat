@echo off
rem 重启 Steam 并启动猛兽派对。参数 %1 = 区服（默认 cn-northwest-1，可传 ap-northeast-1）
set REGION=%1
if "%REGION%"=="" set REGION=cn-northwest-1

taskkill /F /IM PartyAnimals.exe >nul 2>&1
timeout /t 3 /nobreak >nul
taskkill /F /IM steam.exe >nul 2>&1
timeout /t 5 /nobreak >nul

start "" "G:\steam\steam.exe" -applaunch 1260320 -region %REGION%
echo game launching with region %REGION%
