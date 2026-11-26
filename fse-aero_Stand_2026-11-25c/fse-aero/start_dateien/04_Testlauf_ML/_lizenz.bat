@echo off
rem ======================================================================
rem  _lizenz.bat - die Lizenz fuer Star-CCM+ ohne Fenster.
rem  Wird von den Schritt-Dateien nach _pfade.bat aufgerufen, nicht selbst
rem  starten.
rem
rem  Star-CCM+ MIT Fenster merkt sich euren Power-on-Demand-Schluessel.
rem  OHNE Fenster - so rechnet das Makro - muss er beim Start mitgegeben
rem  werden:  -power -podkey SCHLUESSEL -licpath 1999@flex.cd-adapco.com
rem
rem  Der Schluessel steht NICHT in SharePoint, sondern nur auf diesem
rem  Rechner in der Datei lizenz_podkey.txt im Arbeitsordner
rem  (Voreinstellung C:\Users\NAME\FSE_Testlauf). Fehlt die Datei, wird
rem  einmal danach gefragt. Neuer Schluessel: die Datei loeschen.
rem
rem  MEHRERE SCHLUESSEL (seit 13.11.2026): je Zeile einer, dahinter optional
rem  die Zahl der Rechnungen, die er gleichzeitig tragen darf, z. B.
rem      AAAA-BBBB-CCCC-DDDD
rem      EEEE-FFFF-GGGG-HHHH  4
rem  Die Schritte 2-4 nehmen nur den ersten; das Werkzeug (Schritt 5) nutzt
rem  alle und rechnet so viele Kandidaten gleichzeitig, wie Plaetze da sind.
rem  Ist auf dem Rechner ein eigener Lizenzserver eingetragen (Variable
rem  CDLMD_LICENSE_FILE, nicht flex.cd-adapco.com), wird nicht gefragt.
rem
rem  Ergebnis fuer die aufrufende Datei:
rem    FSE_PODKEY   der Schluessel, leer = keiner
rem    LIZENZ       die Argumente fuer starccm+
rem    LIZENZ_TEXT  eine Zeile fuer die Anzeige
rem ======================================================================
set "FSE_PODKEY="
rem Erster Schluessel der Datei (Zeilen mit # zaehlen nicht, eine Zahl
rem dahinter auch nicht - die gilt nur fuer das Werkzeug in Schritt 5).
if exist "%ARBEIT%\lizenz_podkey.txt" for /f "usebackq eol=# tokens=1" %%k in ("%ARBEIT%\lizenz_podkey.txt") do if not defined FSE_PODKEY set "FSE_PODKEY=%%k"
set "FSE_FRAGEN=1"
if defined CDLMD_LICENSE_FILE call :server_pruefen
if not defined FSE_PODKEY if "%FSE_FRAGEN%"=="1" call :fragen
set "LIZENZ="
set "LIZENZ_TEXT=ohne Angabe - Star-CCM+ sucht selbst"
if "%FSE_FRAGEN%"=="0" set "LIZENZ_TEXT=Lizenzserver aus CDLMD_LICENSE_FILE"
if defined FSE_PODKEY set "LIZENZ=-power -podkey %FSE_PODKEY% -licpath %LIZENZSERVER%"
if defined FSE_PODKEY set "LIZENZ_TEXT=Power-on-Demand, Schluessel aus %ARBEIT%\lizenz_podkey.txt"
exit /b 0

rem ----------------------------------------------------------------------
rem  Ein eigener Lizenzserver ist eingetragen? Nur dann nicht fragen.
rem  (Wird nur aufgerufen, wenn CDLMD_LICENSE_FILE gesetzt ist.)
rem ----------------------------------------------------------------------
:server_pruefen
set "FSE_FRAGEN=0"
if not "%CDLMD_LICENSE_FILE:cd-adapco=%"=="%CDLMD_LICENSE_FILE%" set "FSE_FRAGEN=1"
exit /b 0

rem ----------------------------------------------------------------------
rem  Einmal nach dem Schluessel fragen und ihn auf diesem Rechner ablegen.
rem ----------------------------------------------------------------------
:fragen
echo.
echo ----------------------------------------------------------------------
echo  LIZENZ - wird nur beim ersten Lauf auf diesem Rechner gefragt
echo.
echo  Ohne Fenster braucht Star-CCM+ euren Power-on-Demand-Schluessel,
echo  also den Key, den ihr nach der Installation in Star-CCM+ eingebt.
echo  Er steht in eurem Konto im Siemens Support Center.
echo.
echo  Schluessel einfuegen - Rechtsklick ins Fenster - und Enter druecken.
echo  Er wird nur auf diesem Rechner gespeichert, nicht in SharePoint.
echo  Ohne Schluessel weiter: nur Enter druecken.
echo ----------------------------------------------------------------------
set /p "FSE_PODKEY=Schluessel: "
if defined FSE_PODKEY set "FSE_PODKEY=%FSE_PODKEY: =%"
if not defined FSE_PODKEY exit /b 0
>"%ARBEIT%\lizenz_podkey.txt" echo %FSE_PODKEY%
echo Gespeichert in %ARBEIT%\lizenz_podkey.txt
exit /b 0
