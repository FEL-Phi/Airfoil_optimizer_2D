@echo off
rem --- 25.11.2026: Fenster bleibt offen, auch wenn unten etwas schiefgeht ---
rem (auf WS0X blitzte das Fenster nur auf). Startet sich selbst in "cmd /k".
if "%~1"=="--im-fenster" goto :im_fenster
cmd /k call "%~f0" --im-fenster
exit /b
:im_fenster
rem ======================================================================
rem  V4 nachtraeglich (Stand 23.11.2026): Wie viele Entwuerfe eines fertigen
rem  Laufs haetten mit den Unruhe-Klassen (ruhig / periodisch / driftend)
rem  einen nutzbaren Winkel gehabt? Rechnet nichts mit Star-CCM+, liest nur
rem  die Verlaeufe. Am Lauf selbst aendert sich nichts.
rem  Ergebnis: <Lauf>\05_Unruhe_V4\Unruhe_Zusammenfassung.txt (und .csv)
rem  Hinweis: Die Verlaeufe muessen auf dem Rechner liegen (OneDrive:
rem  Ordner "Immer auf diesem Geraet behalten"), sonst dauert es lange.
rem ======================================================================
setlocal
set "PROJEKT=Frontfluegel_v5"

call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
if not exist "%WERKZEUG%\tools\unruhe_nachrechnen.py" (
    echo Das Werkzeug ist zu alt - Stand 23a oder neuer noetig ^(VOR_DEM_TEST_pruefen.bat^).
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
%PY% tools\unruhe_nachrechnen.py "%LAUF%"
if exist "%LAUF%\05_Unruhe_V4" start "" "%LAUF%\05_Unruhe_V4"
echo.
pause
