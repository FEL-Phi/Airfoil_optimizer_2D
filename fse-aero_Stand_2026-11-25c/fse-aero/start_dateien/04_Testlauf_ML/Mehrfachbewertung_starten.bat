@echo off
rem --- 25.11.2026: Fenster bleibt offen, auch wenn unten etwas schiefgeht ---
rem (auf WS0X blitzte das Fenster nur auf). Startet sich selbst in "cmd /k".
if "%~1"=="--im-fenster" goto :im_fenster
cmd /k call "%~f0" --im-fenster
exit /b
:im_fenster
rem ======================================================================
rem  Mehrfachbewertung (V5, Stand 23.11.2026 abends) - ersetzt Schritt 8.
rem  Rechnet die besten (oder ausgewaehlte) Fluegel eines fertigen Laufs noch
rem  einmal: bei mehreren Hoehen und mit feinem Winkel-Sweep.
rem  Daraus entstehen auch der Bremsfall (5 mm tiefer, 1 Grad steiler) und
rem  je Fluegel ein Bild mit den Kurven. Das sind die Tests B1 und B2.
rem  Ergebnis: <Lauf>\04_Hoehenvergleich\ (Bremsfall.txt, Hoehenvergleich.txt,
rem            Hoehen_Winkel_Matrix.csv, Kurve_<Kandidat>.png)
rem  Kipppunkt (Gipfel, Vorschlag Bodenabstand) ist seit 23.11. abends AUS
rem  (Marco: erst mal raus). Wer ihn doch will: unten KIPPPUNKT=ja.
rem  Abgebrochen? Einfach neu starten - fertige Ordner werden uebersprungen.
rem ======================================================================
setlocal
rem  Projekt (Ordner in dd_framework\02_Projekte - oder die Kopie auf SharePoint)
set "PROJEKT=Frontfluegel_v5"
rem  tiefster Punkt in mm, mit Komma getrennt, ohne Leerzeichen
set "HOEHEN=30,35,40,45,55,65,70,90"
rem  Winkel: ganzer Sweep (Test B1) -8 ... +2 Grad.  "lauf" = wie im Lauf.
rem  "kipp" = je Fluegel nur 0, der Winkel aus dem Lauf und der Bremswinkel
rem  (+1 Grad) - reicht fuer den Bremsfall, etwa viermal schneller.
set "WINKEL=-8,-7,-6,-5,-4,-3,-2,-1,0,1,2"
rem  Kipppunkt-Auswertung: leer = aus (Standard), ja = an
set "KIPPPUNKT="
rem  welche Fluegel (Teil des Namens, mit Komma); leer = die besten ANZAHL
set "KANDIDATEN=G005_CHILD_0005,G004_CHILD_0007,G005_CHILD_0007"
set "ANZAHL=4"
rem  so viele Rechnungen gleichzeitig (HPC: so viele, wie Lizenzplaetze da sind)
set "PARALLEL=1"
rem  starccm = echte Rechnung, panel = nur Kettentest ohne Lizenz
set "BEWERTUNG=starccm"

call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
if not exist "%WERKZEUG%\tools\hpc_tests.py" (
    echo Das Werkzeug ist zu alt - Stand 23d oder neuer noetig ^(VOR_DEM_TEST_pruefen.bat^).
    pause & exit /b 1
)
call "%~dp0_python_finden.bat"
if not defined PY (
    echo Kein passendes Python gefunden - erst VOR_DEM_TEST_pruefen.bat ausfuehren.
    pause & exit /b 1
)
call "%~dp0_projekt_finden.bat"
if errorlevel 1 ( pause & exit /b 1 )
copy /y "%SIM%" "%ARBEIT%\basis.sim" >nul
call "%~dp0_lizenz.bat"
%PY% "%~dp0_config_setzen.py" "%WERKZEUG%\config\default.yaml" "%STAR%" "%ARBEIT%\basis.sim" %KERNE% "%ARBEIT%\lizenz_podkey.txt" "%LIZENZSERVER%"
if errorlevel 1 ( pause & exit /b 1 )
cd /d "%WERKZEUG%"
set "FSE_SIM_NAME=%SIM%"
echo.
echo Lauf: %LAUF%
echo Hoehen %HOEHEN% mm, Winkel %WINKEL%, %PARALLEL% gleichzeitig. Dieses Fenster offen lassen.
echo.
set "AUSWAHL=--anzahl %ANZAHL%"
if defined KANDIDATEN set "AUSWAHL=--kandidaten %KANDIDATEN%"
if /i "%KIPPPUNKT%"=="ja" set "AUSWAHL=%AUSWAHL% --kipppunkt"
%PY% tools\dd_hoehen.py --aufbau "%PROJEKTORDNER%\aufbau.json" --lauf "%LAUF%" --hoehen %HOEHEN% --winkel=%WINKEL% %AUSWAHL% --parallel %PARALLEL% --bewertung %BEWERTUNG%
if exist "%LAUF%\04_Hoehenvergleich" start "" "%LAUF%\04_Hoehenvergleich"
echo.
pause
