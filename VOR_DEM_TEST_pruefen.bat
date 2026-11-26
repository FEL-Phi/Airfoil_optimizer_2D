@echo off
setlocal
cd /d "%~dp0"
rem ======================================================================
rem  VOR_DEM_TEST_pruefen.bat - richtet Python fuer das Werkzeug ein und
rem  laesst alle Selbstpruefungen laufen. Doppelklick genuegt.
rem  Dauert beim ersten Mal ein paar Minuten (CAD-Kern ca. 400 MB).
rem
rem  Darf im Werkzeug-Ordner liegen ODER in SharePoint 02_ML-Werkzeug\01_Werkzeug neben
rem  der Zip-Datei. Im zweiten Fall wird das Werkzeug zuerst nach
rem  Dokumente\FSE\fse-aero auf diesen Rechner entpackt.
rem ======================================================================
echo.
echo [0/3] Werkzeug-Ordner suchen ...
if exist "requirements.txt" goto :ordner_ok
rem Die Datei liegt neben der Zip (SharePoint 02_ML-Werkzeug\01_Werkzeug). Das Werkzeug
rem kommt nach Dokumente\FSE\fse-aero - und wird neu entpackt, sobald in
rem SharePoint eine andere Zip liegt als beim letzten Mal. Woran man das
rem erkennt: Name, Groesse und Datum der Zip stehen in fse-aero\_stand.txt.
set "ZIEL=%USERPROFILE%\Documents\FSE"
set "ZIP="
set "ZIPSTAND="
for %%Z in ("%~dp0fse-aero_Stand_*.zip") do set "ZIP=%%~fZ"
if not defined ZIP goto :kein_zip
for %%Z in ("%ZIP%") do set "ZIPSTAND=%%~nxZ %%~zZ %%~tZ"
set "ALTSTAND="
if exist "%ZIEL%\fse-aero\_stand.txt" set /p ALTSTAND=<"%ZIEL%\fse-aero\_stand.txt"
if exist "%ZIEL%\fse-aero\requirements.txt" if "%ALTSTAND%"=="%ZIPSTAND%" goto :ziel_da
if exist "%ZIEL%\fse-aero\requirements.txt" echo   In SharePoint liegt eine neuere Fassung - das Werkzeug wird aktualisiert.
rem Die Zip muss alles im Ordner fse-aero\ enthalten (26.11.2026: eine Zip ohne
rem diesen Ordner wurde direkt nach Dokumente\FSE entpackt, der alte Stand lief weiter).
rem Kann die Pruefung selbst nicht laufen (z. B. gesperrtes PowerShell), wird wie bisher entpackt.
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Add-Type -AssemblyName System.IO.Compression.FileSystem; $z=[IO.Compression.ZipFile]::OpenRead($env:ZIP); $ok=@($z.Entries | Where-Object { $_.FullName -eq 'fse-aero/requirements.txt' }).Count; $z.Dispose() } catch { exit 0 }; if ($ok -lt 1) { exit 2 }; exit 0" 2>nul
if errorlevel 2 goto :zip_falsch
echo   Entpacke das Werkzeug nach %ZIEL%\fse-aero ...
if not exist "%ZIEL%" mkdir "%ZIEL%"
rem Die eigene Konfiguration (Pfade zu Star-CCM+ usw.) bleibt erhalten.
set "KONFIG_SICHERUNG=%ZIEL%\_default.yaml.sicherung"
if exist "%KONFIG_SICHERUNG%" del "%KONFIG_SICHERUNG%" >nul 2>&1
if exist "%ZIEL%\fse-aero\config\default.yaml" copy /y "%ZIEL%\fse-aero\config\default.yaml" "%KONFIG_SICHERUNG%" >nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath $env:ZIP -DestinationPath $env:ZIEL -Force"
if errorlevel 1 goto :entpacken_fehler
if not exist "%ZIEL%\fse-aero\requirements.txt" goto :kein_zip
if exist "%KONFIG_SICHERUNG%" copy /y "%KONFIG_SICHERUNG%" "%ZIEL%\fse-aero\config\default.yaml" >nul
>"%ZIEL%\fse-aero\_stand.txt" echo(%ZIPSTAND%
:ziel_da
cd /d "%ZIEL%\fse-aero"
:ordner_ok
echo   Werkzeug-Ordner: %CD%
set "FSE_STAND="
if exist "_stand.txt" set /p FSE_STAND=<"_stand.txt"
if defined FSE_STAND echo   Installierter Stand: %FSE_STAND%
if not defined ZIP echo   Hinweis: Diese Datei prueft nur den installierten Stand. Zum Aktualisieren die
if not defined ZIP echo   VOR_DEM_TEST_pruefen.bat in SharePoint 02_ML-Werkzeug\01_Werkzeug starten.

echo.
echo [1/3] Python suchen ...
echo   Gesucht wird Python 3.13 - sonst 3.14 oder 3.12.
echo   Python 3.15 ist zu neu fuer den CAD-Kern und wird uebergangen.
echo   Fehlt 3.13, wird es automatisch geladen - das kann 1-2 Minuten dauern.
call :finde_python
if not defined PY goto :kein_python
%PY% --version

echo.
echo [2/3] Pakete installieren bzw. pruefen ...
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto :pip_fehler

echo.
echo [3/3] Selbstpruefungen - dauert einige Minuten ...
%PY% tools\pruefe_alles.py
echo.
echo Steht oben "Alles in Ordnung": fertig fuer den ersten Fall.
echo Sonst den Text an Claude schicken - Fenster markieren, Strg+C.
pause
exit /b 0

rem ======================================================================
rem  Ab hier Hilfsteile, die oben mit "call" bzw. "goto" angesprungen werden.
rem ======================================================================

:finde_python
rem Setzt PY auf den Befehl fuer ein passendes Python.
rem "py" ist der Python-Starter bzw. der neue Python-Installationsmanager.
rem Geprueft wird ueber die AUSGABE, nicht ueber den Fehlercode - der
rem Installationsmanager meldet "nicht installiert" ohne Fehlercode.
set "PY="
py --version >nul 2>&1
if errorlevel 1 goto :fp_python
for %%V in (3.13 3.14 3.12) do if not defined PY call :probe %%V
if defined PY exit /b 0
rem Neuer Installationsmanager: fehlende Version gezielt nachinstallieren.
py list >nul 2>&1
if errorlevel 1 goto :fp_python
echo   Python 3.13 fehlt - wird jetzt geladen ...
py install 3.13
call :probe 3.13
if defined PY exit /b 0
echo   3.13 ging nicht - versuche 3.14 ...
py install 3.14
call :probe 3.14
if defined PY exit /b 0
:fp_python
python -c "import sys; v=sys.version_info; print('PYOK' if v[0]==3 and v[1] in (12,13,14) else 'NEIN')" 2>nul | %SystemRoot%\System32\find.exe "PYOK" >nul
if not errorlevel 1 set "PY=python"
exit /b 0

:probe
py -%1 -c "import sys; v=sys.version_info; print('PYOK' if v[0]==3 and v[1] in (12,13,14) else 'NEIN')" 2>nul | %SystemRoot%\System32\find.exe "PYOK" >nul
if not errorlevel 1 set "PY=py -%1"
exit /b 0

:kein_python
echo.
echo   Es wurde kein passendes Python gefunden - 3.12, 3.13 oder 3.14.
echo.
echo   So installierst du es:
echo   1. cmd oeffnen und  py install 3.13  eingeben.
echo      Kennt Windows "py" nicht: https://www.python.org/downloads/release/python-31317/
echo      oeffnen, unten bei "Files" den "Windows installer (64-bit)" laden.
echo      NICHT den gelben Button auf der Startseite - das ist 3.15, zu neu.
echo   2. Danach diese Datei noch einmal starten.
echo.
pause
exit /b 1

:pip_fehler
echo.
echo   Die Pakete liessen sich nicht installieren - den Text oben an Claude schicken.
pause
exit /b 1

:entpacken_fehler
echo.
echo   Das Entpacken der Zip ist schiefgegangen - Meldung oben an Claude schicken.
echo   Tipp: den Ordner %ZIEL%\fse-aero umbenennen und diese Datei neu starten.
echo.
pause
exit /b 1

:zip_falsch
echo.
echo   Die Zip in SharePoint hat nicht den Ordner fse-aero - sie wird NICHT entpackt.
echo   Bitte Claude Bescheid sagen. Der bisherige Stand bleibt unveraendert.
echo.
pause
exit /b 1

:kein_zip
echo.
echo   Hier liegt weder das Werkzeug noch eine Datei fse-aero_Stand_....zip.
echo   Diese Datei bitte im Werkzeug-Ordner starten - dort, wo auch
echo   requirements.txt und der Ordner fse_aero liegen.
echo.
pause
exit /b 1
