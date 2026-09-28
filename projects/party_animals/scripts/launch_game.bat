@echo off
rem 不重启 Steam，直接按区服启动猛兽派对。参数 %1 = 区服（默认 cn-northwest-1）
set REGION=%1
if "%REGION%"=="" set REGION=cn-northwest-1
start "" "G:\steam\steam.exe" -applaunch 1260320 -region %REGION%
