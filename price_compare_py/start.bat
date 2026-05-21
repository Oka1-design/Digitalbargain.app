@echo off
echo.
echo  Digital Bargain (Python) - Starting up...
echo.

where uvicorn >nul 2>&1
if %errorlevel% neq 0 (
    echo  First run - installing dependencies...
    pip install -r requirements.txt --quiet
    echo.
)

echo  Open your browser at: http://localhost:8000
echo  Press Ctrl+C to stop.
echo.
python main.py
pause
