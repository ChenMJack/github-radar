@echo off
title 停止 GitHub 开源雷达本地服务
cd /d "%~dp0"
set "PY=python"
%PY% -c "import sys" >nul 2>nul || set "PY=py -3"
%PY% -c "import sys" >nul 2>nul || set "PY=E://soltware//python//py3.12//python.exe"
echo  正在停止本地服务...
%PY% scripts\serve.py --stop
echo.
pause
