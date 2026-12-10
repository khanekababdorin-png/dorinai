# Runs DORIN AI locally with the DEVELOPMENT database (data/dev/). Never real data.
# Usage (PowerShell, from D:\dorinai):  .\scripts\run_dev.ps1
$env:DORIN_ENV = "development"
Set-Location "$PSScriptRoot\..\src\server"
..\..\.venv\Scripts\python.exe manage.py migrate
..\..\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
