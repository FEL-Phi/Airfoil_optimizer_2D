@echo off
rem ======================================================================
rem  _python_finden.bat - sucht ein passendes Python (3.13, sonst 3.14 oder
rem  3.12) und legt den Befehl in der Variablen PY ab. Wird von den
rem  Schritt-Dateien aufgerufen, nicht selbst starten.
rem  Python 3.15 ist zu neu fuer den CAD-Kern und wird uebergangen.
rem ======================================================================
set "PY="
py --version >nul 2>&1
if errorlevel 1 goto :fp_python
for %%V in (3.13 3.14 3.12) do if not defined PY call :probe %%V
if defined PY exit /b 0
:fp_python
python -c "import sys; v=sys.version_info; print('PYOK' if v[0]==3 and v[1] in (12,13,14) else 'NEIN')" 2>nul | %SystemRoot%\System32\find.exe "PYOK" >nul
if not errorlevel 1 set "PY=python"
exit /b 0

:probe
py -%1 -c "import sys; v=sys.version_info; print('PYOK' if v[0]==3 and v[1] in (12,13,14) else 'NEIN')" 2>nul | %SystemRoot%\System32\find.exe "PYOK" >nul
if not errorlevel 1 set "PY=py -%1"
exit /b 0
