@echo off
rem [SCRIPT_FRAMEWORK] Launch Party Animals with region (Steam keep running).
rem %1 = region (default cn-northwest-1, e.g. ap-northeast-1)
rem timeout 若以后加入，同样需要 < nul，避免管道 stdin 挂死

set REGION=%1
if "%REGION%"=="" set REGION=cn-northwest-1

start "" "G:\steam\steam.exe" -applaunch 1260320 -region %REGION%
echo game launching with region %REGION%
