@echo off
rem FEM-Programm starten (Doppelklick)
rem Normal: Das Konsolenfenster bleibt offen, solange das Programm laeuft (Statusmeldungen des Solvers).
rem Bei einem Fehler bleibt es danach stehen, damit die Meldung lesbar ist.
rem Mit Parameter "leise" (FEM_starten.bat leise): ohne Konsolenfenster (pythonw). Alle Ausgaben stehen dann
rem in der Protokolldatei %LOCALAPPDATA%\TensorV\logs\fem_<Datum>_<Zeit>_p<PID>.log (eine Datei je Programmlauf, die letzten
rem 10 bleiben; im Programm: Einstellungen - Protokoll oeffnen, Fehlerbericht speichern, Systempruefung).
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if not exist "venv\Scripts\python.exe" (
    echo.
    echo FEHLER: Die Python-Umgebung "venv" wurde nicht gefunden.
    echo Ordner: %~dp0
    echo Abhilfe: Python 3.12 oder neuer installieren und im Programmordner ausfuehren:
    echo     python -m venv venv
    echo     venv\Scripts\python.exe -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)
if /i "%~1"=="leise" (
    start "" "venv\Scripts\pythonw.exe" "src\main.py"
    exit /b 0
)
"venv\Scripts\python.exe" "src\main.py"
if errorlevel 1 (
    echo.
    echo Das Programm wurde mit einem Fehler beendet. Einzelheiten stehen oben und im Protokoll:
    echo     %LOCALAPPDATA%\TensorV\logs
    echo Im Programm: Einstellungen - Fehlerbericht speichern.
    pause
)
