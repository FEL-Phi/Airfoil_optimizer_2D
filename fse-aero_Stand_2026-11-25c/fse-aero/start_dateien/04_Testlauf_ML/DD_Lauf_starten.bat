@echo off
rem ======================================================================
rem  Startet einen Lauf mit Phis Framework, den das AeroTool (Reiter
rem  "Neuer Lauf") angelegt hat. Wird vom AeroTool in einem eigenen,
rem  minimierten Fenster aufgerufen - nicht von Hand noetig.
rem
rem  Aufruf:  DD_Lauf_starten.bat PROJEKT WERKZEUG [SIMDATEI] [KERNE]
rem
rem  Die Ausgabe geht in 02_Projekte\PROJEKT\konsole.log. Ein Klick ins
rem  Fenster kann den Lauf deshalb nicht mehr anhalten (Windows-QuickEdit,
rem  19.11.2026). Abbrechen: im AeroTool oder dieses Fenster schliessen.
rem ======================================================================
setlocal
set "PROJEKT=%~1"
set "WZ=%~2"
set "SIM_WAHL=%~3"
set "KERNE_WAHL=%~4"
if "%PROJEKT%"=="" (
    echo Aufruf: DD_Lauf_starten.bat PROJEKT WERKZEUG [SIMDATEI] [KERNE]
    pause & exit /b 1
)
call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
if not "%WZ%"=="" set "WERKZEUG=%WZ%"
if not "%SIM_WAHL%"=="" set "SIM=%SIM_WAHL%"
if not "%KERNE_WAHL%"=="" set "KERNE=%KERNE_WAHL%"
rem keine Pfade in (...)-Bloecken (Klammern im Pfad, siehe _projekt_finden.bat)
if exist "%WERKZEUG%\dd_framework\02_Projekte\%PROJEKT%\config.json" goto :projekt_da
echo Projekt %PROJEKT% fehlt in "%WERKZEUG%\dd_framework\02_Projekte".
pause & exit /b 1
:projekt_da
call "%~dp0_python_finden.bat"
if not defined PY (
    echo Kein passendes Python gefunden - erst VOR_DEM_TEST_pruefen.bat ausfuehren.
    pause & exit /b 1
)
if not exist "%ARBEIT%" mkdir "%ARBEIT%"
copy /y "%SIM%" "%ARBEIT%\basis.sim" >nul
call "%~dp0_lizenz.bat"
%PY% "%~dp0_config_setzen.py" "%WERKZEUG%\config\default.yaml" "%STAR%" "%ARBEIT%\basis.sim" %KERNE% "%ARBEIT%\lizenz_podkey.txt" "%LIZENZSERVER%"
if errorlevel 1 ( pause & exit /b 1 )
cd /d "%WERKZEUG%\dd_framework"
echo Basis-Sim: %SIM%> "02_Projekte\%PROJEKT%\konsole.log"
echo Kerne: %KERNE%>> "02_Projekte\%PROJEKT%\konsole.log"
echo Lauf %PROJEKT% laeuft - Ausgabe in 02_Projekte\%PROJEKT%\konsole.log
%PY% 01_Framework\main.py --config 02_Projekte\%PROJEKT%\config.json >> "02_Projekte\%PROJEKT%\konsole.log" 2>&1
