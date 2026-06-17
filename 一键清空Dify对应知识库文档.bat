@echo off
chcp 65001 >nul
setlocal
set "TOOL_DIR=%~dp0"
set "PYTHON_CMD=python"
where python >nul 2>nul || set "PYTHON_CMD=py -3"

pushd "%TOOL_DIR%"
echo Preview only. No files will be deleted in this step.
%PYTHON_CMD% 07_clear_dify_documents_by_local_folders.py --env .env
if errorlevel 1 goto fail

echo.
echo This will delete documents from Dify datasets whose names exactly match local department folders.
echo Other Dify datasets will NOT be touched.
echo Type YES to execute deletion:
set /p CONFIRM=
if /I not "%CONFIRM%"=="YES" goto cancel

%PYTHON_CMD% 07_clear_dify_documents_by_local_folders.py --env .env --execute
if errorlevel 1 goto fail

echo.
echo Clear completed. See clear_dify_report.txt
pause
exit /b 0

:cancel
echo.
echo Cancelled. Nothing deleted.
pause
exit /b 0

:fail
echo.
echo Failed. See clear_dify_report.txt and clear_dify_failed.csv
pause
exit /b 1
