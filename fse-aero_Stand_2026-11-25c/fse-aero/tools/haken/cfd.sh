#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Haken 2: STEP -> Star-CCM+ -> ERGEBNIS.txt
#
# Bekommt denselben Kandidatenordner, in dem inzwischen geometrie.step liegt,
# und soll darin ERGEBNIS.txt hinterlassen:
#
#     status = ok
#     abtrieb = 2.431
#     widerstand = 0.512
#
# Welcher Schluessel bewertet wird, steht in lauf.json unter "zielgroesse".
# Geht etwas schief, gehoert das auch in die Datei:
#
#     status = fehler
#     grund = Vernetzung fehlgeschlagen
#
# Die Flagge FERTIG setzt das Treiberskript, NICHT dieses hier. Sonst koennte
# Python die Datei lesen, waehrend sie noch geschrieben wird.
#
# Beispielaufruf ohne Oberflaeche:
#     starccm+ -batch "$MAKRO" -np "$KERNE" "$SIMDATEI"
# ---------------------------------------------------------------------------
set -euo pipefail
ORDNER="${1:?Kandidatenordner fehlt}"

echo "[cfd] $ORDNER"
[[ -f "$ORDNER/geometrie.step" ]] || { echo "[cfd] geometrie.step fehlt"; exit 1; }

# ---- HIER kommt euer Star-CCM+-Aufruf hin ---------------------------------
# STARCCM="${STARCCM:-starccm+}"
# MAKRO="${MAKRO:-/home/fse/makros/FluegelSimulation.java}"
# "$STARCCM" -batch "$MAKRO" -np "${KERNE:-8}" "$ORDNER/geometrie.step"
#
# Das Java-Makro sollte am Ende selbst ERGEBNIS.txt schreiben - dann ist die
# Kette vollstaendig und niemand muss Zahlen von Hand uebertragen.
# ---------------------------------------------------------------------------

echo "[cfd] PLATZHALTER - hier fehlt noch das Java-Makro"
exit 1
