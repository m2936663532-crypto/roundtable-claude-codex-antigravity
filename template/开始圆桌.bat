@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 三方圆桌启动：读取 任务板.md ...
echo.
py -3.12 圆桌\roundtable.py %*
echo.
echo 结束。最终结果在 产出\最终结果.md ，讨论过程在 产出\讨论记录\
pause
