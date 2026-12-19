@echo off
chcp 65001 >nul
title 高校科研诚信与学风建设制度管理平台（工作助手系统）
cd /d "%~dp0"

echo ============================================================
echo   高校科研诚信与学风建设制度管理平台（工作助手系统 V2.0）
echo   - 真实解析 V6.1 指标表（166项检查点）与 5 校制度文档库
echo   - 三阶段多模型流水线（M1/M2/M3初检 + 仲裁留痕 + 报告生成）
echo   - 升级版合规检测报告模板（支持 Word .docx 与 PDF 导出）
echo ============================================================
echo.

if not exist "frontend\dist\index.html" (
  echo [1/2] 首次运行：正在构建前端静态资源...
  pushd frontend
  if not exist "node_modules" call npm install
  call npm run build
  popd
)

echo [2/2] 启动后端服务与完整 Web 平台：http://127.0.0.1:8000
echo       （按 Ctrl+C 停止服务）
start "" http://127.0.0.1:8000
cd /d "%~dp0\backend"
python -m uvicorn main:app --host 127.0.0.1 --port 8000
pause
