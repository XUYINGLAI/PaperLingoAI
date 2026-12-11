@echo off
cd /d "%~dp0"
title PaperLingo AI 一键启动

echo.
echo ==========================================
echo    PaperLingo AI 一键启动
echo ==========================================
echo.

if not exist "backend\.venv\Scripts\python.exe" (
  echo [错误] 找不到后端虚拟环境 backend\.venv
  echo 请先安装依赖后再运行。
  pause
  exit /b 1
)

if not exist "frontend\node_modules" (
  echo [提示] 未找到前端依赖，正在安装，请稍候...
  pushd frontend
  call npm install --no-audit --no-fund
  popd
)

echo [1/5] 检查数据库与缓存容器...
docker ps --format "{{.Names}}" | findstr /x /c:"education-postgres" >nul 2>&1
if errorlevel 1 (
  echo        启动 education-postgres ...
  docker start education-postgres >nul 2>&1
)
docker ps --format "{{.Names}}" | findstr /x /c:"education-redis" >nul 2>&1
if errorlevel 1 (
  echo        启动 education-redis ...
  docker start education-redis >nul 2>&1
)
echo        容器检查完成。

echo [2/5] 检查端口 8000 ...
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul 2>&1
if not errorlevel 1 (
  echo [错误] 端口 8000 已被占用，可能上次的后端没有关闭。
  echo        请先运行 停止服务.cmd，再重新启动。
  pause
  exit /b 1
)
echo        端口可用。

echo [3/5] 启动后端 ...
start "PaperLingo 后端" /d "%~dp0backend" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

set n=0
:wait_backend
timeout /t 2 >nul
curl -s -o nul --max-time 3 http://127.0.0.1:8000/healthz
if not errorlevel 1 goto backend_ok
set /a n+=1
if %n% lss 30 goto wait_backend
echo [警告] 后端 60 秒内未就绪，请查看后端窗口里的报错。
goto start_frontend

:backend_ok
echo        后端就绪 http://127.0.0.1:8000

:start_frontend
echo [4/5] 启动前端 ...
start "PaperLingo 前端" /d "%~dp0frontend" cmd /k "npm run dev"

set m=0
:wait_frontend
timeout /t 2 >nul
curl -s -o nul --max-time 3 http://127.0.0.1:5173
if not errorlevel 1 goto frontend_ok
set /a m+=1
if %m% lss 30 goto wait_frontend
echo [警告] 前端 60 秒内未就绪，请查看前端窗口里的报错。
goto open_browser

:frontend_ok
echo        前端就绪 http://127.0.0.1:5173

:open_browser
echo [5/5] 打开浏览器 ...
start "" http://127.0.0.1:5173

echo.
echo ==========================================
echo   启动完成
echo   前端页面 http://127.0.0.1:5173
echo   接口文档 http://127.0.0.1:8000/docs
echo   关闭后端和前端两个窗口即停止服务
echo ==========================================
echo.
timeout /t 8 >nul
exit /b 0
