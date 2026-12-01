@echo off
title GitHub 开源雷达 - 本地服务（关闭本窗口即停止服务）
cd /d "%~dp0"

rem 依次尝试可用的 Python；哪一个能跑起来就用哪一个
set "PY=python"
%PY% -c "import sys" >nul 2>nul && goto run
set "PY=py -3"
%PY% -c "import sys" >nul 2>nul && goto run
set "PY=E://soltware//python//py3.12//python.exe"
if exist "%PY%" goto run

echo.
echo  [!] 没找到可用的 Python 3。
echo      请安装 Python 3.8+ 并勾选 "Add python.exe to PATH"，
echo      或把 python.exe 的完整路径填到 start.bat 的 "set PY=" 那几行。
echo.
pause
exit /b 1

:run
echo  正在启动本地服务，看板会自动在浏览器打开...
echo  保持本窗口开启；关闭窗口 = 停止服务。
echo.
%PY% scripts\server.py --port 8765 --open
echo.
echo  服务已退出。
pause
