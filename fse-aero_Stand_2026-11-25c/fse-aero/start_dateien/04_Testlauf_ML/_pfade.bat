@echo off
rem ======================================================================
rem  _pfade.bat - EINE Stelle fuer alle Pfade des Testlaufs.
rem  Wird von den Schritt-Dateien aufgerufen, nicht selbst starten.
rem  Was hier nicht automatisch gefunden wird, oben bei "set" eintragen.
rem ======================================================================

rem --- Welche Basis-Simulation? Nur der Dateiname. Gesucht wird zuerst in
rem     03_Simulation\00_Basis_freigegeben, danach in 99_Arbeitsstaende\2D_Sim
rem     Seit 23.11.2026 Basis v4.2 (freigegeben von Marco; liegt in
rem     00_Basis_freigegeben, der Arbeitsstand bleibt in 99_Arbeitsstaende\2D_Sim).
rem     Der Fluegel darin wird vom Makro ersetzt. Vorher: v3 (16.11.), davor
rem     2D_Sim_Basis_ML_leer.sim. Im AeroTool (Reiter "Neuer Lauf") kann man je
rem     Lauf eine andere Basis waehlen.
set "SIM_NAME=2D_Basis_Frontfluegel_v4.2.sim"

rem --- Wie viele Prozessorkerne je Rechnung? ----------------------------
rem     Nicht mehr als der Rechner LEISTUNGS-Kerne hat (Marcos Laptop: 4; bei 6
rem     meldete Star-CCM+ "over-subscribed"). Fuer 2D reichen 4 fast immer.
set "KERNE=4"

rem --- Arbeitsordner auf DIESEM Rechner (nicht SharePoint!) -------------
set "ARBEIT=%USERPROFILE%\FSE_Testlauf"

rem --- Werkzeugordner (dort, wo VOR_DEM_TEST_pruefen.bat liegt) ---------
rem     Leer lassen = automatisch suchen.
set "WERKZEUG="

rem --- Star-CCM+ (leer lassen = automatisch suchen) ---------------------
set "STAR="

rem --- Lizenz-Server fuer Power-on-Demand ----------------------------------
rem     Der Schluessel selbst steht NICHT hier (SharePoint sieht jeder),
rem     sondern nur auf jedem Rechner in %ARBEIT%\lizenz_podkey.txt.
rem     Beim ersten Lauf fragt das schwarze Fenster danach (_lizenz.bat).
set "LIZENZSERVER=1999@flex.cd-adapco.com"

rem ======================================================================
rem  Ab hier nichts aendern.
rem ======================================================================
set "ABLAGE=%~dp0.."
set "SIMORDNER=%ABLAGE%\.."
set "SIM=%SIMORDNER%\00_Basis_freigegeben\%SIM_NAME%"
if not exist "%SIM%" if exist "%SIMORDNER%\99_Arbeitsstaende\2D_Sim\%SIM_NAME%" set "SIM=%SIMORDNER%\99_Arbeitsstaende\2D_Sim\%SIM_NAME%"
set "MAKRO_QUELLE=%ABLAGE%\02_Makro_Star-CCM+\NetBeans-Projekt_FseMakro\src\macro\FseFall.java"

if "%STAR%"=="" for /d %%V in ("C:\Program Files\Siemens\*") do for /d %%S in ("%%V\STAR-CCM+*") do if exist "%%S\star\bin\starccm+.bat" set "STAR=%%S\star\bin\starccm+.bat"
if "%STAR%"=="" (
    echo Star-CCM+ nicht gefunden. In _pfade.bat bei "set STAR=" den Pfad
    echo zu starccm+.bat eintragen.
    exit /b 1
)

if "%WERKZEUG%"=="" for %%W in ("%USERPROFILE%\Documents\FSE\fse-aero" "%USERPROFILE%\Documents\FSE\ML-Airfoil 2D Build" "%USERPROFILE%\Documents\fse-aero" "%USERPROFILE%\Desktop\fse-aero" "D:\fse-aero") do if exist "%%~W\VOR_DEM_TEST_pruefen.bat" if "%WERKZEUG%"=="" set "WERKZEUG=%%~W"

rem Pfade mit Klammern (z. B. "OneDrive - stud.phwt.de (1)") vertragen keine
rem (...)-Bloecke mit %SIM% darin - deshalb hier mit Sprungmarken.
if exist "%SIM%" goto :sim_da
echo Basis-Simulation nicht gefunden: %SIM%
echo In _pfade.bat bei "set SIM_NAME=" den richtigen Dateinamen eintragen.
exit /b 1
:sim_da
if not exist "%ARBEIT%" mkdir "%ARBEIT%"
rem Kerne fuer DIESEN Rechner: steht in %ARBEIT%\kerne.txt eine Zahl, gilt sie
rem (z. B. Uni-PC). Sonst der Wert von oben.
if exist "%ARBEIT%\kerne.txt" set /p KERNE=<"%ARBEIT%\kerne.txt"
set "KERNE=%KERNE: =%"
exit /b 0
