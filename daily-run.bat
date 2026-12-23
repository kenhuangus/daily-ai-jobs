@echo off
setlocal EnableDelayedExpansion
REM Daily Agentic AI Jobs - Scheduled Task Script
REM Runs daily at 5:00 AM ET via Windows Task Scheduler (DailyAIJobsBriefing), before 6:00 AM AI News.
REM Fetches live ATS job postings, enforces 300-day deduplication, publishes to GitHub Pages.
REM No interactive prompts - safe for Windows Task Scheduler.

cd /d "C:\Users\kenhu\research\daily-jobs-automation"

set "PYTHONUTF8=1"
set "GH_TOKEN="
set "GITHUB_TOKEN="
set "GIT_TERMINAL_PROMPT=0"
set "GCM_INTERACTIVE=never"
set "PATH=C:\Program Files\Git\cmd;C:\Program Files\GitHub CLI;C:\Users\kenhu\tools\bin;%PATH%"

set "PYTHON_EXE=C:\Users\kenhu\ComfyUI\.venv\Scripts\python.exe"
set "GIT_EXE=C:\Program Files\Git\cmd\git.exe"
set "LOG_FILE=C:\Users\kenhu\research\daily-jobs-run.log"

echo ============================================ >> "%LOG_FILE%"
echo Run started: %DATE% %TIME% >> "%LOG_FILE%"

REM 1. Generate daily jobs page + 300-day archive
if exist "%PYTHON_EXE%" (
    "%PYTHON_EXE%" generate-jobs.py >> "%LOG_FILE%" 2>&1
) else (
    call python generate-jobs.py >> "%LOG_FILE%" 2>&1
)
if errorlevel 1 (
    echo ERROR: jobs generation failed >> "%LOG_FILE%"
    exit /b 1
)

REM 2. Commit any new or updated files
"%GIT_EXE%" add -A >> "%LOG_FILE%" 2>&1
"%GIT_EXE%" diff --cached --quiet
if errorlevel 1 (
    "%GIT_EXE%" commit -m "Daily AI jobs board - %DATE%" >> "%LOG_FILE%" 2>&1
    if errorlevel 1 (
        echo ERROR: git commit failed >> "%LOG_FILE%"
        exit /b 1
    )
) else (
    echo No file changes to commit. >> "%LOG_FILE%"
)

REM 3. Publish to GitHub Pages via git push with retry (no parentheses inside echo!)
set "PUSH_OK=0"
for %%A in (1 2 3) do (
    if "!PUSH_OK!"=="0" (
        echo Push attempt %%A/3 to GitHub Pages origin/main... >> "%LOG_FILE%"
        "%GIT_EXE%" pull --rebase --autostash origin main >> "%LOG_FILE%" 2>&1
        if errorlevel 1 (
            echo WARNING: git pull --rebase failed on attempt %%A; aborting rebase if active... >> "%LOG_FILE%"
            "%GIT_EXE%" rebase --abort >> "%LOG_FILE%" 2>&1
        ) else (
            "%GIT_EXE%" push origin main >> "%LOG_FILE%" 2>&1
            if not errorlevel 1 (
                set "PUSH_OK=1"
            ) else (
                echo WARNING: push attempt %%A failed; retrying in 15s... >> "%LOG_FILE%"
            )
        )
        if "!PUSH_OK!"=="0" (
            if not "%%A"=="3" ping -n 16 127.0.0.1 >nul
        )
    )
)

if "!PUSH_OK!"=="0" (
    echo ERROR: GitHub Pages push failed after 3 attempts >> "%LOG_FILE%"
    exit /b 1
)

echo Published to https://kenhuangus.github.io/daily-ai-jobs/ >> "%LOG_FILE%"
echo Run finished: %DATE% %TIME% >> "%LOG_FILE%"
exit /b 0
