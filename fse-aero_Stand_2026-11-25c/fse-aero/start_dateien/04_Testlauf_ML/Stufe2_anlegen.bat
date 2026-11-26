@echo off
rem --- 25.11.2026: Fenster bleibt offen, auch wenn unten etwas schiefgeht ---
rem (auf WS0X blitzte das Fenster nur auf). Startet sich selbst in "cmd /k".
if "%~1"=="--im-fenster" goto :im_fenster
cmd /k call "%~f0" --im-fenster
exit /b
:im_fenster
rem ======================================================================
rem  Stufe 2 (V7, Gen-Sperre) anlegen - Entscheidung Marco 23.11.2026.
rem  Die Formen der besten Entwuerfe eines fertigen Laufs werden eingefroren;
rem  neu gesucht werden nur die Winkel aller Elemente und Overlap/Spalt der
rem  Flaps. Das Zusatzgen Form_Nr waehlt, welche Form ein Kandidat traegt.
rem
rem  QUELLE      Projekt des ersten Laufs (lokal in fse-aero\dd_framework\
rem              02_Projekte, sonst in 03_Studien oder 09_Persoenlich\Marco)
rem  KANDIDATEN  leer = ANZAHL Formen ueber die Pareto-Reihe verteilt
rem              (vom meisten Abtrieb bis zum wenigsten Widerstand);
rem              sonst z. B. G005_CHILD_0005,G004_CHILD_0007
rem  Das neue Projekt heisst <QUELLE>_Stufe2 (oder NAME). Danach im AeroTool,
rem  Reiter "Neuer Lauf", das Projekt waehlen und starten.
rem ======================================================================
setlocal
set "PROJEKT=Frontfluegel_v6"
set "KANDIDATEN="
set "ANZAHL=5"
set "NAME="
set "POPULATION=16"
set "KINDER=8"
set "GENERATIONEN=8"
rem  leer = wie im ersten Lauf, sonst z. B. 55 (mm, tiefster Punkt)
set "BODENABSTAND="

call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
if not exist "%WERKZEUG%\tools\dd_stufe2.py" (
    echo Das Werkzeug ist zu alt - Stand 23b oder neuer noetig ^(VOR_DEM_TEST_pruefen.bat^).
    pause & exit /b 1
)
call "%~dp0_python_finden.bat"
if not defined PY (
    echo Kein passendes Python gefunden - erst VOR_DEM_TEST_pruefen.bat ausfuehren.
    pause & exit /b 1
)
call "%~dp0_projekt_finden.bat"
if errorlevel 1 ( pause & exit /b 1 )
cd /d "%WERKZEUG%"
set "EXTRA="
if defined KANDIDATEN set "EXTRA=--kandidaten %KANDIDATEN%"
if defined NAME set "EXTRA=%EXTRA% --name %NAME%"
if not defined NAME set "EXTRA=%EXTRA% --name %PROJEKT%_Stufe2"
if defined BODENABSTAND set "EXTRA=%EXTRA% --bodenabstand %BODENABSTAND%"
echo.
echo Stufe 2 aus %PROJEKT% - Lauf: %LAUF%
echo.
%PY% tools\dd_stufe2.py "%PROJEKTORDNER%" --lauf "%LAUF%" --anzahl %ANZAHL% --population %POPULATION% --kinder %KINDER% --generationen %GENERATIONEN% %EXTRA%
echo.
pause
