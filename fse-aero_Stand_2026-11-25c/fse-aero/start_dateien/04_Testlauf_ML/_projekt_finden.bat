@echo off
rem ======================================================================
rem  _projekt_finden.bat - sucht Projekt %PROJEKT% und seinen neuesten Lauf.
rem  Zuerst lokal (dd_framework\02_Projekte), dann die Kopie auf SharePoint
rem  (03_Studien, 09_Persoenlich\Marco). Setzt PROJEKTORDNER und LAUF.
rem  Wird von den Start-Dateien aufgerufen, nicht selbst starten.
rem ======================================================================
set "PROJEKTORDNER="
for %%P in ("%WERKZEUG%\dd_framework\02_Projekte\%PROJEKT%" "%SIMORDNER%\03_Studien\%PROJEKT%" "%SIMORDNER%\..\09_Persoenlich\Marco\%PROJEKT%") do if exist "%%~P\aufbau.json" if not defined PROJEKTORDNER set "PROJEKTORDNER=%%~P"
rem 25.11.2026: keine Pfade in (...)-Bloecken - auf WS0X liegt SharePoint unter
rem "OneDrive - stud.phwt.de (1)", die ")" beendete den Block und cmd brach die
rem ganze Startdatei ab (Fenster blitzte nur auf). Deshalb Sprungmarken.
if defined PROJEKTORDNER goto :pf_projekt_da
echo Projekt %PROJEKT% nicht gefunden ^(weder lokal noch auf SharePoint^).
exit /b 1
:pf_projekt_da
set "LAUF="
for /f "delims=" %%d in ('dir /b /ad /o-d "%PROJEKTORDNER%\*_Optimization" 2^>nul') do if not defined LAUF set "LAUF=%PROJEKTORDNER%\%%d"
if defined LAUF exit /b 0
echo Kein fertiger Lauf in "%PROJEKTORDNER%" gefunden.
exit /b 1
