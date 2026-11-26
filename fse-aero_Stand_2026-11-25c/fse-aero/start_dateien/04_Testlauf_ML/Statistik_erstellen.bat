@echo off
rem --- 25.11.2026: Fenster bleibt offen, auch wenn unten etwas schiefgeht ---
rem (auf WS0X blitzte das Fenster nur auf). Startet sich selbst in "cmd /k".
if "%~1"=="--im-fenster" goto :im_fenster
cmd /k call "%~f0" --im-fenster
exit /b
:im_fenster
rem ======================================================================
rem  Statistik_erstellen.bat - statistische Auswertung der Laeufe (22.11.2026)
rem
rem  Sucht die Laeufe wie die Ergebnistabelle (03_Studien, dd_framework,
rem  09_Persoenlich\Marco) und schreibt je Lauf: Optimierungsverlauf
rem  (Boxplot je Generation), Pareto c_L/c_D, Einfluss der Gene (Spearman,
rem  korrigiert), Konvergenz (Residuen, Schwankung, stationaer je Winkel),
rem  Abloesung, Vielfalt - und einen Vergleich aller Laeufe.
rem  Ergebnis: 02_ML-Werkzeug\06_Ergebnisse_gesamt\Statistik\Statistik.html
rem
rem  Bei der Frage einfach Enter = alle Laeufe. Oder einen Teil des Namens
rem  eingeben (z. B.  v4_relativ ), dann nur diese.
rem ======================================================================
setlocal
call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
call "%~dp0_python_finden.bat"
if not defined PY (
    echo Kein passendes Python gefunden - erst VOR_DEM_TEST_pruefen.bat ausfuehren.
    pause & exit /b 1
)
if not exist "%WERKZEUG%\tools\auswertung.py" (
    echo Das Werkzeug ist zu alt - erst VOR_DEM_TEST_pruefen.bat in 01_Werkzeug ausfuehren.
    pause & exit /b 1
)
set "FSE_STUDIEN=%ABLAGE%\..\03_Studien"
set "NUR="
set /p "NUR=Nur Laeufe mit diesem Namensteil (Enter = alle): "
set "ZIEL=%ABLAGE%\06_Ergebnisse_gesamt\Statistik"
if defined NUR set "ZIEL=%ABLAGE%\06_Ergebnisse_gesamt\Statistik_%NUR%"
cd /d "%WERKZEUG%"
if defined NUR (
    %PY% tools\auswertung.py --ziel "%ZIEL%" --wurzel "%SIMORDNER%\..\09_Persoenlich\Marco" --nur "%NUR%"
) else (
    %PY% tools\auswertung.py --ziel "%ZIEL%" --wurzel "%SIMORDNER%\..\09_Persoenlich\Marco"
)
echo.
if exist "%ZIEL%\Statistik.html" start "" "%ZIEL%\Statistik.html"
pause
