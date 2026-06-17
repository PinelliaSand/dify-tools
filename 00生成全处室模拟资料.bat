@echo off
chcp 65001 >nul
setlocal
set "TOOL_DIR=%~dp0"
set "ROOT_DIR=%TOOL_DIR%..\资料文件夹"
set "PYTHON_CMD=python"
where python >nul 2>nul || set "PYTHON_CMD=py -3"

pushd "%TOOL_DIR%"
%PYTHON_CMD% 00_create_mock_department_files.py --config config.json --out-root "%ROOT_DIR%"
if errorlevel 1 goto fail

echo.
echo Mock data folder:
echo %ROOT_DIR%
echo.
pause
exit /b 0

:fail
echo.
echo 生成失败，请检查 Dify API、config.json 或 Python 环境。
echo.
pause
exit /b 1
