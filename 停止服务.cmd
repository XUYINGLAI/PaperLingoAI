@echo off
cd /d "%~dp0"
title PaperLingo 停止服务

echo 正在停止 PaperLingo 服务...
echo.

for %%P in (8000 5173) do (
  for /f "tokens=5" %%A in ('netstat -ano ^| findstr ":%%P" ^| findstr "LISTENING"') do (
    echo   端口 %%P 占用进程 PID=%%A，正在结束...
    taskkill /F /PID %%A >nul 2>&1
  )
)

echo.
echo 完成。如果窗口仍在，可以手动关闭。
timeout /t 3 >nul
exit /b 0
