@echo off
rem --- 25.11.2026: Fenster bleibt offen, auch wenn unten etwas schiefgeht ---
rem (auf WS0X blitzte das Fenster nur auf). Startet sich selbst in "cmd /k".
if "%~1"=="--im-fenster" goto :im_fenster
cmd /k call "%~f0" --im-fenster
exit /b
:im_fenster
rem ======================================================================
rem  HPC_einrichten.bat - einmal je Rechner (Sim-PC WS0X), seit 20.11.2026.
rem
rem  Richtet ein, dass das Werkzeug Star-CCM+ auf dem HPC rechnen kann:
rem    - Benutzername auf dem HPC
rem    - SSH-Schluessel (Anmeldung danach ohne Passwort). Nur dabei fragt
rem      ssh EINMAL nach dem HPC-Passwort; das Werkzeug speichert es nicht.
rem    - prueft Slurm, freien Platz, sucht Star-CCM+ auf dem HPC
rem    - seit 23.11.2026 abends (Slurm aus): auf Wunsch OHNE Slurm rechnen -
rem      dann wird ein Rechenknoten gesucht (oder der Anmelderechner genommen);
rem      das Werkzeug wartet vor jedem Start, bis genug Kerne frei sind
rem    - rechnet auf Wunsch einen Testfall auf dem HPC
rem    - stellt auf Wunsch um: neue Laeufe rechnen auf dem HPC
rem
rem  Voraussetzung: Uni-Netz (Uni-PC) oder Cisco-VPN, und vorher
rem  VOR_DEM_TEST_pruefen.bat (Werkzeug ab Stand 21).
rem ======================================================================
setlocal
call "%~dp0_pfade.bat"
if errorlevel 1 ( pause & exit /b 1 )
call "%~dp0_python_finden.bat"
if not defined PY (
    echo Kein passendes Python gefunden - erst VOR_DEM_TEST_pruefen.bat ausfuehren.
    pause & exit /b 1
)
rem keine Pfade in (...)-Bloecken (Klammern im Pfad, siehe _projekt_finden.bat)
if exist "%WERKZEUG%\tools\hpc_einrichten.py" goto :werkzeug_da
echo Das Werkzeug in "%WERKZEUG%" ist zu alt. Erst VOR_DEM_TEST_pruefen.bat ausfuehren.
pause & exit /b 1
:werkzeug_da
findstr /c:"def auf_knoten" "%WERKZEUG%\fse_aero\hpc.py" >nul 2>&1
if errorlevel 1 (
    echo Das Werkzeug kann noch nicht ohne Slurm rechnen - Stand 23d noetig.
    echo Erst fse-aero_Stand_2026-11-23d.zip mit VOR_DEM_TEST_pruefen.bat einspielen.
    pause & exit /b 1
)
cd /d "%WERKZEUG%"
%PY% tools\hpc_einrichten.py --config "%WERKZEUG%\config\default.yaml"
echo.
pause
