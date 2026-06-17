@echo off
chcp 65001 >nul
setlocal
set "TOOL_DIR=%~dp0"
set "PYTHON_CMD=python"
where python >nul 2>nul || set "PYTHON_CMD=py -3"

pushd "%TOOL_DIR%"
%PYTHON_CMD% 06_one_click_extract_upload.py --env .env
if errorlevel 1 goto fail

echo.
pause
exit /b 0

:fail
echo.
echo 执行失败，请查看上面的错误信息。
echo Path config: .env
echo Dify API config: config.json
echo.
pause
exit /b 1
