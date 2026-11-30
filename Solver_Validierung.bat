@echo off
rem Solver-Validierung: Fenster mit "Alle Tests starten"
rem Rechnet alle Faelle aus validation\cases und vergleicht mit den Sollwerten (Bericht: validation\REPORT.md)
rem Standard: 3 Faelle gleichzeitig (run_validation.py --jobs, ab v4.2.9); nacheinander: --gui --jobs 1
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
"venv\Scripts\python.exe" "validation\run_validation.py" --gui
if errorlevel 1 pause
