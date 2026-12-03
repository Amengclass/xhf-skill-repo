@echo off
chcp 65001 >nul
rem Vibe Learning 的 Windows 启动器：双击它，服务在后台起来，浏览器打开首页。
rem 用法和 node serve.mjs 一样：start.cmd  (打开首页)
rem                        start.cmd stop  (关掉服务)
set "VL_NODE=node"
where node >nul 2>nul
if errorlevel 1 (
  if exist "%USERPROFILE%\.vibe-learning\_node\node.exe" set "VL_NODE=%USERPROFILE%\.vibe-learning\_node\node.exe"
)
if not exist "%~dp0serve.mjs" (
  echo 找不到 serve.mjs，Vibe Learning 可能被挪走了。
  pause
  exit /b 1
)
"%VL_NODE%" "%~dp0serve.mjs" %*
