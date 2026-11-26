@echo off
rem --- 25.11.2026: Fenster bleibt offen, auch wenn unten etwas schiefgeht ---
rem (auf WS0X blitzte das Fenster nur auf). Startet sich selbst in "cmd /k".
if "%~1"=="--im-fenster" goto :im_fenster
cmd /k call "%~f0" --im-fenster
exit /b
:im_fenster
rem ======================================================================
rem  HPC-Tests Block A und B (Testplan vom 23.11.2026).
rem  Rechnet die Referenzfluegel aus Lauf v5 noch einmal - mit genau EINER
rem  Aenderung - und stellt das Ergebnis neben den Wert aus dem Lauf.
rem
rem    A2  gleiche Zahlen wie auf WS0X?          B3  12 000 Schritte
rem        (rechnet mit der Basis des Laufs - v5: Basis v1)
rem    B0  Referenz mit der Basis aus _pfade.bat (v4.2) - ZUERST rechnen;
rem        B3 bis B10 vergleichen sich dann mit B0 statt mit dem Lauf
rem    A3  8 / 16 / 32 Kerne                     B6  10 Bodenschichten
rem    B4  URANS          (braucht BASIS=...)    B7  Hinterkante 0,5 mm
rem    B5  y+ <= 1 fuer das Transitionsmodell    B8  Gurney 1 % und 2 %
rem        (Basis wie in _pfade.bat, seit 23.11. v4.2)
rem    B10 Kantenradien nach T 2.4.1 (V12)
rem  Reihenfolge: A2, A3, B0, dann B3/B5/B6/B7/B8/B10 (Stand 23.11. nachmittags)
rem    B1/B2 (Winkel, Hoehen): Mehrfachbewertung_starten.bat
rem
rem  Ergebnis: <Lauf>\05_HPC_Tests\<Test>\Ergebnis_<Test>.txt (und .csv)
rem  Fuer den HPC vorher einmal HPC_einrichten.bat (Ausfuehrung "hpc").
rem  Slurm aus (seit 23.11.2026)? In HPC_einrichten.bat "Ohne Slurm direkt
rem  auf dem HPC rechnen?" mit j beantworten - dann geht es auch so (Stand 23d).
rem ======================================================================
setlocal
set "TEST=A2"
set "PROJEKT=Frontfluegel_v5"
rem  leer = die Referenzen G005_CHILD_0005, G004_CHILD_0007, G005_CHILD_0007
set "KANDIDATEN="
set "PARALLEL=1"
rem  nur B4 (Pflicht): ganzer Pfad der Basis-Kopie mit URANS. Bei allen anderen
rem  leer lassen - dann rechnet die Basis aus _pfade.bat (v4.2, freigegeben).
set "BASIS="
set "BEWERTUNG=starccm"

call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
if not exist "%WERKZEUG%\tools\hpc_tests.py" (
    echo Das Werkzeug ist zu alt - Stand 23c oder neuer noetig ^(VOR_DEM_TEST_pruefen.bat^).
    pause & exit /b 1
)
findstr /c:"def auf_knoten" "%WERKZEUG%\fse_aero\hpc.py" >nul 2>&1
if errorlevel 1 echo Hinweis: Werkzeug aelter als 23d - ohne Slurm geht der HPC damit nicht.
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
set "EXTRA=--basis-ordner "%SIMORDNER%""
set "FSE_SIM_NAME=%SIM%"
if defined KANDIDATEN set "EXTRA=%EXTRA% --kandidaten %KANDIDATEN%"
if defined BASIS set "EXTRA=%EXTRA% --basis "%BASIS%""
echo.
echo Test %TEST% - Lauf: %LAUF%
echo Dieses Fenster offen lassen.
echo.
%PY% tools\hpc_tests.py --test %TEST% --aufbau "%PROJEKTORDNER%\aufbau.json" --lauf "%LAUF%" --parallel %PARALLEL% --bewertung %BEWERTUNG% %EXTRA%
if exist "%LAUF%\05_HPC_Tests\%TEST%" start "" "%LAUF%\05_HPC_Tests\%TEST%"
echo.
pause
