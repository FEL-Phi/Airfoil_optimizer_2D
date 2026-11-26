@echo off
rem ======================================================================
rem  AeroTool - Variantenansicht der Studien (Deefholt Dynamics).
rem  Generationen und Varianten durchklicken, Bilder, Kennwerte, Verlauf.
rem  Dark / Light oben rechts. Tasten stehen unter dem Bild.
rem ======================================================================
setlocal
call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
if not exist "%WERKZEUG%\fse_aero\aeroview\app.py" (
    echo Das Werkzeug ist zu alt - erst VOR_DEM_TEST_pruefen.bat in 01_Werkzeug ausfuehren.
    pause & exit /b 1
)
call "%~dp0_python_finden.bat"
if not defined PY (
    echo Kein passendes Python gefunden - erst VOR_DEM_TEST_pruefen.bat ausfuehren.
    pause & exit /b 1
)
rem Die Ablage im SharePoint (03_Simulation\03_Studien) - alle abgelegten Studien.
rem Dazu Marcos persoenlicher Ordner (dorthin kopiert er die grossen Laeufe, 22.11.2026).
set "FSE_STUDIEN=%ABLAGE%\..\03_Studien;%SIMORDNER%\..\09_Persoenlich\Marco"
rem Wohin "Excel erstellen" und die Statistik-Berichte schreiben (22.11.2026).
set "FSE_ERGEBNISSE=%ABLAGE%\06_Ergebnisse_gesamt"
rem Fuer den Reiter "Neuer Lauf": hier liegt DD_Lauf_starten.bat (19.11.2026).
set "FSE_TESTLAUF=%~dp0"
rem Ohne schwarzes Fenster starten (pyw / pythonw statt py / python).
set "PYW=%PY:py -=pyw -%"
if "%PY%"=="python" set "PYW=pythonw"
start "" /D "%WERKZEUG%" %PYW% -m fse_aero.aeroview
