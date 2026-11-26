@echo off
rem ======================================================================
rem  Aufgabe_starten.bat - startet eine Aufgabe aus dem AeroTool (Reiter
rem  "Tests", seit 25.11.2026): Tests aus dem Testplan, Netzstudie,
rem  Mehrfachbewertung. Wird vom AeroTool in einem eigenen, minimierten
rem  Fenster aufgerufen - nicht von Hand noetig.
rem
rem  Aufruf:  Aufgabe_starten.bat AUFTRAG WERKZEUG [SIMDATEI] [KERNE]
rem    AUFTRAG = ...\FSE_Testlauf\Aufgaben\<Zeit>_<Aufgabe>\auftrag.json
rem
rem  Bereitet Star-CCM+, Basis-Sim, Kerne und Lizenz vor wie
rem  DD_Lauf_starten.bat und ruft dann tools\aufgabe.py auf. Was vorher
rem  schiefgeht, steht in start.log neben auftrag.json - das AeroTool zeigt
rem  es an. Keine Pfade in (...)-Bloecken: auf WS0X liegt SharePoint unter
rem  "OneDrive - stud.phwt.de (1)", die ")" wuerde den Block beenden.
rem ======================================================================
setlocal
set "AUFTRAG=%~1"
set "STARTLOG=%~dp1start.log"
set "WZ=%~2"
set "SIM_WAHL=%~3"
set "KERNE_WAHL=%~4"
if "%AUFTRAG%"=="" goto :aufruf
call :vorbereiten > "%STARTLOG%" 2>&1
if errorlevel 1 goto :fehler
cd /d "%WERKZEUG%"
set "FSE_SIM_NAME=%SIM%"
%PY% tools\aufgabe.py "%AUFTRAG%"
exit /b %errorlevel%

:vorbereiten
echo Vorbereitung %date% %time%
call "%~dp0_pfade.bat"
if errorlevel 1 exit /b 1
if not "%WZ%"=="" set "WERKZEUG=%WZ%"
if not "%SIM_WAHL%"=="" set "SIM=%SIM_WAHL%"
if not "%KERNE_WAHL%"=="" set "KERNE=%KERNE_WAHL%"
if exist "%WERKZEUG%\tools\aufgabe.py" goto :werkzeug_da
echo Das Werkzeug in "%WERKZEUG%" ist zu alt - Stand 25a noetig ^(VOR_DEM_TEST_pruefen.bat^).
exit /b 1
:werkzeug_da
call "%~dp0_python_finden.bat"
if defined PY goto :python_da
echo Kein passendes Python gefunden - erst VOR_DEM_TEST_pruefen.bat ausfuehren.
exit /b 1
:python_da
if not exist "%ARBEIT%" mkdir "%ARBEIT%"
copy /y "%SIM%" "%ARBEIT%\basis.sim" >nul
if errorlevel 1 goto :sim_fehlt
call "%~dp0_lizenz.bat"
%PY% "%~dp0_config_setzen.py" "%WERKZEUG%\config\default.yaml" "%STAR%" "%ARBEIT%\basis.sim" %KERNE% "%ARBEIT%\lizenz_podkey.txt" "%LIZENZSERVER%"
if errorlevel 1 exit /b 1
echo Basis-Sim: %SIM%
echo Kerne je Rechnung: %KERNE%
echo Star-CCM+: %STAR%
echo Lizenz: %LIZENZ_TEXT%
exit /b 0
:sim_fehlt
echo Basis-Sim konnte nicht kopiert werden: "%SIM%"
exit /b 1

:fehler
echo Die Aufgabe konnte nicht starten - Meldung in "%STARTLOG%":
type "%STARTLOG%"
pause
exit /b 1

:aufruf
echo Aufruf: Aufgabe_starten.bat AUFTRAG WERKZEUG [SIMDATEI] [KERNE]
echo Wird vom AeroTool gestartet ^(Reiter Tests^).
pause
exit /b 1
