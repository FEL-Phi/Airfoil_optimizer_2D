#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Haken 1, Fassung ohne CAD: Punktdatei -> STEP, alles in Python.
#
# Tut dasselbe wie cad.sh, nur ohne SolidWorks: Der CAD-Kern OpenCascade,
# der ohnehin im Programm steckt, legt eine B-Spline durch die Punkte, macht
# daraus eine ebene Flaeche und schreibt sie als STEP AP214 in Millimetern.
#
# Wofuer das die richtige Fassung ist:
#   * die Optimierungsschleife, in der hunderte Kandidaten durchlaufen
#   * jeder Rechner ohne SolidWorks, also auch der HPC
#   * jede zweidimensionale Rechnung - und mehr machen wir gerade nicht
#
# Wofuer nicht:
#   * der richtige Fluegel mit Endscheiben, Anbindung und Wandstaerke.
#     Dafuer ist cad.sh da, und dahinter das SolidWorks-Modell.
#
# Umschalten im Treiberskript:
#     HAKEN_CAD=cad_python.sh tools/schleife.sh laeufe/v1
# ---------------------------------------------------------------------------
set -euo pipefail
ORDNER="${1:?Kandidatenordner fehlt}"
PYTHON="${PYTHON:-python}"

echo "[cad] $ORDNER  (Python, ohne CAD)"

# Eine alte STEP muss weg, sonst gilt am Ende die des vorigen Kandidaten.
rm -f "$ORDNER/geometrie.step"

# Der Abgleich laeuft gleich danach im Treiberskript; hier waere er doppelt.
$PYTHON -m fse_aero.cli geometrie "$ORDNER" --ohne-abgleich

[[ -f "$ORDNER/geometrie.step" ]] || { echo "[cad] geometrie.step fehlt"; exit 1; }
echo "[cad] geometrie.step liegt bereit ($(wc -c < "$ORDNER/geometrie.step") Byte)"
