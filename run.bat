@echo off
setlocal

:: Auto-create venv if missing
if not exist ".\venv\Scripts\python.exe" (
    echo [SETUP] Virtual environment not found. Creating .\venv...
    where.exe uv >nul 2>nul
    if %errorlevel% equ 0 (
        uv venv --seed venv
    ) else (
        where.exe py >nul 2>nul
        if %errorlevel% equ 0 (
            py -m venv venv
        ) else (
            where.exe python >nul 2>nul
            if %errorlevel% equ 0 (
                python -m venv venv
            ) else (
                echo [ERROR] No working Python or UV found on PATH. Please install Python 3.10+.
                exit /b 1
            )
        )
    )
)

set PYTHON=.\venv\Scripts\python.exe
set PYTEST=.\venv\Scripts\pytest.exe

if "%1"=="setup" goto setup
if "%1"=="crawl" goto crawl
if "%1"=="crawl-resume-demo" goto crawl-resume-demo
if "%1"=="checks" goto checks
if "%1"=="serve" goto serve
if "%1"=="eval" goto eval
if "%1"=="test" goto test
if "%1"=="all" goto all

echo Usage: run.bat [setup^|crawl^|crawl-resume-demo^|checks^|serve^|eval^|test^|all]
exit /b 1

:setup
echo [SETUP] Installing requirements into .\venv...
where.exe uv >nul 2>nul
if %errorlevel% equ 0 (
    uv pip install -r requirements.txt --python %PYTHON%
) else (
    %PYTHON% -m pip install -r requirements.txt
)
echo [SETUP] Initializing database at data/quickshelf.db...
%PYTHON% -c "from src.storage.db import init_db; init_db('data/quickshelf.db')"
echo [SETUP] Setup completed successfully!
goto end

:crawl
%PYTHON% src/crawler/crawler.py --db-path data/quickshelf.db --rate 8.5 --workers 8
goto end

:crawl-resume-demo
%PYTHON% scripts/demo_resume.py
goto end

:checks
%PYTHON% src/checks/runner.py
goto end

:serve
%PYTHON% -m uvicorn src.web.app:app --host 127.0.0.1 --port 8000
goto end

:eval
%PYTHON% eval/run_eval.py
goto end

:test
%PYTEST% -v
goto end

:all
call :setup
call :crawl
call :checks
call :eval
call :test
goto end

:end
