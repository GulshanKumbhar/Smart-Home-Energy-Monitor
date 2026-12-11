@echo off
REM One-click launcher for Windows 10/11
if not exist venv (
    python -m venv venv
    call venv\Scripts\activate
    pip install -r requirements.txt
) else (
    call venv\Scripts\activate
)
start "" http://127.0.0.1:5000
python app.py
