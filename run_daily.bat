@echo off
cd /d "C:\Users\Usha\india_job_market_pipeline"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
if not exist "logs" mkdir "logs"

echo. >> "logs\daily_run.log"
echo ===== Run started: %date% %time% ===== >> "logs\daily_run.log"

"venv\Scripts\python.exe" -u "collector\fetch_jobs.py" >> "logs\daily_run.log" 2>&1
if errorlevel 1 (
    echo [ERROR] fetch_jobs.py failed at %date% %time% >> "logs\daily_run.log"
    exit /b 1
)

"venv\Scripts\python.exe" -u "collector\save_to_db.py" >> "logs\daily_run.log" 2>&1
if errorlevel 1 (
    echo [ERROR] save_to_db.py failed at %date% %time% >> "logs\daily_run.log"
    exit /b 1
)

echo ===== Run completed successfully: %date% %time% ===== >> "logs\daily_run.log"
exit /b 0
