@echo off
chcp 65001 >nul
setlocal
set "TOOL_DIR=%~dp0"
set "PYTHON_CMD=python"
where python >nul 2>nul || set "PYTHON_CMD=py -3"

pushd "%TOOL_DIR%"
%PYTHON_CMD% 06_one_click_extract_upload.py --env .env --dry-run
if errorlevel 1 goto fail

echo.
pause
exit /b 0

:fail
echo.
echo 执行失败，请查看上面的错误信息。
echo 路径配置在 .env。
echo.
pause
exit /b 1
