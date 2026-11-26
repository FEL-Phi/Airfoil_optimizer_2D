@echo off
rem --- 25.11.2026: Fenster bleibt offen, auch wenn unten etwas schiefgeht ---
rem (auf WS0X blitzte das Fenster nur auf). Startet sich selbst in "cmd /k".
if "%~1"=="--im-fenster" goto :im_fenster
cmd /k call "%~f0" --im-fenster
exit /b
:im_fenster
rem ======================================================================
rem  Ergebnistabelle_erstellen.bat - alle Laeufe in EINE Tabelle (22.11.2026)
rem
rem  Sammelt jede Variante aus allen Laeufen, die das AeroTool findet
rem  (dd_framework\02_Projekte, 03_Studien, 09_Persoenlich\Marco), mit
rem  Eltern, Status, c_L/c_D je Winkel, y+, Wandwerten, allen Genen und dem
rem  Fehlergrund. Ergebnis im SharePoint:
rem     02_ML-Werkzeug\06_Ergebnisse_gesamt\Ergebnisse_gesamt.xlsx
rem     ...\Ergebnisse_alle_Varianten.csv   (fuer Python/pandas)
rem     ...\Ergebnisse_alle_Laeufe.csv
rem  Jederzeit neu ausfuehren - die Tabelle wird jedes Mal neu geschrieben.
rem  Ist die Excel-Datei gerade offen, vorher schliessen.
rem ======================================================================
setlocal
call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
call "%~dp0_python_finden.bat"
if not defined PY (
    echo Kein passendes Python gefunden - erst VOR_DEM_TEST_pruefen.bat ausfuehren.
    pause & exit /b 1
)
if not exist "%WERKZEUG%\tools\ergebnistabelle.py" (
    echo Das Werkzeug ist zu alt - erst VOR_DEM_TEST_pruefen.bat in 01_Werkzeug ausfuehren.
    pause & exit /b 1
)
set "FSE_STUDIEN=%ABLAGE%\..\03_Studien"
cd /d "%WERKZEUG%"
%PY% tools\ergebnistabelle.py --ziel "%ABLAGE%\06_Ergebnisse_gesamt" --wurzel "%SIMORDNER%\..\09_Persoenlich\Marco"
echo.
if exist "%ABLAGE%\06_Ergebnisse_gesamt" start "" "%ABLAGE%\06_Ergebnisse_gesamt"
pause
